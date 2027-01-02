import json
from importlib import import_module

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView, PasswordResetView
from django.core.exceptions import ValidationError
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from rest_framework.authtoken.models import Token

from apps.accounts import members, security, services
from apps.accounts.models import Membership, User
from apps.core import audit
from apps.notifications import service as notifications

from .common import client_ip, rate_limited
from .forms import AccountForm, LoginForm, RegisterForm


class PasswordReset(PasswordResetView):
    """Same delivery gate as all other mail, plus a rate limit. The response never reveals accounts."""

    def form_valid(self, form):
        limited = rate_limited(f"reset-ip:{client_ip(self.request)}", 5, 3600)
        if limited or not notifications.delivery_allowed():
            return HttpResponseRedirect(self.get_success_url())
        return super().form_valid(form)


def register(request):
    form = RegisterForm(request.POST or None)
    if request.method == "POST":
        if rate_limited(f"register:{client_ip(request)}", 10, 3600):
            form.add_error(None, "Too many attempts. Try again later.")
        elif form.is_valid():
            user = services.register_user(form.cleaned_data["email"], form.cleaned_data["password"], form.cleaned_data["workspace"])
            link = f"{settings.SITE_URL}/accounts/verify/{services.verification_token(user)}/"
            notifications.enqueue(user, "verify_email", "verify", "Verify your email address", f"Confirm your CareerPilot account:\n{link}")
            login(request, user)
            return redirect("dashboard")
    return render(request, "registration/register.html", {"form": form})


def sign_in(request):
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        if rate_limited(f"login:{email}", 8) or rate_limited(f"login-ip:{client_ip(request)}", 30):
            form.add_error(None, "Too many attempts. Try again in a few minutes.")
        else:
            user = authenticate(request, email=email, password=form.cleaned_data["password"])
            if user and user.totp_secret_encrypted:
                code = form.cleaned_data["code"]
                if not services.totp_valid(services.decrypt(user.totp_secret_encrypted), code):
                    if security.use_recovery_code(user, code):
                        audit.record("auth.recovery_code_used", actor=user)
                        notifications.security_alert(user, "A recovery code was used to sign in")
                    else:
                        user = None
            if user:
                login(request, user)
                audit.record("auth.login", actor=user)
                target = request.GET.get("next", "")
                return redirect(target if url_has_allowed_host_and_scheme(target, {request.get_host()}) else "dashboard")
            if not user:
                audit.record("auth.login_failed", actor=User.objects.filter(email=email).first())
            form.add_error(None, "Email, password or code is incorrect.")
    return render(request, "registration/login.html", {"form": form})


def verify_email(request, token):
    if services.verify_email_token(token):
        messages.success(request, "Email address verified.")
    else:
        messages.error(request, "That verification link is invalid or has expired.")
    return redirect("dashboard")


@login_required
def account(request):
    form = AccountForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        return redirect("account")
    pending = request.session.get("totp_pending")
    store = import_module(settings.SESSION_ENGINE).SessionStore()
    for record in request.user.browser_sessions.all():
        if not store.exists(record.session_key):  # signed out or expired
            record.delete()
    return render(
        request,
        "web/account.html",
        {
            "form": form,
            "pending_secret": pending,
            "mfa_on": bool(request.user.totp_secret_encrypted),
            "recovery_codes": request.session.pop("recovery_codes", None),
            "codes_left": request.user.recovery_codes.filter(used_at__isnull=True).count(),
            "sessions": request.user.browser_sessions.all(),
            "this_session": request.session.session_key,
            "has_api_token": Token.objects.filter(user=request.user).exists(),
            "deletion_blocks": security.deletion_blocks(request.user),
        },
    )


@login_required
@require_POST
def mfa(request):
    action = request.POST.get("action")
    if action == "start" and not request.user.totp_secret_encrypted:
        request.session["totp_pending"] = services.new_totp_secret()
    elif action == "confirm" and (secret := request.session.get("totp_pending")):
        if services.totp_valid(secret, request.POST.get("code", "")):
            request.user.totp_secret_encrypted = services.encrypt(secret)
            request.user.save(update_fields=["totp_secret_encrypted"])
            del request.session["totp_pending"]
            request.session["recovery_codes"] = security.new_recovery_codes(request.user)
            audit.record("auth.mfa_enabled", actor=request.user)
            messages.success(request, "Multi-factor authentication is on.")
        else:
            messages.error(request, "Code did not match.")
    elif action == "codes" and request.user.totp_secret_encrypted and request.user.check_password(request.POST.get("password", "")):
        request.session["recovery_codes"] = security.new_recovery_codes(request.user)
        audit.record("auth.recovery_codes_replaced", actor=request.user)
    elif action == "disable" and request.user.check_password(request.POST.get("password", "")):
        request.user.recovery_codes.all().delete()
        request.user.totp_secret_encrypted = ""
        request.user.save(update_fields=["totp_secret_encrypted"])
        notifications.security_alert(request.user, "Multi-factor authentication was turned off")
        audit.record("auth.mfa_disabled", actor=request.user)
    return redirect("account")


@login_required
@require_POST
def sessions(request):
    if request.POST.get("action") == "others":
        count = security.end_other_sessions(request.user, request.session.session_key)
        messages.success(request, f"Signed out {count} other browser(s).")
    elif request.POST.get("action") == "api_token":
        Token.objects.filter(user=request.user).delete()
        messages.success(request, "API token revoked.")
    else:
        record = get_object_or_404(request.user.browser_sessions, pk=request.POST.get("session"))
        security.end_session(record)
    audit.record("auth.sessions_changed", actor=request.user)
    return redirect("account")


@login_required
@require_POST
def account_export(request):
    audit.record("account.exported", actor=request.user)
    response = HttpResponse(json.dumps(security.export_account(request.user), indent=2), content_type="application/json")
    response["Content-Disposition"] = 'attachment; filename="account-export.json"'
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_POST
def account_delete(request):
    user = request.user
    if rate_limited(f"delete:{user.pk}", 5, 3600):
        messages.error(request, "Too many attempts. Try again later.")
    elif request.POST.get("confirm", "").strip().lower() != user.email or not user.check_password(request.POST.get("password", "")):
        messages.error(request, "Type your email address and password exactly to delete the account.")
    else:
        try:
            security.delete_account(user)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            logout(request)
            return redirect("login")
    return redirect("account")


@login_required
def workspace_members(request):
    managed = Membership.objects.filter(user=request.user, role__in=members.MANAGERS).select_related("organization")
    if request.method == "POST":
        try:
            if request.POST.get("action") == "add":
                organization = get_object_or_404(managed, organization_id=request.POST.get("organization")).organization
                members.add(request.user, organization, request.POST.get("email", ""), request.POST.get("role", ""))
            else:
                membership = get_object_or_404(
                    Membership.objects.filter(organization_id__in=managed.values("organization_id")), pk=request.POST.get("membership")
                )
                role = None if request.POST.get("action") == "remove" else request.POST.get("role", "")
                members.change(request.user, membership, role)
            messages.success(request, "Saved.")
        except (ValueError, PermissionError, ValidationError) as exc:
            messages.error(request, str(exc))
        return redirect("members")
    workspaces = [(m.organization, m.organization.memberships.select_related("user").order_by("created_at")) for m in managed]
    return render(request, "web/members.html", {"workspaces": workspaces, "roles": Membership.Role.choices})


class PasswordChange(PasswordChangeView):
    success_url = "/settings/"

    def form_valid(self, form):
        response = super().form_valid(form)
        audit.record("auth.password_changed", actor=form.user)
        notifications.security_alert(form.user, "Your password was changed")
        return response
