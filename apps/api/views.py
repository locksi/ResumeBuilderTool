"""Versioned REST API. It calls the same services as the UI, so safeguards cannot be bypassed."""

from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.services import current_organization
from apps.analytics import metrics
from apps.applications import engine
from apps.applications.models import Application
from apps.applications.states import InvalidTransition
from apps.ats_engine.job_analysis import analyze_job
from apps.ats_engine.optimizer import assess
from apps.candidates.models import SECTION_MODELS, Candidate
from apps.documents.files import InvalidDocument
from apps.documents.services import import_document
from apps.jobs import ingest, matching
from apps.jobs.models import Job
from apps.jobs.sources import RawJob
from apps.notifications.models import NotificationOutbox
from apps.resumes import services as resume_services
from apps.resumes.models import Resume
from apps.resumes.render import FORMATS
from apps.resumes.schema import ResumeContent
from apps.resumes.templates_catalog import TEMPLATES
from apps.web.common import download


class CandidateScoped:
    """Object-level permission: querysets are limited to the caller's candidates."""

    def candidates(self):
        return Candidate.objects.for_user(self.request.user, write=self.request.method not in SAFE_METHODS)

    def candidate(self, pk):
        found = self.candidates().filter(pk=pk).first() if _is_uuid(pk) else None
        if not found:
            raise PermissionDenied("Candidate not found or not accessible")
        return found


def _is_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


class CandidateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Candidate
        exclude = ["organization"]
        read_only_fields = ["profile_version", "is_demo"]


class CandidateViewSet(CandidateScoped, viewsets.ModelViewSet):
    serializer_class = CandidateSerializer
    queryset = Candidate.objects.none()

    def get_queryset(self):
        return self.candidates()

    def perform_create(self, serializer):
        if not self.request.user.memberships.filter(role__in=["owner", "admin", "member"]).exists():
            raise PermissionDenied()
        serializer.save(organization=current_organization(self.request.user))

    def perform_update(self, serializer):
        serializer.save().touch_profile()

    def perform_destroy(self, instance):
        from apps.candidates.services import delete_candidate

        if not self.request.user.memberships.filter(organization=instance.organization, role__in=["owner", "admin"]).exists():
            raise PermissionDenied("Only an owner or admin can delete a candidate")
        delete_candidate(instance, self.request.user)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True)
    def facts(self, request, pk=None):
        from django.forms.models import model_to_dict

        candidate = self.get_object()
        return Response({key: [model_to_dict(r) for r in getattr(candidate, key).all()] for key in SECTION_MODELS})

    @extend_schema(
        request={"multipart/form-data": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}},
        responses=OpenApiTypes.OBJECT,
    )
    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser])
    def documents(self, request, pk=None):
        upload = request.FILES.get("file")
        if not upload:
            raise ValidationError({"file": "required"})
        try:
            document = import_document(self.get_object(), upload.name, upload.read(), request.user)
        except InvalidDocument as exc:
            raise ValidationError({"file": str(exc)})
        return Response({"id": document.pk, "extraction": document.extraction.data, "conflicts": document.extraction.conflicts}, status=201)


class ResumeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Resume
        fields = ["id", "candidate", "name", "template", "settings", "draft", "job", "created_at"]
        read_only_fields = ["draft", "job", "settings"]


