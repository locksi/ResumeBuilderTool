import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.models import Membership, User
from apps.accounts.services import current_organization
from apps.applications.models import ScreeningAnswer
from apps.applications.policy import policy_for
from apps.applications.screening import normalise
from apps.candidates import services
from apps.candidates.models import SECTION_MODELS, CandidateAccess, CandidateConsent, CandidatePreference, has_consent
from apps.core import audit
from apps.documents.files import InvalidDocument
from apps.documents.models import Document
from apps.documents.services import import_document, merge_extraction

from .common import candidates_for, download, get_candidate, require_write_role
from .forms import SECTION_FORMS, CandidateForm, PolicyForm, PreferenceForm, ScreeningForm


@login_required
def candidate_list(request):
    return render(request, "web/candidate_list.html", {"candidates": candidates_for(request)})


@login_required
def candidate_create(request):
    require_write_role(request)
    form = CandidateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.instance.organization = current_organization(request.user)
        candidate = form.save()
        audit.record("candidate.created", actor=request.user, target=candidate)
        return redirect("candidate", candidate.pk)
    return render(request, "web/form.html", {"form": form, "title": "New candidate profile"})


@login_required
def candidate_detail(request, pk):
    candidate = get_candidate(request, pk)
    sections = [(key, list(getattr(candidate, key).all())) for key in SECTION_MODELS]
    consents = [(kind, label, has_consent(candidate, kind)) for kind, label in CandidateConsent.Kind.choices]
    return render(
        request,
        "web/candidate_detail.html",
        {
            "c": candidate,
            "sections": sections,
            "consents": consents,
            "can_manage_access": _can_manage_access(request.user, candidate),
            "grants": candidate.access_grants.select_related("user"),
            "documents": candidate.documents.all(),
            "resumes": candidate.resumes.all()[:10],
            "years": services.total_experience_years(candidate),
        },
    )


