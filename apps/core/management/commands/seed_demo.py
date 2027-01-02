from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.accounts.services import current_organization
from apps.core.demo import seed
from apps.jobs import matching, search
from apps.jobs.models import SavedSearch


class Command(BaseCommand):
    help = "Load synthetic demonstration candidates and jobs into an existing user's workspace."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, email, **options):
        user = User.objects.filter(email=email.lower()).first()
        if not user:
            raise CommandError("No such user. Register first.")
        candidates = seed(current_organization(user))
        for candidate in candidates:
            matching.match_all(candidate)
        if candidates:
            SavedSearch.objects.get_or_create(candidate=candidates[0], name=search.DEMO["name"], defaults=search.DEMO)
        self.stdout.write("Synthetic demonstration data loaded.")
