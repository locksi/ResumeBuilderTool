from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter
from rest_framework.throttling import AnonRateThrottle

from . import extension, views

router = DefaultRouter()
router.register("candidates", views.CandidateViewSet)
router.register("resumes", views.ResumeViewSet)
router.register("jobs", views.JobViewSet)
router.register("applications", views.ApplicationViewSet)
router.register("notifications", views.NotificationViewSet)


class LoginThrottle(AnonRateThrottle):
    rate = "10/hour"


class TokenView(obtain_auth_token.cls):
    throttle_classes = [LoginThrottle]

    def post(self, request, *args, **kwargs):
        from rest_framework.exceptions import PermissionDenied

        from apps.accounts.models import User

        email = str(request.data.get("username", "")).lower()
        if User.objects.filter(email=email).exclude(totp_secret_encrypted="").exists():
            raise PermissionDenied("Token login is disabled for accounts with multi-factor authentication")
        return super().post(request, *args, **kwargs)


urlpatterns = [
    path("token/", TokenView.as_view()),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("analytics/", views.analytics),
    path("extension/me/", extension.me),
    path("extension/analyze/", extension.analyze),
    path("extension/import/", extension.import_vacancy),
    path("extension/prepare/", extension.prepare),
    path("extension/applications/", extension.applications),
    path("extension/applications/<uuid:pk>/fill/", extension.fill),
    path("extension/applications/<uuid:pk>/answer/", extension.answer),
    path("extension/applications/<uuid:pk>/submitted/", extension.submitted),
    path("", include(router.urls)),
]
