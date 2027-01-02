from django.conf import settings
from django.db import models

from apps.candidates.models import Candidate
from apps.core.models import BaseModel


class ApplicationPolicy(BaseModel):
    class Mode(models.TextChoices):
        MANUAL = "manual"
        HYBRID = "hybrid"
        AUTOMATIC = "automatic"

    candidate = models.OneToOneField(Candidate, on_delete=models.CASCADE, related_name="policy")
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.HYBRID)
    automatic_submission_enabled = models.BooleanField(default=False)
    dry_run = models.BooleanField(default=True, help_text="Fill forms but never press submit")
    auto_prepare = models.BooleanField(
        default=False, help_text="Hybrid and automatic modes: build packages for qualifying vacancies as they are found"
    )
    min_match_score = models.PositiveSmallIntegerField(default=80)
    min_ats_score = models.PositiveSmallIntegerField(default=85)
    max_per_day = models.PositiveSmallIntegerField(default=10)
    max_per_week = models.PositiveSmallIntegerField(default=50)
    max_per_company_per_week = models.PositiveSmallIntegerField(default=2)
    company_cooldown_days = models.PositiveSmallIntegerField(default=0)
    follow_up_days = models.PositiveSmallIntegerField(default=10, help_text="Remind after this many days without a reply (0 = never)")
    require_verified_eligibility = models.BooleanField(default=True)
    allowed_countries = models.JSONField(default=list, blank=True)


class ScreeningAnswer(BaseModel):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="screening_answers")
    question = models.TextField()
    normalized = models.CharField(max_length=500)
    answer = models.TextField()
    evidence = models.TextField(blank=True)
    status = models.CharField(max_length=16, default="USER_CONFIRMED")
    approved = models.BooleanField(default=True)
    confirmed_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["candidate", "normalized"], name="uniq_screening_answer")]


class CoverLetter(BaseModel):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="cover_letters")
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="cover_letters")
    number = models.PositiveIntegerField(default=1)
    style = models.CharField(max_length=20, default="formal")
    text = models.TextField()
    meta = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["candidate", "job", "number"], name="uniq_letter_version")]


class SendingAccount(BaseModel):
    """The candidate's own outgoing mail, used only for their applications."""

    candidate = models.OneToOneField(Candidate, on_delete=models.CASCADE, related_name="sending_account")
    kind = models.CharField(max_length=12, choices=[("smtp", "SMTP"), ("gmail", "Gmail"), ("microsoft", "Microsoft 365 / Outlook")])
    address = models.EmailField()
    host = models.CharField(max_length=253, blank=True)
    port = models.PositiveIntegerField(default=587)
    security = models.CharField(max_length=8, default="starttls", choices=[("starttls", "STARTTLS"), ("ssl", "SSL"), ("none", "None")])
    username = models.CharField(max_length=254, blank=True)
    secret_encrypted = models.TextField(blank=True)  # SMTP password or OAuth refresh token


class Application(BaseModel):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="applications")
    job = models.ForeignKey("jobs.Job", on_delete=models.PROTECT, related_name="applications")
    state = models.CharField(max_length=24, default="DISCOVERED", db_index=True)
    resume_version = models.ForeignKey("resumes.ResumeVersion", null=True, blank=True, on_delete=models.SET_NULL)
    cover_letter = models.ForeignKey(CoverLetter, null=True, blank=True, on_delete=models.SET_NULL)
    match_score = models.FloatField(null=True, blank=True)
    ats_score = models.FloatField(null=True, blank=True)
    eligibility = models.CharField(max_length=24, blank=True)
    answers = models.JSONField(default=list, blank=True)
    review_reasons = models.JSONField(default=list, blank=True)
    report = models.JSONField(default=dict, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    submitted_at = models.DateTimeField(null=True, blank=True)
    confirmation_reference = models.CharField(max_length=200, blank=True)
    adapter = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["candidate", "job"], name="uniq_candidate_job_application")]


class ApplicationDocument(BaseModel):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField(max_length=12)  # resume / cover_letter
    filename = models.CharField(max_length=160)
    path = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)


class ApplicationStateTransition(BaseModel):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="transitions")
    previous = models.CharField(max_length=24)
    new = models.CharField(max_length=24)
    trigger = models.CharField(max_length=60)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    reason = models.TextField(blank=True)
    evidence = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["created_at"]


class ApplicationAttempt(BaseModel):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="attempts")
    adapter = models.CharField(max_length=40)
    dry_run = models.BooleanField()
    outcome = models.CharField(max_length=24, default="started")
    log = models.JSONField(default=list, blank=True)


class SubmissionEvidence(BaseModel):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="evidence")
    kind = models.CharField(max_length=30)
    text = models.TextField(blank=True)
    screenshot_path = models.CharField(max_length=255, blank=True)


class EmailApplication(BaseModel):
    """One message. "accepted" means a mail server took it, which is not proof that anyone received or read it."""

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="emails")
    recipient = models.EmailField()
    subject = models.CharField(max_length=200)
    message_id = models.CharField(max_length=255, unique=True)
    status = models.CharField(max_length=12, default="queued")  # queued/dry_run/accepted/delivered/acknowledged/bounced/failed/unknown
    detail = models.CharField(max_length=200, blank=True)
    attachments = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]


class SupportingDocument(BaseModel):
    """A certificate, transcript or similar that the candidate may choose to attach to a particular application."""

    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="supporting_documents")
    kind = models.CharField(
        max_length=12,
        choices=[
            ("certificates", "Certificates"),
            ("transcript", "Transcript"),
            ("identity", "Identification / police record"),
            ("references", "References"),
        ],
    )
    filename = models.CharField(max_length=160)
    path = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)

    def __str__(self):
        return f"{self.get_kind_display()}: {self.filename}"


class Appointment(BaseModel):
    """A dated thing to do about an application, or a note of a conversation. Entered by a person."""

    class Kind(models.TextChoices):
        INTERVIEW = "interview", "Interview"
        ASSESSMENT = "assessment", "Assessment"
        FOLLOW_UP = "follow_up", "Follow-up"
        CONTACT = "contact", "Call or message"

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="appointments")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    due_at = models.DateTimeField(null=True, blank=True)
    details = models.TextField(blank=True)
    done_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["due_at", "created_at"]
