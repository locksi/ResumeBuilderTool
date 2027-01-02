import pyotp
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from apps.accounts import security, services
from apps.accounts.models import Membership, Organization, User
from apps.applications.models import SupportingDocument
from apps.candidates.models import Candidate
from apps.core.storage import private_storage, save_private


def enable_mfa(user):
    secret = services.new_totp_secret()
    user.totp_secret_encrypted = services.encrypt(secret)
    user.save()
    return secret


def login(client, user, code, password):
    client.post(reverse("login"), {"email": user.email, "password": password, "code": code})
    return "_auth_user_id" in client.session


def test_recovery_codes_are_shown_once_and_work_once(client, user):
    user.set_password("a-long-test-password-1")
    user.save()
    client.force_login(user)
    client.post(reverse("mfa"), {"action": "start"})
    secret = client.session["totp_pending"]
    client.post(reverse("mfa"), {"action": "confirm", "code": pyotp.TOTP(secret).now()})
    page = client.get(reverse("account")).content.decode()
    codes = [chunk.split("</li>")[0] for chunk in page.split('class="font-mono">')[1].split("</ul>")[0].split("<li>")[1:]]
    assert len(codes) == 10 and "font-mono" not in client.get(reverse("account")).content.decode()
    assert not user.recovery_codes.filter(digest__in=codes).exists()  # only hashes are stored

    client.logout()
    assert not login(client, user, "000000", "a-long-test-password-1")
    assert login(client, user, codes[0].upper(), "a-long-test-password-1")
    client.logout()
    assert not login(client, user, codes[0], "a-long-test-password-1")
    assert not login(client, user, codes[1], "wrong-password")
    assert user.recovery_codes.filter(used_at__isnull=True).count() == 9


def test_a_person_can_end_their_other_sessions(user):
    mine, other = Client(), Client()
    mine.force_login(user)
    other.force_login(user)
    assert mine.get(reverse("account")).status_code == 200
    assert other.get(reverse("account"), headers={"user-agent": "Other browser"}).status_code == 200
    assert "Other browser" in mine.get(reverse("account")).content.decode()
    mine.post(reverse("sessions"), {"action": "others"})
    assert other.get(reverse("account")).status_code == 302  # signed out
    assert mine.get(reverse("account")).status_code == 200


def test_one_user_cannot_end_another_users_session(user, other_user):
    theirs, mine = Client(), Client()
    theirs.force_login(other_user)
    theirs.get(reverse("account"))
    mine.force_login(user)
    record = other_user.browser_sessions.get()
    assert mine.post(reverse("sessions"), {"session": str(record.pk)}).status_code == 404
    assert theirs.get(reverse("account")).status_code == 200


def test_account_export_holds_this_workspace_only(user, candidates, other_user, client):
    client.force_login(user)
    data = client.post(reverse("account_export")).json()
    assert data["account"]["email"] == user.email
    assert {c["candidate"]["full_name"] for c in data["candidates"]} == {c.full_name for c in candidates}
    client.force_login(other_user)
    assert client.post(reverse("account_export")).json()["candidates"] == []


def test_deleting_an_account_removes_its_own_workspace_and_files(
    client, user, org, candidates, other_user, django_capture_on_commit_callbacks
):
    user.set_password("a-long-test-password-1")
    user.save()
    path, digest = save_private("supporting", "pdf", b"%PDF-1.4 test")
    SupportingDocument.objects.create(candidate=candidates[0], kind="transcript", filename="t.pdf", path=path, sha256=digest)
    client.force_login(user)
    client.post(reverse("account_delete"), {"confirm": user.email, "password": "wrong"})
    assert User.objects.filter(pk=user.pk).exists()
    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse("account_delete"), {"confirm": user.email, "password": "a-long-test-password-1"})
    assert not User.objects.filter(pk=user.pk).exists()
    assert not Organization.objects.filter(pk=org.pk).exists() and not Candidate.objects.filter(organization_id=org.pk).exists()
    assert not private_storage().exists(path)
    assert User.objects.filter(pk=other_user.pk).exists()


def test_the_only_owner_of_a_shared_workspace_must_hand_it_over_first(user, org, other_user):
    Membership.objects.create(user=other_user, organization=org, role=Membership.Role.MEMBER)
    assert security.deletion_blocks(user)
    Membership.objects.filter(user=other_user, organization=org).update(role=Membership.Role.OWNER)
    security.delete_account(user)
    assert Organization.objects.filter(pk=org.pk).exists()


def test_encryption_key_rotation(user, settings):
    from cryptography.fernet import Fernet

    settings.FIELD_ENCRYPTION_KEY = old = Fernet.generate_key().decode()
    secret = enable_mfa(user)
    settings.FIELD_ENCRYPTION_KEY, settings.FIELD_ENCRYPTION_OLD_KEYS = Fernet.generate_key().decode(), [old]
    call_command("rotate_encryption_key")
    settings.FIELD_ENCRYPTION_OLD_KEYS = []
    user.refresh_from_db()
    assert services.decrypt(user.totp_secret_encrypted) == secret


def test_audit_export_is_limited_to_managed_workspaces(user, other_user, candidates, client):
    from apps.core import audit

    audit.record("test.event", actor=user, target=candidates[0])
    client.force_login(user)
    assert "test.event" in client.get(reverse("administration") + "?export=csv").content.decode()
    client.force_login(other_user)
    assert "test.event" not in client.get(reverse("administration") + "?export=csv").content.decode()