class ResumeViewSet(CandidateScoped, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = ResumeSerializer
    queryset = Resume.objects.none()

    def get_queryset(self):
        return Resume.objects.filter(candidate__in=self.candidates())

    def create(self, request, *args, **kwargs):
        candidate = self.candidate(request.data.get("candidate"))
        template = request.data.get("template", "ats_standard")
        if template not in TEMPLATES:
            raise ValidationError({"template": "unknown"})
        resume = resume_services.create_resume(candidate, str(request.data.get("name") or "Resume")[:160], template, user=request.user)
        return Response(self.get_serializer(resume).data, status=201)

    @extend_schema(responses=OpenApiTypes.BINARY)
    @action(detail=True, url_path="export/(?P<fmt>[a-z]+)")
    def export(self, request, pk=None, fmt=None):
        if fmt not in FORMATS:
            raise ValidationError({"format": "unknown"})
        export = resume_services.export_version(self.get_object().versions.first(), fmt)
        return download(export.path, f"resume.{fmt}", FORMATS[fmt])

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def ats(self, request, pk=None):
        resume = self.get_object()
        description = str(request.data.get("description", ""))[:40000]
        if not description:
            raise ValidationError({"description": "required"})
        analysis = analyze_job(str(request.data.get("title", ""))[:250], description)
        return Response(assess(ResumeContent.model_validate(resume.draft), analysis, resume.candidate, resume.template, resume.settings))


class JobSerializer(serializers.ModelSerializer):
    class Meta:
        model = Job
        exclude = ["embedding", "organization", "fingerprint", "content_hash"]
        read_only_fields = ["analysis", "version", "status", "risk_status", "risk_reasons", "source", "origin", "last_seen_at"]


class JobViewSet(CandidateScoped, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = JobSerializer
    queryset = Job.objects.none()

    def get_queryset(self):
        jobs = Job.objects.filter(organization__memberships__user=self.request.user)
        if q := self.request.query_params.get("q"):
            jobs = jobs.filter(title__icontains=q)
        return jobs.distinct()

    def create(self, request, *args, **kwargs):
        if not request.user.memberships.filter(role__in=["owner", "admin", "member"]).exists():
            raise PermissionDenied()
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        raw = RawJob(
            external_id="",
            title=d["title"],
            company=d.get("company", ""),
            location=d.get("location", ""),
            description=d["description"],
            url=d.get("url", ""),
            apply_url=d.get("apply_url", ""),
        )
        job, outcome = ingest.upsert(current_organization(request.user), raw, origin="api")
        return Response({**self.get_serializer(job).data, "outcome": outcome}, status=201 if outcome == "created" else 200)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, url_path="match/(?P<candidate_id>[0-9a-f-]+)")
    def match(self, request, pk=None, candidate_id=None):
        """Includes the eligibility assessment."""
        job = self.get_object()
        candidate = self.candidate(candidate_id)
        if candidate.organization_id != job.organization_id:
            raise PermissionDenied()
        return Response(matching.compute(candidate, job))


class ApplicationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Application
        fields = [
            "id",
            "candidate",
            "job",
            "state",
            "match_score",
            "ats_score",
            "eligibility",
            "review_reasons",
            "submitted_at",
            "confirmation_reference",
            "created_at",
        ]
        read_only_fields = [f for f in fields if f not in ("candidate", "job")]
        validators = []


class ApplicationViewSet(
    CandidateScoped, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet
):
    serializer_class = ApplicationSerializer
    queryset = Application.objects.none()

    def get_queryset(self):
        items = Application.objects.filter(candidate__in=self.candidates())
        if state := self.request.query_params.get("state"):
            items = items.filter(state=state)
        return items

    def create(self, request, *args, **kwargs):
        """Prepares a package. Idempotent per candidate and job."""
        candidate = self.candidate(request.data.get("candidate"))
        job = (
            Job.objects.filter(pk=request.data.get("job"), organization=candidate.organization).first()
            if _is_uuid(request.data.get("job"))
            else None
        )
        if not job:
            raise ValidationError({"job": "not found"})
        if existing := candidate.applications.filter(job=job).first():
            return Response(self.get_serializer(existing).data, status=200)
        application = engine.prepare(engine.create_application(candidate, job, request.user), request.user)
        return Response(self.get_serializer(application).data, status=201)

    def _act(self, function):
        application = self.get_object()
        try:
            function(application, self.request.user)
        except (engine.ApplicationError, InvalidTransition) as exc:
            return Response(
                {"error": {"status": 409, "detail": str(exc), "request_id": self.request.request_id}}, status=status.HTTP_409_CONFLICT
            )
        application.refresh_from_db()
        return Response(self.get_serializer(application).data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._act(engine.approve)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._act(engine.cancel)


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationOutbox
        fields = ["id", "kind", "subject", "body", "status", "created_at", "sent_at"]


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = NotificationSerializer
    queryset = NotificationOutbox.objects.none()
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return NotificationOutbox.objects.filter(user=self.request.user)


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
def analytics(request):
    return Response(metrics.dashboard(Candidate.objects.for_user(request.user)))
