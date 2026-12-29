from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from apps.candidates.models import Candidate
from apps.core.storage import read_private


def candidates_for(request, write=False):
    return Candidate.objects.for_user(request.user, write=write)


def get_candidate(request, pk) -> Candidate:
    """404 for other tenants; POSTs additionally need write access."""
    candidate = get_object_or_404(candidates_for(request), pk=pk)
    if request.method not in ("GET", "HEAD") and not candidates_for(request, write=True).filter(pk=candidate.pk).exists():
        raise PermissionDenied("You have read-only access to this candidate")
    return candidate


def require_write_role(request):
    """For workspace-level objects such as jobs and sources."""
    if not request.user.memberships.filter(role__in=["owner", "admin", "member"]).exists():
        raise PermissionDenied("Read-only access")


def download(path: str, filename: str, content_type: str) -> HttpResponse:
    response = HttpResponse(read_private(path), content_type=content_type)
    safe = "".join(c for c in filename if c.isalnum() or c in " ._-") or "download"
    response["Content-Disposition"] = f'attachment; filename="{safe}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


def paginate(request, queryset, size=25):
    return Paginator(queryset, size).get_page(request.GET.get("page"))


def client_ip(request) -> str:
    """X-Real-IP is trusted only when a reverse proxy that overwrites it is configured."""
    if settings.TRUST_PROXY:
        return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", "")
    return request.META.get("REMOTE_ADDR", "")


def rate_limited(key: str, limit: int, window: int = 600) -> bool:
    cache.add(key, 0, window)
    try:
        return cache.incr(key) > limit
    except ValueError:
        return False
