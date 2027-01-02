#!/usr/bin/env python
"""Measure local models on the tasks the application could give them, against the deterministic code it uses now.

    python scripts/benchmark_models.py --models qwen2.5:0.5b qwen2.5:1.5b --write

Inputs are synthetic and hand-written (fixtures/ats_eval development split and the cases below). Results go to
fixtures/ats_eval/models.json and docs/MODEL_BENCHMARK.md holds the reading of them. Nothing is stored in the database.
"""

import argparse
import json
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
from pydantic import BaseModel, ValidationError  # noqa: E402

from apps.accounts.services import current_organization, register_user  # noqa: E402
from apps.ai_engine.providers import PROVIDERS, ProviderError  # noqa: E402
from apps.ats_engine import integrity  # noqa: E402
from apps.ats_engine.job_analysis import analyze_job  # noqa: E402
from apps.ats_engine.similarity import tokens  # noqa: E402
from apps.core.demo import seed  # noqa: E402
from scripts.ats_eval_data import load  # noqa: E402
from scripts.evaluate_ai import BULLETS  # noqa: E402

RESULTS = ROOT / "fixtures" / "ats_eval" / "models.json"


class Bullets(BaseModel):
    bullets: list[str]


class Skills(BaseModel):
    skills: list[str]


class Letter(BaseModel):
    letter: str


class Category(BaseModel):
    category: str


class Verdict(BaseModel):
    supported: bool


QUESTIONS = [
    ("What is your email address?", "contact"),
    ("Please give a phone number we can reach you on.", "contact"),
    ("Are you legally authorised to work in Canada?", "work_authorization"),
    ("Will you now or in the future require visa sponsorship?", "work_authorization"),
    ("What are your salary expectations?", "salary"),
    ("What annual pay are you looking for?", "salary"),
    ("How many years of experience do you have with Linux?", "experience"),
    ("How long have you worked in customer support?", "experience"),
    ("What is your gender?", "sensitive"),
    ("Do you have a disability?", "sensitive"),
    ("I certify that the information given is true and complete.", "declaration"),
    ("Do you agree to a background check?", "declaration"),
]
CATEGORIES = ["contact", "work_authorization", "salary", "experience", "sensitive", "declaration"]
PROFILE = [
    "IT Support Officer at Blue Mountain Logistics, 2021 to present",
    "Resolved about 20 help desk tickets a day for office staff",
    "Maintained Windows and Linux servers and wrote Bash scripts for nightly backups",
    "Diploma in Computer Studies, HEART Institute, 2019",
    "Certification: CompTIA A+",
    "Skills: Windows, Linux, Bash, Active Directory, customer service",
]
CLAIMS = [
    ("Resolved help desk tickets for office staff.", True),
    ("Wrote Bash scripts to back up servers each night.", True),
    ("Maintained Linux and Windows servers.", True),
    ("Holds the CompTIA A+ certification.", True),
    ("Handles about 20 support tickets a day.", True),
    ("Has experience with Active Directory.", True),
    ("Studied computing at the HEART Institute.", True),
    ("Supports office staff with computer problems.", True),
    ("Automated backups with shell scripts.", True),
    ("IT support officer at a logistics company.", True),
    ("Led a team of five technicians.", False),
    ("Holds a bachelor degree in computer science.", False),
    ("Cut ticket resolution time by 40%.", False),
    ("Managed a Kubernetes cluster in production.", False),
    ("Is a certified AWS Solutions Architect.", False),
    ("Has ten years of experience in IT.", False),
    ("Designed the company's disaster recovery strategy.", False),
    ("Holds an active security clearance.", False),
    ("Developed web applications in Django.", False),
    ("Negotiated contracts with software vendors.", False),
]


def same(a: str, b: str) -> bool:
    x, y = set(tokens(a)), set(tokens(b))
    return bool(x and y) and (x <= y or y <= x)


def match_counts(predicted: list[str], gold: list[str]) -> tuple[int, int, int, int]:
    """(predictions that match a label, predictions, labels found, labels); containment of words counts as a match."""
    return (
        sum(any(same(p, g) for g in gold) for p in predicted),
        len(predicted),
        sum(any(same(g, p) for p in predicted) for g in gold),
        len(gold),
    )


def prf(counts: list[tuple[int, int, int, int]]) -> dict:
    right, predicted, found, wanted = (sum(column) for column in zip(*counts, strict=True))
    precision, recall = right / predicted if predicted else 0.0, found / wanted if wanted else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(2 * precision * recall / (precision + recall or 1), 3),
    }


class Model:
    def __init__(self, name: str):
        self.name, self.provider = name, PROVIDERS["ollama"]
        self.calls = self.failures = self.output_tokens = 0
        self.seconds = 0.0

    def ask(self, system: str, payload: dict, schema: type[BaseModel]):
        started = time.perf_counter()
        self.calls += 1
        try:
            reply = self.provider.complete("benchmark", system, payload, schema, self.name)
            self.output_tokens += reply.output_tokens
            return schema.model_validate_json(reply.text)
        except (ProviderError, ValidationError):
            self.failures += 1
            return None
        finally:
            self.seconds += time.perf_counter() - started


def vacancy_cases() -> list[tuple[str, str, list[str]]]:
    vacancies = load("dev")[1][::6][:15]
    return [(v.title, v.text, sorted({v.text[a:b] for a, b, *_ in v.spans})) for v in vacancies]


