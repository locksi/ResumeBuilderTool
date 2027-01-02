import datetime as dt
from email import policy
from email.parser import BytesParser

from django.urls import reverse
from django.utils import timezone

from apps.applications import timeline
from apps.applications.models import Application, Appointment
from apps.notifications import service
from apps.notifications.models import NotificationOutbox


def submitted(candidate, job, state="AWAITING_RESPONSE", days=5):
    return Application.objects.create(
        candidate=candidate, job=job, state=state, submitted_at=timezone.now() - dt.timedelta(days=days), confirmation_reference="REF-9"
    )


def test_recording_an_interview_schedules_it_reminds_once_and_shows_in_the_timeline(alex, job, user, client_for):
    application = submitted(alex, job, state="INTERVIEW_REQUESTED")
    client = client_for(user)
    soon = timezone.localtime(timezone.now() + dt.timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M")
    url = reverse("application_schedule", args=[application.pk])
    assert client.post(url, {"kind": "interview", "due_at": soon, "details": "Video call"}).status_code == 302
    application.refresh_from_db()
    assert application.state == "INTERVIEW_SCHEDULED"

    first = service.appointment_reminders()
    assert first >= 1 and service.appointment_reminders() == 0
    assert NotificationOutbox.objects.filter(kind="appointment", subject__startswith="Interview").exists()

    page = client.get(reverse("application", args=[application.pk])).content.decode()
    assert "Video call" in page and "upcoming" in page and "Prepare for it" in page

    item = application.appointments.get()
    client.post(url, {"done": str(item.pk)})
    texts = [e.text for e in timeline.timeline(application)]
    assert "Interview marked done" in texts and any("interview recorded" in t for t in texts)


def test_a_dated_entry_needs_a_date_and_a_call_note_does_not(alex, job, user, client_for):
    application = submitted(alex, job)
    client = client_for(user)
    url = reverse("application_schedule", args=[application.pk])
    client.post(url, {"kind": "assessment", "details": "no date"})
    client.post(url, {"kind": "contact", "details": "Recruiter phoned"})
    assert list(Appointment.objects.values_list("kind", flat=True)) == ["contact"]


def test_follow_up_is_an_unsent_draft_built_from_the_record(alex, job, user, client_for, mailoutbox):
    application = submitted(alex, job)
    response = client_for(user).get(reverse("application_follow_up", args=[application.pk]))
    message = BytesParser(policy=policy.default).parsebytes(response.content)
    assert message["X-Unsent"] == "1" and job.title in message["Subject"]
    body = message.get_content()
    assert "REF-9" in body and alex.full_name in body and job.company in body
    assert not mailoutbox


def test_deadline_reminder_only_for_prepared_and_unsent_applications(alex, job):
    job.analysis = {**job.analysis, "deadline": (timezone.localdate() + dt.timedelta(days=2)).isoformat()}
    job.save()
    application = Application.objects.create(candidate=alex, job=job, state="REVIEW_REQUIRED")
    assert service.deadline_reminders() >= 1 and service.deadline_reminders() == 0
    NotificationOutbox.objects.all().delete()
    Application.objects.filter(pk=application.pk).update(state="AWAITING_RESPONSE")
    assert service.deadline_reminders() == 0


def test_response_times_count_only_recorded_replies(alex, job, org):
    application = submitted(alex, job, days=8)
    alex.recruiter_messages.create(
        application=application,
        message_id="<1@x>",
        sender="hr@example.com",
        subject="Hi",
        body="",
        classification="general",
        confidence=0.4,
    )
    (row,) = timeline.response_times([application])
    assert row == {"source": job.origin, "submitted": 1, "replied": 1, "median_days": 8.0, "small_sample": True}


def test_another_workspace_cannot_schedule(alex, job, other_user, client_for):
    application = submitted(alex, job)
    response = client_for(other_user).post(reverse("application_schedule", args=[application.pk]), {"kind": "contact"})
    assert response.status_code == 404 and not Appointment.objects.exists()
