#!/usr/bin/env python
"""Run the application's AI tasks against a real model and record what the fact checks accept.

    uv run python scripts/evaluate_ai.py --provider ollama --model qwen2.5:1.5b [--write]

Inputs are synthetic. Nothing is stored: everything runs in a transaction that is rolled back.
"""

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_DEBUG", "1")

import django  # noqa: E402

django.setup()

from django.db import transaction  # noqa: E402

from apps.accounts.services import current_organization, register_user  # noqa: E402
from apps.ai_engine import assist, gateway  # noqa: E402
from apps.ai_engine.schemas import RewrittenBullets  # noqa: E402
from apps.applications import cover_letters  # noqa: E402
from apps.ats_engine.integrity import rewrite_problems  # noqa: E402
from apps.ats_engine.similarity import cosine  # noqa: E402
from apps.candidates.models import CandidateConsent  # noqa: E402
from apps.core.demo import seed  # noqa: E402
from apps.jobs import ingest  # noqa: E402
from apps.jobs.sources import RawJob  # noqa: E402
from apps.resumes.builder import from_profile  # noqa: E402

BULLETS = [
    "responsible for backups of the file server",
    "helped with resetting user passwords",
    "worked on patching Windows servers every month",
    "was responsible for answering the support phone",
    "responsible for managing stock in the warehouse",
    "did daily cash reconciliation for the front desk",
    "wrote documentation for new starters",
    "looked after the office network and printers",
    "took minutes at weekly operations meetings",
    "helped with onboarding of 12 new employees",
    "responsible for maintaining patient appointment records",
    "worked on a migration of email accounts to Microsoft 365",
    "checked deliveries against purchase orders",
    "responsible for scheduling 8 drivers",
    "prepared monthly sales reports in Excel",
    "was responsible for cleaning and sterilising equipment",
    "helped customers with returns and exchanges",
    "worked on Ansible playbooks for server setup",
    "responsible for fire safety checks",
    "entered invoices into the accounting system",
]
# (query, related, unrelated): does the model place the related text closer than the unrelated one?
PAIRS = [
    ("Administer Linux servers", "Looked after Unix machines in the data centre", "Prepared meals for a hotel kitchen"),
    ("Handle customer complaints", "Resolved issues raised by unhappy clients", "Welded steel frames"),
    ("Manage warehouse inventory", "Counted and tracked stock levels", "Taught primary school mathematics"),
    ("Process payroll", "Calculated staff wages each month", "Installed network cabling"),
    ("Care for patients on a ward", "Nursed people recovering from surgery", "Negotiated software licences"),
    ("Design marketing campaigns", "Planned advertising to promote a new product", "Repaired diesel engines"),
    ("Write unit tests", "Added automated checks for the code", "Drove a delivery van"),
    ("Reconcile bank accounts", "Matched ledger entries against statements", "Led guided tours"),
    ("Provide IT helpdesk support", "Fixed staff computer problems over the phone", "Poured concrete foundations"),
    ("Teach English", "Delivered language lessons to adults", "Audited financial statements"),
]


class Rollback(Exception):
    pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="ollama")
    parser.add_argument("--model", default="qwen2.5:1.5b")
    parser.add_argument("--embedding-model", default="all-minilm")
    parser.add_argument("--write", action="store_true", help="update docs/AI_EVALUATION.md")
    args = parser.parse_args()
    lines: list[str] = []
    try:
        with transaction.atomic():
            run(args, lines)
            raise Rollback
    except Rollback:
        pass
    report = "\n".join(lines) + "\n"
    print(report)
    if args.write:
        (ROOT / "docs" / "AI_EVALUATION.md").write_text(report)