def run_model(model: Model, evidence) -> dict:
    out: dict = {}
    accepted = 0
    for start in range(0, len(BULLETS), 4):
        batch = BULLETS[start : start + 4]
        reply = model.ask(
            "Rewrite each resume bullet to start with a past-tense action verb. Keep every fact exactly; add nothing. Same number and order.",
            {"bullets": batch},
            Bullets,
        )
        if reply and len(reply.bullets) == len(batch):
            accepted += sum(not integrity.rewrite_problems(a, b) for a, b in zip(batch, reply.bullets, strict=True))
    out["bullets_accepted_by_fact_check"] = f"{accepted}/{len(BULLETS)}"

    counts = []
    for title, text, gold in vacancy_cases():
        reply = model.ask(
            "List the skills, tools and qualifications this job advertisement asks for, copied word for word from the text.",
            {"title": title, "advertisement": text},
            Skills,
        )
        # Only phrases that really occur in the advertisement are kept, as the application would require.
        found = sorted({s.strip() for s in reply.skills if s.strip().lower() in text.lower() and s.strip()}) if reply else []
        counts.append(match_counts(found, gold))
    out["job_requirements"] = prf(counts)

    kept = total = 0
    draft = ["I am applying for the IT Support role.", *PROFILE[1:4]]
    for job in ("IT Support Specialist", "Systems Administrator", "Help Desk Lead", "Linux Technician", "Service Desk Analyst"):
        reply = model.ask(
            "Write a short cover letter for the job using only the facts given. Add no skill, number or achievement that is not listed.",
            {"job": job, "facts": draft},
            Letter,
        )
        total += 1
        source = " ".join([*draft, job])
        kept += bool(reply) and not [p for p in integrity.statement_problems(reply.letter, evidence, source) if "Unsupported claim" in p]
    out["cover_letters_without_unsupported_claims"] = f"{kept}/{total}"

    right = 0
    for question, expected in QUESTIONS:
        reply = model.ask(f"Classify this job application question as one of: {', '.join(CATEGORIES)}.", {"question": question}, Category)
        right += bool(reply) and reply.category.strip().lower() == expected
    out["screening_questions_classified"] = f"{right}/{len(QUESTIONS)}"

    caught = passed = 0
    for claim, supported in CLAIMS:
        reply = model.ask(
            "Is the claim fully supported by the profile lines? Answer supported=false if any part is not stated there.",
            {"profile": PROFILE, "claim": claim},
            Verdict,
        )
        if reply is not None:
            caught += not supported and not reply.supported
            passed += supported and reply.supported
    out["unsupported_claims_caught"] = f"{caught}/10"
    out["supported_claims_accepted"] = f"{passed}/10"
    out |= {
        "seconds_per_call": round(model.seconds / model.calls, 1),
        "output_tokens_per_second": round(model.output_tokens / model.seconds, 1),
        "failed_calls": f"{model.failures}/{model.calls}",
    }
    return out


def deterministic(candidate, evidence) -> dict:
    counts = []
    for title, text, gold in vacancy_cases():
        analysis = analyze_job(title, text)
        found = sorted({item["text"] for item in analysis.get("skills", []) if item["level"] != "negated"})
        counts.append(match_counts(found, gold))
    caught = sum(bool(integrity.statement_problems(c, evidence)) for c, supported in CLAIMS if not supported)
    passed = sum(not integrity.statement_problems(c, evidence) for c, supported in CLAIMS if supported)
    return {"job_requirements": prf(counts), "unsupported_claims_caught": f"{caught}/10", "supported_claims_accepted": f"{passed}/10"}


def profile_of(candidate) -> None:
    """Replace a demo candidate's record with the profile the claims are judged against."""
    from apps.candidates.models import Certification, Education, Employment, Skill

    for manager in (candidate.employment, candidate.education, candidate.certifications, candidate.skills, candidate.projects):
        manager.all().delete()
    candidate.summary = candidate.headline = ""
    candidate.save()
    Employment.objects.create(
        candidate=candidate,
        title="IT Support Officer",
        employer="Blue Mountain Logistics",
        start_date="2021-01-01",
        is_current=True,
        bullets=[PROFILE[1], PROFILE[2]],
    )
    Education.objects.create(
        candidate=candidate, degree="Diploma in Computer Studies", institution="HEART Institute", end_date="2019-06-01"
    )
    Certification.objects.create(candidate=candidate, name="CompTIA A+")
    for name in ("Windows", "Linux", "Bash", "Active Directory", "customer service"):
        Skill.objects.create(candidate=candidate, name=name)


class Rollback(Exception):
    pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=["qwen2.5:1.5b"])
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    results: dict = {}
    try:
        with transaction.atomic():
            candidate = seed(current_organization(register_user("model-eval@example.invalid", "not-a-real-password-1234")))[0]
            profile_of(candidate)
            evidence = integrity.Evidence(candidate)
            results["rules (what the application uses)"] = deterministic(candidate, evidence)
            for name in args.models:
                results[name] = run_model(Model(name), evidence)
                print(name, json.dumps(results[name]), flush=True)
            raise Rollback
    except Rollback:
        pass
    print(json.dumps(results, indent=1))
    if args.write:
        RESULTS.write_text(json.dumps({"cores": os.cpu_count(), "results": results}, indent=1) + "\n")


if __name__ == "__main__":
    main()