@login_required
def candidate_edit(request, pk, part):
    candidate = get_candidate(request, pk)
    if part == "profile":
        form_class, instance = CandidateForm, candidate
    elif part == "preferences":
        form_class, instance = PreferenceForm, CandidatePreference.objects.get_or_create(candidate=candidate)[0]
    elif part == "policy":
        form_class, instance = PolicyForm, policy_for(candidate)
    else:
        raise Http404
    form = form_class(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        if part != "policy":
            candidate.touch_profile()
        audit.record(f"candidate.{part}_updated", actor=request.user, target=candidate, fields=form.changed_data)
        messages.success(request, "Saved.")
        return redirect("candidate", pk)
    return render(request, "web/form.html", {"form": form, "title": f"{candidate.full_name}: {part}", "back": candidate})


@login_required
def section_edit(request, pk, section, item=None):
    candidate = get_candidate(request, pk)
    if section not in SECTION_FORMS:
        raise Http404
    instance = get_object_or_404(getattr(candidate, section), pk=item) if item else SECTION_MODELS[section](candidate=candidate)
    if request.method == "POST" and request.POST.get("delete") and item:
        instance.delete()
        candidate.touch_profile()
        return redirect("candidate", pk)
    form = SECTION_FORMS[section](request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        candidate.touch_profile()
        return redirect("candidate", pk)
    return render(
        request,
        "web/form.html",
        {
            "form": form,
            "title": f"{section.title()} — {candidate.full_name}",
            "back": candidate,
            "deletable": bool(item),
            "source_text": getattr(instance, "source_text", ""),
        },
    )


@login_required
@require_POST
def consent(request, pk, kind):
    candidate = get_candidate(request, pk)
    if kind not in CandidateConsent.Kind.values:
        raise Http404
    from django.utils import timezone

    if request.POST.get("grant") == "1":
        if not has_consent(candidate, kind):
            CandidateConsent.objects.create(candidate=candidate, kind=kind, granted_by=request.user)
    else:
        candidate.consents.filter(kind=kind, revoked_at__isnull=True).update(revoked_at=timezone.now())
    audit.record("candidate.consent", actor=request.user, target=candidate, kind=kind, granted=request.POST.get("grant") == "1")
    return redirect("candidate", pk)


@login_required
def candidate_export(request, pk):
    candidate = get_candidate(request, pk)
    audit.record("candidate.exported", actor=request.user, target=candidate)
    if request.GET.get("files"):
        archive = HttpResponse(services.export_archive(candidate), content_type="application/zip")
        archive["Content-Disposition"] = 'attachment; filename="candidate-export.zip"'
        archive["Cache-Control"] = "private, no-store"
        return archive
    response = HttpResponse(json.dumps(services.export_candidate(candidate), indent=2), content_type="application/json")
    response["Content-Disposition"] = 'attachment; filename="candidate-export.json"'
    return response


@login_required
def candidate_delete(request, pk):
    candidate = get_candidate(request, pk)
    if not request.user.memberships.filter(organization=candidate.organization, role__in=["owner", "admin"]).exists():
        messages.error(request, "Only an owner or admin can delete a candidate.")
        return redirect("candidate", pk)
    if request.method == "POST" and request.POST.get("confirm") == candidate.full_name:
        services.delete_candidate(candidate, request.user)
        messages.success(request, "Candidate and stored files deleted.")
        return redirect("candidates")
    return render(request, "web/candidate_delete.html", {"c": candidate})


@login_required
@require_POST
def upload(request, pk):
    candidate = get_candidate(request, pk)
    last = None
    for handle in request.FILES.getlist("files")[:10]:
        try:
            last = import_document(candidate, handle.name, handle.read(), request.user)
        except InvalidDocument as exc:
            messages.error(request, f"{handle.name}: {exc}")
    return redirect("review_document", pk, last.pk) if last else redirect("candidate", pk)


ITEM_GROUPS = ["employment", "education", "certifications", "skills", "languages", "projects"]


@login_required
def review_document(request, pk, document):
    candidate = get_candidate(request, pk)
    doc = get_object_or_404(Document, pk=document, candidate=candidate)
    extraction = doc.extraction
    data = extraction.data
    if request.method == "POST":
        approved = {
            "contact": {k: request.POST.get(f"contact_{k}", "").strip() for k in data["contact"] if request.POST.get(f"use_contact_{k}")}
        }
        if request.POST.get("use_summary"):
            approved["summary"] = request.POST.get("summary", "")
        try:
            for group in ITEM_GROUPS:
                approved[group] = []
                for index, original in enumerate(data.get(group, [])):
                    if not request.POST.get(f"use_{group}_{index}"):
                        continue
                    item = dict(original)
                    for key, value in original.items():
                        field = f"{group}_{index}_{key}"
                        if field not in request.POST:
                            continue
                        text = request.POST[field].strip()
                        if key == "bullets":
                            item[key] = [line.strip() for line in text.splitlines() if line.strip()]
                        else:
                            item[key] = text or (None if value is None or key.endswith(("date", "issued", "expires")) else "")
                    approved[group].append(item)
            counts = merge_extraction(extraction, approved, request.user)
            messages.success(request, "Added to the master profile: " + ", ".join(f"{v} {k}" for k, v in counts.items() if v))
            return redirect("candidate", pk)
        except (InvalidDocument, ValueError) as exc:
            messages.error(request, f"Could not merge: {exc}")
    editable = {
        "title",
        "employer",
        "location",
        "start_date",
        "end_date",
        "bullets",
        "degree",
        "institution",
        "name",
        "issuer",
        "issued",
        "expires",
        "level",
        "category",
    }
    groups = [
        (
            g,
            [
                (i, item, [(k, "\n".join(v) if isinstance(v, list) else (v or ""), k) for k, v in item.items() if k in editable])
                for i, item in enumerate(data.get(g, []))
            ],
        )
        for g in ITEM_GROUPS
    ]
    return render(request, "web/review_document.html", {"c": candidate, "doc": doc, "x": extraction, "data": data, "groups": groups})


@login_required
def document_download(request, pk, document):
    candidate = get_candidate(request, pk)
    doc = get_object_or_404(Document, pk=document, candidate=candidate)
    audit.record("document.downloaded", actor=request.user, target=candidate, document=str(doc.pk))
    return download(doc.path, doc.original_name, doc.mime)


@login_required
def screening(request, pk):
    candidate = get_candidate(request, pk)
    instance = ScreeningAnswer(candidate=candidate)
    if request.GET.get("edit"):
        instance = get_object_or_404(candidate.screening_answers, pk=request.GET["edit"])
    form = ScreeningForm(
        request.POST or None, instance=instance, initial={} if instance.question else {"question": request.GET.get("q", "")}
    )
    if request.method == "POST":
        if delete := request.POST.get("delete"):
            get_object_or_404(candidate.screening_answers, pk=delete).delete()
            return redirect("screening", pk)
        if form.is_valid():
            record = form.save(commit=False)
            record.normalized, record.status = normalise(record.question), "USER_CONFIRMED"
            ScreeningAnswer.objects.update_or_create(
                candidate=candidate,
                normalized=record.normalized,
                defaults={k: getattr(record, k) for k in ("question", "answer", "evidence", "expires_at", "approved", "status")},
            )
            return redirect("screening", pk)
    return render(request, "web/screening.html", {"c": candidate, "form": form, "answers": candidate.screening_answers.all()})


def _can_manage_access(user, candidate) -> bool:
    return Membership.objects.filter(user=user, organization_id=candidate.organization_id, role__in=["owner", "admin"]).exists()


@login_required
@require_POST
def candidate_access(request, pk):
    """Owners and admins decide who with limited access may see or edit one candidate."""
    candidate = get_candidate(request, pk)
    if not _can_manage_access(request.user, candidate):
        raise PermissionDenied("Only a workspace owner or admin can change access")
    if grant_id := request.POST.get("revoke"):
        grant = get_object_or_404(candidate.access_grants, pk=grant_id)
        grant.delete()
        audit.record("candidate.access_revoked", actor=request.user, target=candidate)
        return redirect("candidate", pk)
    user = User.objects.filter(email__iexact=request.POST.get("email", "").strip(), is_active=True).first()
    if user is None:
        messages.error(request, "No account has that email address. Ask them to register first.")
        return redirect("candidate", pk)
    membership, _ = Membership.objects.get_or_create(
        user=user, organization_id=candidate.organization_id, defaults={"role": Membership.Role.LIMITED}
    )
    if membership.role != Membership.Role.LIMITED:
        messages.info(request, "That person already has access to every candidate in this workspace.")
    else:
        CandidateAccess.objects.update_or_create(candidate=candidate, user=user, defaults={"can_edit": bool(request.POST.get("can_edit"))})
        audit.record("candidate.access_granted", actor=request.user, target=candidate, user=str(user.pk))
    return redirect("candidate", pk)


@login_required
def screening_index(request):
    return render(request, "web/screening_index.html", {"candidates": candidates_for(request)})
