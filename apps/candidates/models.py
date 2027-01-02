"""Master candidate profile: the only authoritative source for generated documents."""

import datetime as dt

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.accounts.models import Membership, Organization
from apps.core.models import BaseModel


class VerificationStatus(models.TextChoices):
    VERIFIED = "VERIFIED"
    USER_CONFIRMED = "USER_CONFIRMED"
    UNVERIFIED = "UNVERIFIED"
    CONFLICTING = "CONFLICTING"
    EXPIRED = "EXPIRED"


# Only facts in these states may appear in generated documents or application answers.
TRUSTED_STATUSES = (VerificationStatus.VERIFIED, VerificationStatus.USER_CONFIRMED)


class CandidateQuerySet(models.QuerySet):
    def for_user(self, user, write: bool = False):
        """The single tenant-isolation rule. Every view and API endpoint scopes through this."""
        if not user.is_authenticated:
            return self.none()
        roles = [Membership.Role.OWNER, Membership.Role.ADMIN, Membership.Role.MEMBER]
        if not write:
            roles.append(Membership.Role.VIEWER)  # type: ignore[arg-type]
        full = Membership.objects.filter(user=user, role__in=roles).values("organization_id")
        limited = Membership.objects.filter(user=user, role=Membership.Role.LIMITED).values("organization_id")
        granted = Q(organization_id__in=limited, access_grants__user=user)
        if write:
            granted &= Q(access_grants__can_edit=True)
        return self.filter(Q(organization_id__in=full) | granted).distinct()


class Candidate(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="candidates")
    full_name = models.CharField(max_length=160)
    preferred_name = models.CharField(max_length=80, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    country = models.CharField(max_length=2, blank=True, help_text="ISO code, e.g. JM, CA, US")
    city = models.CharField(max_length=80, blank=True)
    linkedin_url = models.URLField(blank=True)
    github_url = models.URLField(blank=True)
    portfolio_url = models.URLField(blank=True)
    headline = models.CharField(max_length=160, blank=True)
    summary = models.TextField(blank=True)
    profile_version = models.PositiveIntegerField(default=1)
    kill_switch = models.BooleanField(default=False, help_text="Stops all submissions for this candidate")
    is_demo = models.BooleanField(default=False, help_text="Synthetic demonstration data")

    objects = CandidateQuerySet.as_manager()

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return self.full_name

    def touch_profile(self):
        type(self).objects.filter(pk=self.pk).update(profile_version=F("profile_version") + 1)
        self.refresh_from_db(fields=["profile_version"])


class CandidateAccess(BaseModel):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="access_grants")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    can_edit = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["candidate", "user"], name="uniq_candidate_access")]


class CandidateConsent(BaseModel):
    class Kind(models.TextChoices):
        EXTERNAL_AI = "external_ai", "Send profile data to an external AI provider"
        AUTO_SUBMIT = "auto_submit", "Submit applications automatically"
        EMAIL_MONITORING = "email_monitoring", "Analyse recruiter emails"
        SEND_EMAIL = "send_email", "Send applications by email from my account"

    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="consents")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    revoked_at = models.DateTimeField(null=True, blank=True)


def has_consent(candidate, kind: str) -> bool:
    return CandidateConsent.objects.filter(candidate=candidate, kind=kind, revoked_at__isnull=True).exists()


class CandidatePreference(BaseModel):
    candidate = models.OneToOneField(Candidate, on_delete=models.CASCADE, related_name="preference")
    desired_titles = models.JSONField(default=list, blank=True)
    desired_industries = models.JSONField(default=list, blank=True)
    country_priority = models.JSONField(default=list, blank=True, help_text="Ordered ISO codes")
    work_modes = models.JSONField(default=list, blank=True)  # remote / hybrid / onsite
    employment_types = models.JSONField(default=list, blank=True)  # full_time / part_time / contract
    min_salary = models.PositiveIntegerField(null=True, blank=True)
    preferred_salary = models.PositiveIntegerField(null=True, blank=True)
    salary_currency = models.CharField(max_length=3, default="USD")
    availability = models.CharField(max_length=80, blank=True)
    max_weekly_hours = models.PositiveSmallIntegerField(null=True, blank=True)
    willing_to_relocate = models.BooleanField(null=True, blank=True)
    authorized_countries = models.JSONField(default=list, blank=True, help_text="Where the candidate may legally work")
    requires_sponsorship = models.BooleanField(null=True, blank=True)
    citizenships = models.JSONField(default=list, blank=True)
    security_clearances = models.JSONField(default=list, blank=True)
    excluded_companies = models.JSONField(default=list, blank=True)
    discovery_interval_hours = models.PositiveSmallIntegerField(default=6)


class Provenance(BaseModel):
    source_document = models.ForeignKey("documents.Document", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    source_text = models.TextField(blank=True)
    extracted_at = models.DateTimeField(null=True, blank=True)
    confidence = models.FloatField(default=1.0)
    status = models.CharField(max_length=16, choices=VerificationStatus.choices, default=VerificationStatus.USER_CONFIRMED)

    class Meta:
        abstract = True


class Employment(Provenance):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="employment")
    title = models.CharField(max_length=160)
    employer = models.CharField(max_length=160, blank=True)
    location = models.CharField(max_length=120, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)
    kind = models.CharField(max_length=12, default="work")  # work / volunteer / military
    bullets = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-is_current", F("end_date").desc(nulls_last=True), F("start_date").desc(nulls_last=True)]


class Education(Provenance):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="education")
    degree = models.CharField(max_length=200)
    institution = models.CharField(max_length=200, blank=True)
    end_date = models.DateField(null=True, blank=True)
    in_progress = models.BooleanField(default=False)
    details = models.TextField(blank=True)

    class Meta:
        ordering = [F("end_date").desc(nulls_first=True)]


class Certification(Provenance):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="certifications")
    name = models.CharField(max_length=200)
    issuer = models.CharField(max_length=160, blank=True)
    issued = models.DateField(null=True, blank=True)
    expires = models.DateField(null=True, blank=True)
    kind = models.CharField(max_length=14, default="certification")  # certification/license/training/award
    in_progress = models.BooleanField(default=False, help_text="Being studied for; not yet awarded")

    def standing(self, today: dt.date | None = None) -> str:
        """held, in_progress or expired."""
        if self.in_progress:
            return "in_progress"
        return "expired" if self.expires and self.expires < (today or dt.date.today()) else "held"


class Skill(Provenance):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="skills")
    name = models.CharField(max_length=100)
    category = models.CharField(max_length=40, blank=True)
    years = models.FloatField(null=True, blank=True)
    level = models.CharField(
        max_length=12, blank=True, choices=[("", "Working skill"), ("exposure", "Exposure only"), ("proficient", "Proficient")]
    )

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["candidate", "name"], name="uniq_candidate_skill")]


class Project(Provenance):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="projects")
    name = models.CharField(max_length=160)
    url = models.URLField(blank=True)
    bullets = models.JSONField(default=list, blank=True)


class Language(Provenance):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="languages")
    name = models.CharField(max_length=60)
    level = models.CharField(max_length=40, blank=True)


SECTION_MODELS = {
    "employment": Employment,
    "education": Education,
    "certifications": Certification,
    "skills": Skill,
    "projects": Project,
    "languages": Language,
}
