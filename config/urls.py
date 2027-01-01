from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.generic import RedirectView

from apps.core import views as core
from apps.web import views_accounts as acc
from apps.web import views_ai as ai
from apps.web import views_applications as app
from apps.web import views_candidates as cand
from apps.web import views_email as mail
from apps.web import views_jobs as jobs
from apps.web import views_resumes as res

urlpatterns = [
    path("health/", core.health),
    path("ready/", core.ready),
    path("metrics", core.metrics),
    # The stock admin login would skip MFA and rate limiting; use the application's sign-in.
    path("admin/login/", RedirectView.as_view(url="/accounts/login/?next=/admin/", permanent=False)),
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.api.urls")),
    path("accounts/register/", acc.register, name="register"),
    path("accounts/login/", acc.sign_in, name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/verify/<str:token>/", acc.verify_email, name="verify_email"),
    path("accounts/password/", auth_views.PasswordChangeView.as_view(success_url="/settings/"), name="password_change"),
    path("accounts/reset/", acc.PasswordReset.as_view(), name="password_reset"),
    path("accounts/reset/sent/", auth_views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path("accounts/reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path("accounts/reset/done/", auth_views.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
    path("settings/", acc.account, name="account"),
    path("settings/mfa/", acc.mfa, name="mfa"),
    path("settings/ai/", ai.ai_settings, name="ai_settings"),
    path("", app.dashboard, name="dashboard"),
    path("candidates/", cand.candidate_list, name="candidates"),
    path("screening/", cand.screening_index, name="screening_index"),
    path("candidates/<uuid:pk>/access/", cand.candidate_access, name="candidate_access"),
    path("candidates/new/", cand.candidate_create, name="candidate_create"),
    path("candidates/<uuid:pk>/", cand.candidate_detail, name="candidate"),
    path("candidates/<uuid:pk>/edit/<str:part>/", cand.candidate_edit, name="candidate_edit"),
    path("candidates/<uuid:pk>/consent/<str:kind>/", cand.consent, name="consent"),
    path("candidates/<uuid:pk>/export/", cand.candidate_export, name="candidate_export"),
    path("candidates/<uuid:pk>/delete/", cand.candidate_delete, name="candidate_delete"),
    path("candidates/<uuid:pk>/upload/", cand.upload, name="upload"),
    path("candidates/<uuid:pk>/documents/<uuid:document>/", cand.review_document, name="review_document"),
    path("candidates/<uuid:pk>/documents/<uuid:document>/download/", cand.document_download, name="document_download"),
    path("candidates/<uuid:pk>/screening/", cand.screening, name="screening"),
    path("candidates/<uuid:pk>/match/", jobs.rematch, name="rematch"),
    path("candidates/<uuid:pk>/interview/<uuid:job>/", jobs.interview, name="interview"),
    path("candidates/<uuid:pk>/apply/<uuid:job>/", app.application_create, name="application_create"),
    path("candidates/<uuid:pk>/<str:section>/new/", cand.section_edit, name="section_new"),
    path("candidates/<uuid:pk>/<str:section>/<uuid:item>/", cand.section_edit, name="section_edit"),
    path("resumes/", res.resume_library, name="resumes"),
    path("resumes/new/", res.resume_create, name="resume_create"),
    path("resumes/<uuid:pk>/", res.resume_edit, name="resume"),
    path("resumes/<uuid:pk>/autosave/", res.resume_autosave, name="resume_autosave"),
    path("resumes/<uuid:pk>/preview/", res.resume_preview, name="resume_preview"),
    path("resumes/<uuid:pk>/do/<str:action>/", res.resume_action, name="resume_action"),
    path("versions/<uuid:pk>/export/<str:fmt>/", res.version_export, name="version_export"),
    path("versions/<uuid:pk>/compare/", res.version_compare, name="version_compare"),
    path("versions/<uuid:pk>/restore/", res.version_restore, name="version_restore"),
    path("ats/", res.ats_analyzer, name="ats"),
    path("jobs/", jobs.job_list, name="jobs"),
    path("jobs/import/", jobs.job_import, name="job_import"),
    path("jobs/recommended/", jobs.recommended, name="recommended"),
    path("jobs/sources/add/", jobs.source_add, name="source_add"),
    path("jobs/sources/<uuid:pk>/", jobs.source_action, name="source_action"),
    path("jobs/<uuid:pk>/", jobs.job_detail, name="job"),
    path("jobs/<uuid:pk>/do/", jobs.job_action, name="job_action"),
    path("preparation/", jobs.preparation, name="preparation"),
    path("letters/", jobs.letter_list, name="letters"),
    path("letters/<uuid:pk>/", jobs.letter_detail, name="letter"),
    path("letters/<uuid:pk>/export/<str:fmt>/", jobs.letter_export, name="letter_export"),
    path("applications/", app.application_list, name="applications"),
    path("applications/messages/", app.recruiter_messages, name="recruiter_messages"),
    path("applications/documents/<uuid:pk>/", app.application_document, name="application_document"),
    path("applications/<uuid:pk>/", app.application_detail, name="application"),
    path("applications/<uuid:pk>/do/", app.application_action, name="application_action"),
    path("applications/<uuid:pk>/email-draft/", app.application_email_draft, name="application_email_draft"),
    path("applications/<uuid:pk>/evidence/<uuid:evidence>/", app.evidence_screenshot, name="evidence_screenshot"),
    path("notifications/", app.notification_list, name="notifications"),
    path("analytics/", app.analytics, name="analytics"),
    path("settings/email/", mail.email_settings, name="email_settings"),
    path("settings/email/oauth/<str:kind>/callback/", mail.email_oauth_callback, name="email_oauth_callback"),
    path("settings/email/<uuid:pk>/", mail.mailbox_action, name="mailbox_action"),
    path("administration/", app.administration, name="administration"),
]
