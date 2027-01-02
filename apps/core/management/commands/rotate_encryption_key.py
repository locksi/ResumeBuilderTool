"""Rewrite every encrypted value with the current FIELD_ENCRYPTION_KEY.

Set the new key in FIELD_ENCRYPTION_KEY and the previous one in FIELD_ENCRYPTION_OLD_KEYS, run this, then remove the
previous key. Without a previous FIELD_ENCRYPTION_KEY, the old key is the one derived from DJANGO_SECRET_KEY: rotate
before changing DJANGO_SECRET_KEY.
"""

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.services import decrypt, encrypt
from apps.core.models import SystemSetting
from apps.notifications import smtp


class Command(BaseCommand):
    help = "Re-encrypt stored secrets with the current field encryption key."

    @transaction.atomic
    def handle(self, *args, **options):
        count = 0
        for model in apps.get_models():
            names = [f.name for f in model._meta.fields if f.name.endswith("_encrypted")]
            if not names:
                continue
            for row in model._default_manager.select_for_update():
                changed = {n: encrypt(decrypt(getattr(row, n))) for n in names if getattr(row, n)}
                if changed:
                    model._default_manager.filter(pk=row.pk).update(**changed)
                    count += len(changed)
        saved = SystemSetting.objects.select_for_update().filter(key=smtp.KEY).first()
        if saved and saved.value.get("password"):
            saved.value["password"] = encrypt(decrypt(saved.value["password"]))
            saved.save()
            count += 1
        self.stdout.write(f"Re-encrypted {count} value(s).")
