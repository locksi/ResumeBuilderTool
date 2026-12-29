"""Drive one mock application through a running compose stack. Run inside the web container:

    docker compose exec -T web python manage.py shell < scripts/smoke_compose.py

Needs the `mock-site` service (tests.mock_site.server) and AUTOMATION_ALLOWED_HOSTS=mock-site:8765.
It never contacts anything outside the compose network.
"""

import time
import uuid

from apps.accounts.services import current_organization, register_user
from apps.applications import engine
from apps.applications.models import ApplicationPolicy
from apps.candidates.models import CandidateConsent
from apps.core.demo import seed
from apps.jobs.ingest import upsert
from apps.jobs.sources import RawJob
from apps.notifications.models import NotificationOutbox

run = uuid.uuid4().hex[:8]
user = register_user(f"smoke-{run}@example.com", uuid.uuid4().hex)
organization = current_organization(user)
alex = seed(organization)[0]
for kind in CandidateConsent.Kind.values:
    CandidateConsent.objects.create(candidate=alex, kind=kind, granted_by=user)
ApplicationPolicy.objects.filter(candidate=alex).update(
    mode="automatic", automatic_submission_enabled=True, dry_run=False, min_ats_score=60
)
url = f"http://mock-site:8765/questions?run={run}"
job, _ = upsert(
    organization,
    RawJob(
        external_id="",
        title="Infrastructure Engineer",
        company="Smoke Co",
        location="Remote - Worldwide",
        url=url,
        apply_url=url,
        description="Work from anywhere in the world.\nRequirements\n- Linux\n- Ansible\n- Docker\n- Python",
    ),
)
application = engine.prepare(engine.create_application(alex, job, user), user)
print("after prepare:", application.state, application.review_reasons)
# The mock site is plain HTTP, which the risk check flags, so a person approves it here.
if application.state == "REVIEW_REQUIRED":
    engine.approve(application, user)
for _ in range(90):
    application.refresh_from_db()
    sent = NotificationOutbox.objects.filter(user=user, kind="application_submitted", status="sent").exists()
    if application.state == "AWAITING_RESPONSE" and sent:
        break
    time.sleep(2)
print("final state:", application.state, application.confirmation_reference, application.review_reasons)
print("submission email sent:", sent)
raise SystemExit(0 if application.state == "AWAITING_RESPONSE" and sent else 1)
