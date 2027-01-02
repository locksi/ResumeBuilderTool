import datetime as dt

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.analytics import metrics
from apps.applications import email_application, engine, timeline
from apps.applications.automation import CAPABILITIES
from apps.applications.models import Application, ApplicationDocument, Appointment
from apps.applications.policy import global_kill_switch, policy_for, set_global_kill_switch
from apps.applications.routes import email_draft, route_for
from apps.applications.states import TRANSITIONS, InvalidTransition, transition
from apps.core import audit
from apps.core.models import AuditEvent
from apps.core.storage import private_storage
from apps.notifications import inbox
from apps.notifications.models import NotificationOutbox, RecruiterMessage

from .common import candidates_for, download, get_candidate, paginate
from .views_jobs import get_job


def _application(request, pk) -> Application:
    application = get_object_or_404(Application.objects.filter(candidate__in=candidates_for(request)), pk=pk)
    get_candidate(request, application.candidate_id)
    return application


@login_required
def application_list(request):
    items = Application.objects.filter(candidate__in=candidates_for(request)).select_related("job", "candidate")
    queue = request.GET.get("queue")
    if queue:
        items = items.filter(state__in=["REVIEW_REQUIRED", "SUBMISSION_UNCERTAIN", "SUBMISSION_FAILED", "QUEUED", "PREPARING"])
    if state := request.GET.get("state"):
        items = items.filter(state=state)
    return render(request, "web/application_list.html", {"page": paginate(request, items), "queue": queue, "states": sorted(TRANSITIONS)})


@login_required
@require_POST
def application_create(request, pk, job):
    candidate = get_candidate(request, pk)
    record = get_job(request, job)
    try:
        application = engine.create_application(candidate, record, request.user)
        engine.prepare(application, request.user)
    except engine.ApplicationError as exc:
        messages.error(request, str(exc))
        existing = candidate.applications.filter(job=record).first()
        return redirect("application", existing.pk) if existing else redirect("job", job)
    return redirect("application", application.pk)


@login_required
def application_detail(request, pk):
    a = _application(request, pk)
    manual = [
        s
        for s in (
            "UNDER_REVIEW",
            "INTERVIEW_REQUESTED",
            "INTERVIEW_SCHEDULED",
            "REJECTED",
            "OFFER_RECEIVED",
            "OFFER_ACCEPTED",
            "OFFER_DECLINED",
        )
        if s in TRANSITIONS[a.state]
    ]
    route = route_for(a.job)
    email = None
    if route.method == "email" and a.documents.exists() and email_application.account_for(a.candidate):
        email = email_application.preview(a) if a.state in ("REVIEW_REQUIRED", "APPROVED", "QUEUED") else None
    return render(
        request,
        "web/application_detail.html",
        {
            "email": email,
            "dry_run": policy_for(a.candidate).dry_run,
            "a": a,
            "manual_states": manual,
            "route": route,
            "can_cancel": {"CANCELLED", "WITHDRAWN"} & TRANSITIONS[a.state],
            "attempts": a.attempts.order_by("-created_at"),
            "timeline": timeline.timeline(a),
            "appointments": a.appointments.filter(done_at__isnull=True),
            "kinds": Appointment.Kind.choices,
            "follow_up": timeline.follow_up_draft(a) if a.submitted_at else None,
        },
    )


@login_required
@require_POST
def application_action(request, pk):
    a = _application(request, pk)
    action = request.POST.get("action")
    try:
        if action == "approve":
            engine.approve(a, request.user)
            messages.success(request, "Approved and queued.")
        elif action == "prepare":
            engine.prepare(a, request.user, regenerate=bool(request.POST.get("regenerate")))
        elif action == "cancel":
            engine.cancel(a, request.user)
        elif action == "manual_submitted":
            proof = request.FILES.get("proof")
            engine.record_manual_submission(
                a,
                request.user,
                request.POST.get("reference", ""),
                request.POST.get("note", ""),
                proof.read(5 * 1024 * 1024 + 1) if proof else b"",
            )
        elif action in ("reconcile_yes", "reconcile_no"):
            engine.reconcile(a, request.user, action == "reconcile_yes", request.POST.get("note", ""))
        elif action == "status":
            transition(a, request.POST.get("state", ""), "user", request.user)
    except (engine.ApplicationError, InvalidTransition) as exc:
        messages.error(request, str(exc))
    return redirect("application", pk)


@login_required
@require_POST
def application_schedule(request, pk):
    a = _application(request, pk)
    try:
        if done := request.POST.get("done"):
            item = get_object_or_404(a.appointments, pk=done)
            item.done_at = timezone.now()
            item.save(update_fields=["done_at", "updated_at"])
        else:
            value = request.POST.get("due_at", "")
            due = timezone.make_aware(dt.datetime.fromisoformat(value)) if value else None
            kind = request.POST.get("kind", "")
            timeline.add(a, kind, due, request.POST.get("details", ""), request.user)
            # Recording an interview date is the person saying it is arranged. Nothing is sent to the employer.
            if kind == Appointment.Kind.INTERVIEW and "INTERVIEW_SCHEDULED" in TRANSITIONS[a.state]:
                transition(a, "INTERVIEW_SCHEDULED", "interview_recorded", request.user)
    except (ValueError, InvalidTransition) as exc:
        messages.error(request, str(exc))
    return redirect("application", pk)