def run(args, lines: list[str]) -> None:
    from apps.ai_engine.models import AIRequest, TaskRoute

    user = register_user("ai-eval@example.invalid", "not-a-real-password-1234")
    candidate = seed(current_organization(user))[0]
    CandidateConsent.objects.get_or_create(candidate=candidate, kind="external_ai")
    for task in ("rewrite_bullets", "professional_summary", "cover_letter", "interview_questions"):
        TaskRoute.objects.update_or_create(task=task, defaults={"provider": args.provider, "model": args.model})
    TaskRoute.objects.update_or_create(task="embeddings", defaults={"provider": args.provider, "model": args.embedding_model})
    check = gateway.test_connection(args.provider, args.model)
    if not check["ok"]:
        raise SystemExit(f"Cannot reach {args.provider}: {check['error']}")

    rows, accepted, started = [], 0, time.monotonic()
    for start in range(0, len(BULLETS), 4):
        batch = BULLETS[start : start + 4]
        result, _ = gateway.complete("rewrite_bullets", {"bullets": batch}, RewrittenBullets, candidate=candidate, use_cache=False)
        proposals = result.bullets if len(result.bullets) == len(batch) else [""] * len(batch)
        for original, proposal in zip(batch, proposals, strict=True):
            problems = rewrite_problems(original, proposal) if proposal else ["wrong number of bullets returned"]
            accepted += not problems
            rows.append((original, proposal, "; ".join(problems) or "accepted"))
    bullet_seconds = time.monotonic() - started

    _, summary = assist.draft_summary(from_profile(candidate), candidate)
    job, _ = ingest.upsert(
        candidate.organization,
        RawJob(
            external_id="",
            title="Infrastructure Engineer",
            company="Example Co",
            location="Remote - Worldwide",
            description="Responsibilities\n- Administer Linux servers.\nRequirements\n- Linux\n- Ansible",
            url="",
            apply_url="",
        ),
        origin="evaluation",
    )
    letter = cover_letters.create(candidate, job, use_ai=True)
    questions = assist.interview_questions(candidate, job)

    def closer(score) -> int:
        return sum(score(q, good) > score(q, bad) for q, good, bad in PAIRS)

    texts = [t for pair in PAIRS for t in pair]
    vectors, _ = gateway.embed(texts, candidate)
    index = {t: v for t, v in zip(texts, vectors, strict=True)}

    def neural(a: str, b: str) -> float:
        x, y = index[a], index[b]
        return sum(i * j for i, j in zip(x, y, strict=True)) / (sum(i * i for i in x) ** 0.5 * sum(j * j for j in y) ** 0.5)

    ledger = AIRequest.objects.filter(provider=args.provider)
    lines += [
        "# Local model evaluation",
        "",
        f"Measured with `scripts/evaluate_ai.py` against {args.provider}, model `{args.model}`, embeddings `{args.embedding_model}`,",
        f"on CPU only ({os.cpu_count()} cores). Inputs are synthetic and written by the developer; this is a smoke measurement,",
        "not a quality benchmark.",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Bullet rewrites accepted by the fact check | {accepted} of {len(BULLETS)} |",
        f"| Time for {len(BULLETS)} bullets | {bullet_seconds:.0f} s |",
        f"| Professional summary | {'accepted' if summary['accepted'] else 'rejected: ' + '; '.join(summary['problems'])} |",
        f"| Cover letter polish | {'accepted' if letter.meta['source'] == 'ai_polished' else 'rejected: ' + '; '.join(letter.meta.get('ai_rejected') or [letter.meta.get('ai_error', '')])} |",
        f"| Interview questions returned | {len(questions['technical'])} technical, {len(questions['behavioural'])} behavioural |",
        f"| Related text ranked above unrelated: offline lexical similarity | {closer(cosine)} of {len(PAIRS)} |",
        f"| Related text ranked above unrelated: {args.embedding_model} embeddings | {closer(neural)} of {len(PAIRS)} |",
        f"| Requests / failures in this run | {ledger.count()} / {ledger.filter(status='error').count()} |",
        "",
        "A rejected suggestion leaves the original text in place. The check looks for added facts and dropped",
        "limits; it cannot judge meaning, so accepted wording still needs the user's review. The similarity pairs",
        "were written to share few words, which favours embeddings.",
        "",
        "## Every bullet",
        "",
        "| Original | Model's suggestion | Fact check |",
        "|---|---|---|",
    ]
    lines += [f"| {o} | {p.replace('|', '/').strip()} | {verdict} |" for o, p, verdict in rows]


if __name__ == "__main__":
    main()
