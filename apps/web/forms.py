import zoneinfo

from django import forms

from apps.accounts.models import User
from apps.applications.models import ApplicationPolicy, ScreeningAnswer
from apps.candidates.models import (
    Candidate,
    CandidatePreference,
    Certification,
    Education,
    Employment,
    Language,
    Project,
    Skill,
)
from apps.jobs.models import JobSource, SavedSearch
from apps.jobs.search import PRESETS

DATE = forms.DateInput(attrs={"type": "date"})


class LinesField(forms.CharField):
    """A list edited as one item per line (or comma separated)."""

    def __init__(self, *args, commas=False, upper=False, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("widget", forms.TextInput if commas else forms.Textarea(attrs={"rows": 4}))
        self.commas, self.upper = commas, upper
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        if isinstance(value, list):
            return (", " if self.commas else "\n").join(value)
        return value

    def to_python(self, value):
        parts = (value or "").replace(",", "\n").splitlines() if self.commas else (value or "").splitlines()
        return [p.strip().upper() if self.upper else p.strip() for p in parts if p.strip()]

    def has_changed(self, initial, data):
        return (initial or []) != self.to_python(data)


class RegisterForm(forms.Form):
    email = forms.EmailField()
    workspace = forms.CharField(max_length=160, required=False)
    password = forms.CharField(widget=forms.PasswordInput)

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("An account with this email already exists")
        return email

    def clean(self):
        from django.contrib.auth.password_validation import validate_password

        data = super().clean()
        if data.get("password"):
            validate_password(data["password"], User(email=data.get("email", "")))
        return data


class LoginForm(forms.Form):
    email = forms.EmailField()
    password = forms.CharField(widget=forms.PasswordInput)
    code = forms.CharField(required=False, label="Authenticator or recovery code (if enabled)")


class AccountForm(forms.ModelForm):
    timezone = forms.ChoiceField(choices=[(z, z) for z in sorted(zoneinfo.available_timezones())])

    class Meta:
        model = User
        fields = [
            "timezone",
            "notify_application_submitted",
            "notify_review_required",
            "notify_daily_summary",
            "notify_weekly_summary",
            "attach_documents_to_email",
        ]


class CandidateForm(forms.ModelForm):
    class Meta:
        model = Candidate
        fields = [
            "full_name",
            "preferred_name",
            "email",
            "phone",
            "country",
            "city",
            "headline",
            "summary",
            "linkedin_url",
            "github_url",
            "portfolio_url",
            "kill_switch",
        ]


class PreferenceForm(forms.ModelForm):
    desired_titles = LinesField()
    desired_industries = LinesField(commas=True)
    country_priority = LinesField(commas=True, upper=True, help_text="ISO codes, most preferred first")
    work_modes = forms.MultipleChoiceField(
        choices=[("remote", "Remote"), ("hybrid", "Hybrid"), ("onsite", "On-site")], required=False, widget=forms.CheckboxSelectMultiple
    )
    employment_types = forms.MultipleChoiceField(
        choices=[("full_time", "Full time"), ("part_time", "Part time"), ("contract", "Contract")],
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    authorized_countries = LinesField(commas=True, upper=True, help_text="Where you may legally work, e.g. JM, TT")
    citizenships = LinesField(commas=True, upper=True)
    security_clearances = LinesField(commas=True)
    excluded_companies = LinesField()

    class Meta:
        model = CandidatePreference
        exclude = ["candidate"]  # noqa: DJ006 - every other field is user-editable


class PolicyForm(forms.ModelForm):
    allowed_countries = LinesField(commas=True, upper=True, help_text="Empty = any country")

    class Meta:
        model = ApplicationPolicy
        exclude = ["candidate"]  # noqa: DJ006 - every other field is user-editable


_PROV = ["status"]


def section_form(model, fields, **declared):
    meta = type(
        "Meta",
        (),
        {
            "model": model,
            "fields": fields + _PROV,
            "widgets": {f: DATE for f in ("start_date", "end_date", "issued", "expires") if f in fields},
        },
    )
    return type(f"{model.__name__}Form", (forms.ModelForm,), {"Meta": meta, **declared})


SECTION_FORMS = {
    "employment": section_form(
        Employment,
        ["title", "employer", "location", "kind", "start_date", "end_date", "is_current", "bullets"],
        bullets=LinesField(),
        kind=forms.ChoiceField(choices=[("work", "Work"), ("military", "Military"), ("volunteer", "Volunteer")]),
    ),
    "education": section_form(Education, ["degree", "institution", "end_date", "in_progress", "details"]),
    "certifications": section_form(
        Certification,
        ["name", "issuer", "issued", "expires", "in_progress", "kind"],
        kind=forms.ChoiceField(choices=[(k, k.title()) for k in ("certification", "license", "training", "award")]),
    ),
    "skills": section_form(Skill, ["name", "category", "years", "level"]),
    "projects": section_form(Project, ["name", "url", "bullets"], bullets=LinesField()),
    "languages": section_form(Language, ["name", "level"]),
}


class ScreeningForm(forms.ModelForm):
    class Meta:
        model = ScreeningAnswer
        fields = ["question", "answer", "evidence", "expires_at", "approved"]
        widgets = {"expires_at": DATE, "question": forms.Textarea(attrs={"rows": 2}), "answer": forms.Textarea(attrs={"rows": 2})}


class SavedSearchForm(forms.ModelForm):
    preset = forms.ChoiceField(choices=[(key, label) for key, (label, _) in PRESETS.items()], label="Kind of role")
    titles = LinesField(help_text="One job title per line; empty means any title")
    salary_currency = forms.CharField(max_length=3, min_length=3, initial="USD")

    class Meta:
        model = SavedSearch
        fields = ["name", "preset", "titles", "min_salary", "salary_currency"]


class SourceForm(forms.ModelForm):
    class Meta:
        model = JobSource
        fields = ["kind", "identifier", "company_name", "interval_hours", "enabled", "kill_switch"]


class PasteJobForm(forms.Form):
    title = forms.CharField(max_length=250)
    company = forms.CharField(max_length=200, required=False)
    location = forms.CharField(max_length=250, required=False, help_text="e.g. 'Kingston, Jamaica' or 'Remote - Worldwide'")
    url = forms.URLField(required=False, assume_scheme="https")
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 14}), max_length=40000)