@login_required
def application_follow_up(request, pk):
    a = _application(request, pk)
    response = HttpResponse(timeline.follow_up_eml(a), content_type="message/rfc822")
    response["Content-Disposition"] = 'attachment; filename="follow-up.eml"'
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def application_document(request, pk):
    document = get_object_or_404(ApplicationDocument.objects.filter(application__candidate__in=candidates_for(request)), pk=pk)
    audit.record("application.document_downloaded", actor=request.user, target=document.application, document=str(document.pk))
    return download(document.path, document.filename, "application/pdf")


@login_required
def evidence_screenshot(request, pk, evidence):
    a = _application(request, pk)
    item = get_object_or_404(a.evidence, pk=evidence)
    if not item.screenshot_path or not private_storage().exists(item.screenshot_path):
        return redirect("application", pk)
    extension = item.screenshot_path.rsplit(".", 1)[-1]
    kinds = {"png": "image/png", "jpg": "image/jpeg", "pdf": "application/pdf"}
    return download(item.screenshot_path, f"evidence.{extension}", kinds.get(extension, "application/octet-stream"))


@login_required
def application_email_draft(request, pk):
    a = _application(request, pk)
    route = route_for(a.job)
    if not route.email or not a.documents.exists():
        return redirect("application", pk)
    response = HttpResponse(email_draft(a, route.email), content_type="message/rfc822")
    response["Content-Disposition"] = 'attachment; filename="application.eml"'
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def recruiter_messages(request):
    candidates = candidates_for(request)
    if request.method == "POST":
        try:
            if request.POST.get("message"):
                message = get_object_or_404(RecruiterMessage.objects.filter(candidate__in=candidates), pk=request.POST["message"])
                candidate = get_candidate(request, message.candidate_id)
                application = get_object_or_404(candidate.applications, pk=request.POST.get("application"))
                inbox.confirm(message, request.user, application)
            else:
                candidate = get_candidate(request, request.POST.get("candidate"))
                if upload := request.FILES.get("eml"):
                    if upload.size > 2 * 1024 * 1024:
                        raise ValueError("Message file is too large")
                    data = upload.read()
                    if record := email_application.delivery_report(candidate, data):
                        messages.info(request, f"Delivery notice applied: {record.status} for {record.recipient}.")
                    else:
                        inbox.ingest(candidate, **inbox.parse_eml(data))
                else:
                    inbox.ingest(candidate, request.POST.get("sender", ""), request.POST.get("subject", ""), request.POST.get("body", ""))
        except (inbox.ConsentMissing, ValueError, InvalidTransition) as exc:
            messages.error(request, str(exc))
        return redirect("recruiter_messages")
    items = (
        RecruiterMessage.objects.filter(candidate__in=candidates)
        .select_related("candidate", "application__job")
        .prefetch_related("candidate__applications__job")
    )
    return render(request, "web/messages.html", {"page": paginate(request, items), "candidates": candidates})


@login_required
def notification_list(request):
    items = NotificationOutbox.objects.filter(user=request.user)
    page = paginate(request, items)
    items.filter(read_at__isnull=True).update(read_at=timezone.now())
    return render(request, "web/notifications.html", {"page": page})


def _dates(request):
    from django.utils.dateparse import parse_date

    def value(name):
        try:
            return parse_date(request.GET.get(name, ""))
        except ValueError:
            return None

    return value("start"), value("end")


@login_required
def dashboard(request):
    candidates = candidates_for(request)
    return render(request, "web/dashboard.html", {"data": metrics.dashboard(candidates), "candidates": candidates})


@login_required
def analytics(request):
    candidates = candidates_for(request)
    start, end = _dates(request)
    applications = list(metrics.filtered(candidates, start, end))
    group = request.GET.get("group") if request.GET.get("group") in metrics.GROUPS else "source"
    if (fmt := request.GET.get("export")) in ("csv", "xlsx"):
        from django.http import HttpResponse

        audit.record("analytics.exported", actor=request.user, count=len(applications))
        kind = "text/csv" if fmt == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        response = HttpResponse(metrics.export(applications, fmt), content_type=kind)
        response["Content-Disposition"] = f'attachment; filename="applications.{fmt}"'
        return response
    return render(
        request,
        "web/analytics.html",
        {
            "data": metrics.dashboard(candidates, start, end),
            "rows": metrics.breakdown(applications, group),
            "group": group,
            "groups": metrics.GROUPS,
            "start": start,
            "end": end,
            "min_sample": metrics.MIN_SAMPLE,
            "replies": timeline.response_times(
                metrics.filtered(candidates, start, end).prefetch_related("messages"),
            ),
        },
    )


@login_required
def administration(request):
    owner = request.user.is_staff
    if request.method == "POST" and owner:
        set_global_kill_switch(request.POST.get("kill") == "1")
        audit.record("system.kill_switch", actor=request.user, on=request.POST.get("kill") == "1")
        return redirect("administration")
    orgs = request.user.memberships.filter(role__in=["owner", "admin"]).values_list("organization_id", flat=True)
    events = AuditEvent.objects.filter(organization_id__in=orgs)
    if request.GET.get("export") == "csv":
        audit.record("audit.exported", actor=request.user)
        response = HttpResponse(metrics.audit_csv(events.select_related("actor")[:50000]), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="audit-log.csv"'
        response["Cache-Control"] = "private, no-store"
        return response
    return render(
        request,
        "web/administration.html",
        {
            "is_operator": owner,
            "kill": global_kill_switch(),
            "events": events[:100],
            "capabilities": CAPABILITIES,
        },
    )
