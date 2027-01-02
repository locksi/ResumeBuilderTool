from django.db import models
from pgvector.django import VectorField

from apps.accounts.models import Organization
from apps.core.models import BaseModel


class JobSource(BaseModel):
    class Kind(models.TextChoices):
        GREENHOUSE = "greenhouse"
        LEVER = "lever"
        ASHBY = "ashby"
        SMARTRECRUITERS = "smartrecruiters", "SmartRecruiters"
        RECRUITEE = "recruitee"
        REMOTIVE = "remotive"
        REMOTEOK = "remoteok", "Remote OK"
        WEWORKREMOTELY = "weworkremotely", "We Work Remotely"
        JOBBANK = "jobbank", "Job Bank (Canada)"
        JAMAICA_OSC = "jamaica_osc", "Jamaican government (OSC)"
        CAREERS = "careers", "Employer careers page"
        RSS = "rss", "RSS or Atom feed"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="job_sources")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    identifier = models.CharField(
        max_length=400,
        help_text="Board name (Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee); search words (Remotive, Job Bank); tag, category or 'all' "
        "(Remote OK, We Work Remotely, OSC); or the page or feed address",
    )
    company_name = models.CharField(max_length=160, blank=True)
    enabled = models.BooleanField(default=True)
    kill_switch = models.BooleanField(default=False, help_text="Stops submissions for jobs from this source")
    interval_hours = models.PositiveSmallIntegerField(default=6)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True)
    consecutive_failures = models.PositiveIntegerField(default=0)
    last_counts = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "kind", "identifier"], name="uniq_source")]

    def __str__(self):
        return f"{self.kind}:{self.identifier}"


class Job(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="jobs")
    source = models.ForeignKey(JobSource, null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    origin = models.CharField(max_length=20, default="manual")
    external_id = models.CharField(max_length=200, blank=True)
    title = models.CharField(max_length=250)
    company = models.CharField(max_length=200, blank=True)
    location = models.CharField(max_length=250, blank=True)
    country = models.CharField(max_length=2, blank=True)
    is_remote = models.BooleanField(default=False)
    url = models.CharField(max_length=600, blank=True)
    apply_url = models.CharField(max_length=600, blank=True)
    description = models.TextField()
    analysis = models.JSONField(default=dict)
    content_hash = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64, db_index=True)
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=10, default="open")  # open / expired
    posted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    salary_min = models.PositiveBigIntegerField(null=True, blank=True, help_text="Per year, in salary_currency")
    salary_max = models.PositiveBigIntegerField(null=True, blank=True)
    salary_currency = models.CharField(max_length=3, blank=True)
    also_seen = models.JSONField(default=list, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    risk_status = models.CharField(max_length=20, default="LOW_RISK")
    risk_reasons = models.JSONField(default=list, blank=True)
    excluded = models.BooleanField(default=False)
    saved = models.BooleanField(default=False)
    embedding = VectorField(dimensions=256, null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "status"]), models.Index(fields=["organization", "url"])]

    def __str__(self):
        return f"{self.title} — {self.company}"


class JobVersion(BaseModel):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    description = models.TextField()
    analysis = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "number"], name="uniq_job_version")]


class SavedSearch(BaseModel):
    candidate = models.ForeignKey("candidates.Candidate", on_delete=models.CASCADE, related_name="searches")
    name = models.CharField(max_length=120)
    preset = models.CharField(max_length=24, default="any")
    titles = models.JSONField(default=list, blank=True)
    min_salary = models.PositiveBigIntegerField(null=True, blank=True, help_text="Per year")
    salary_currency = models.CharField(max_length=3, default="USD")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["candidate", "name"], name="uniq_saved_search")]

    def __str__(self):
        return self.name


class JobMatch(BaseModel):
    candidate = models.ForeignKey("candidates.Candidate", on_delete=models.CASCADE, related_name="matches")
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="matches")
    score = models.FloatField()
    eligibility = models.CharField(max_length=24)
    action = models.CharField(max_length=20)
    details = models.JSONField()
    profile_version = models.PositiveIntegerField()
    job_version = models.PositiveIntegerField()

    class Meta:
        ordering = ["-score"]
        constraints = [models.UniqueConstraint(fields=["candidate", "job"], name="uniq_match")]
