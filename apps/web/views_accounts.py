from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordResetView
from django.http import HttpResponseRedirect
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts import services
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
            if (
                user
                and user.totp_secret_encrypted
                and not services.totp_valid(services.decrypt(user.totp_secret_encrypted), form.cleaned_data["code"])
            ):
                user = None
            if user:
                login(request, user)
                audit.record("auth.login", actor=user)
                target = request.GET.get("next", "")
                return redirect(target if url_has_allowed_host_and_scheme(target, {request.get_host()}) else "dashboard")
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
    return render(
        request, "web/account.html", {"form": form, "pending_secret": pending, "mfa_on": bool(request.user.totp_secret_encrypted)}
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
            audit.record("auth.mfa_enabled", actor=request.user)
            messages.success(request, "Multi-factor authentication is on.")
        else:
            messages.error(request, "Code did not match.")
    elif action == "disable" and request.user.check_password(request.POST.get("password", "")):
        request.user.totp_secret_encrypted = ""
        request.user.save(update_fields=["totp_secret_encrypted"])
        audit.record("auth.mfa_disabled", actor=request.user)
    return redirect("account")
