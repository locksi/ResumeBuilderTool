#!/usr/bin/env python
"""Evaluate the ATS engine against material its authors' generator did not label.

    uv run python scripts/evaluate_ats.py [--label NAME] [--public DIR] [--embeddings MODEL] [--write]

Two sources:
  * fixtures/ats_eval: 110 resumes and 110 vacancies written by hand (dev and test splits);
  * SkillSpan and GREEN, human-annotated vacancy sentences (CC BY 4.0), fetched by scripts/fetch_eval_data.py.
Nothing is stored: database work runs in a transaction that is rolled back.
"""

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_DEBUG", "1")

import django  # noqa: E402

django.setup()

from django.db import transaction  # noqa: E402

from apps.accounts.services import current_organization, register_user  # noqa: E402
from apps.ats_engine import integrity, optimizer  # noqa: E402
from apps.ats_engine.job_analysis import analyze_job  # noqa: E402
from apps.ats_engine.scoring import score, semantic_score  # noqa: E402
from apps.ats_engine.taxonomy import find_terms  # noqa: E402
from apps.candidates.models import Candidate, Certification, Education, Employment, Skill  # noqa: E402
from apps.documents.files import extract_text  # noqa: E402
from apps.documents.parsing import find_conflicts, parse_resume  # noqa: E402
from apps.resumes.builder import from_profile  # noqa: E402
from apps.resumes.schema import Header, Item, ResumeContent, Section  # noqa: E402
from apps.resumes.templates_catalog import default_settings  # noqa: E402
from scripts.ats_eval_data import date_style, load, render  # noqa: E402

RESULTS = ROOT / "fixtures" / "ats_eval" / "results.json"


def prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3), "tp": tp, "fp": fp, "fn": fn}


def share(hit: int, total: int) -> float | None:
    return round(hit / total, 3) if total else None


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


# ---- parsing ----
def expected_date(value: str, style: str, end: bool) -> str | None:
    if not value:
        return None
    year, month = value.split("-")
    if style == "year":
        month = "12" if end else "01"
    return f"{year}-{month}-01"


def parsing(resumes, parsed) -> dict:
    fields = ["name", "email", "phone", "title", "employer", "start_date", "end_date", "education", "credentials"]
    hits, totals = defaultdict(int), defaultdict(int)
    by_layout: dict = defaultdict(lambda: [0, 0])
    skills = [0, 0, 0]

    def mark(resume, name, ok):
        totals[name] += 1
        hits[name] += bool(ok)
        by_layout[resume.layout][0] += bool(ok)
        by_layout[resume.layout][1] += 1

    for r in resumes:
        p = parsed[r.index]
        mark(r, "name", norm(p["contact"]["full_name"]) == norm(r.name))
        mark(r, "email", p["contact"]["email"] == r.email)
        mark(r, "phone", re.sub(r"\D", "", p["contact"]["phone"]) == re.sub(r"\D", "", r.phone))
        style = date_style(r.layout)
        unused = list(p["employment"])
        for job in r.jobs:
            start = expected_date(job["start"], style, False)
            match = next((e for e in unused if e["start_date"] == start and norm(e["title"]) == norm(job["title"])), None) or next(
                (e for e in unused if e["start_date"] == start), None
            )
            if match:
                unused.remove(match)
            mark(r, "title", match and norm(match["title"]) == norm(job["title"]))
            mark(r, "employer", match and norm(match["employer"]) == norm(job["employer"]))
            mark(r, "start_date", match)
            mark(r, "end_date", match and match["end_date"] == expected_date(job["end"], style, True))
        for edu in r.education:
            mark(r, "education", any(norm(edu["degree"]) in norm(f"{e['degree']} {e['institution']}") for e in p["education"]))
        for cred in r.credentials:
            mark(r, "credentials", any(norm(cred["name"]) in norm(f"{c['name']} {c['issuer']}") for c in p["certifications"]))
        found, truth = {norm(s["name"]) for s in p["skills"]}, {norm(s) for s in r.skills}
        skills[0] += len(found & truth)
        skills[1] += len(found - truth)
        skills[2] += len(truth - found)
    return {
        "field_accuracy": {f: share(hits[f], totals[f]) for f in fields},
        "overall_field_accuracy": share(sum(hits.values()), sum(totals.values())),
        "skills_list": prf(*skills),
        "accuracy_by_layout": {k: share(*v) for k, v in sorted(by_layout.items())},
    }


def conflicts(resumes, parsed) -> dict:
    """Does the import flag the documents whose dates overlap or run backwards, and only those?"""
    tp = fp = fn = 0
    nobody = SimpleNamespace(full_name="", email="", phone="", employment=SimpleNamespace(all=lambda: []))
    for r in resumes:
        flagged = any(c["type"] in ("invalid_dates", "overlapping_dates") for c in find_conflicts(parsed[r.index], nobody))
        truth = bool(r.problem)
        tp += flagged and truth
        fp += flagged and not truth
        fn += truth and not flagged
    return prf(tp, fp, fn)


# ---- vacancy requirements ----
def located(vacancy) -> list[dict]:
    """Each extracted requirement with the character spans where its wording occurs."""
    out = []
    for req in analyze_job(vacancy.title, vacancy.text)["requirements"]:
        surface = find_terms(req["evidence"]).get(req["term"], req["term"])
        spans = [m.span() for m in re.finditer(re.escape(surface), vacancy.text, re.I)]
        out.append({**req, "spans": spans})
    return out


def overlaps(a, b) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def requirements(vacancies) -> dict:
    tp = fp = 0
    covered = total = level_ok = level_total = 0
    for v in vacancies:
        found = located(v)
        for req in found:
            if any(overlaps(s, gold[:2]) for s in req["spans"] for gold in v.spans):
                tp += 1
            else:
                fp += 1
        for gold in v.spans:
            total += 1
            hit = [r for r in found if any(overlaps(s, gold[:2]) for s in r["spans"])]
            if hit:
                covered += 1
                level_total += 1
                level_ok += any((r["level"] == "mandatory") == gold[2] for r in hit)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = covered / total if total else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(2 * precision * recall / (precision + recall), 3) if precision + recall else 0.0,
        "required_vs_preferred_accuracy": share(level_ok, level_total),
        "gold_requirements": total,
        "extracted": tp + fp,
    }


# ---- matching ----
def content_of(r) -> ResumeContent:
    def month(value):
        return dt.date.fromisoformat(value + "-01").strftime("%b %Y") if value else "Present"

    return ResumeContent(
        header=Header(name=r.name, email=r.email, phone=r.phone),
        sections=[
            Section(type="summary", title="Summary", text=r.summary),
            Section(
                type="experience",
                title="Experience",
                items=[
                    Item(title=j["title"], subtitle=j["employer"], start=month(j["start"]), end=month(j["end"]), bullets=j["bullets"])
                    for j in r.jobs
                ],
            ),
            Section(type="education", title="Education", items=[Item(title=e["degree"], subtitle=e["institution"]) for e in r.education]),
            Section(type="certifications", title="Certifications", items=[Item(title=c["name"]) for c in r.credentials]),
            Section(type="skills", title="Skills", keywords=r.skills),
        ],
    )


def missing_credentials(resumes, vacancies) -> dict:
    """Same-occupation pairs: is a required credential the person lacks reported as missing, and only then?"""
    tp = fp = fn = tn = 0
    for v in vacancies:
        needed = [g for g in v.spans if g[3] and g[2]]
        if not needed:
            continue
        found = located(v)
        analysis = analyze_job(v.title, v.text)
        for r in (r for r in resumes if r.family == v.family):
            missing = set(score(content_of(r), analysis, [], 0, None)["missing_required"])
            for gold in needed:
                lacks = gold[3] not in {c["key"] for c in r.credentials}
                flagged = any(q["term"] in missing and any(overlaps(s, gold[:2]) for s in q["spans"]) for q in found)
                tp += lacks and flagged
                fp += flagged and not lacks
                fn += lacks and not flagged
                tn += not lacks and not flagged
    return {**prf(tp, fp, fn), "true_negative": tn}


def ranking(resumes, vacancies, scorer) -> dict:
    """Rank every resume for each vacancy; the five written for the same occupation are the relevant ones."""
    precision = ndcg = reciprocal = 0.0
    ideal = sum(1 / math.log2(i + 2) for i in range(5))
    for v in vacancies:
        ordered = sorted(resumes, key=lambda r: (-scorer(r, v), hash_of(r.name)))
        relevant = [r.family == v.family for r in ordered]
        precision += sum(relevant[:5]) / 5
        ndcg += sum(1 / math.log2(i + 2) for i, ok in enumerate(relevant[:5]) if ok) / ideal
        reciprocal += 1 / (relevant.index(True) + 1)
    n = len(vacancies)
    return {"precision_at_5": round(precision / n, 3), "ndcg_at_5": round(ndcg / n, 3), "mrr": round(reciprocal / n, 3)}


def hash_of(text: str) -> int:
    """Stable, meaningless tie-break so equal scores are not ordered by family."""
    return int.from_bytes(__import__("hashlib").sha256(text.encode()).digest()[:4], "big")


def relevance(resumes, vacancies, embed_model: str) -> dict:
    analyses = {id(v): analyze_job(v.title, v.text) for v in vacancies}
    contents = {r.index: content_of(r) for r in resumes}
    out = {
        "random_baseline_precision_at_5": round(5 / len(resumes), 3),
        "ats_overall_score": ranking(resumes, vacancies, lambda r, v: score(contents[r.index], analyses[id(v)], [], 0, None)["overall"]),
        "lexical_semantic": ranking(resumes, vacancies, lambda r, v: semantic_score(analyses[id(v)], contents[r.index]) or 0),
    }
    if embed_model:
        from apps.ai_engine.providers import PROVIDERS

        ollama = PROVIDERS["ollama"]

        def vectors(texts):
            got, _ = ollama.embed(texts, embed_model, ollama.env_config())
            return [[x / (sum(y * y for y in vec) ** 0.5) for x in vec] for vec in got]

        people = dict(zip([r.index for r in resumes], vectors([contents[r.index].plain_text()[:2000] for r in resumes]), strict=True))
        jobs = dict(zip([id(v) for v in vacancies], vectors([f"{v.title}\n{v.text}"[:2000] for v in vacancies]), strict=True))
        out[f"embeddings_{embed_model}"] = ranking(
            resumes, vacancies, lambda r, v: sum(a * b for a, b in zip(people[r.index], jobs[id(v)], strict=True))
        )
    return out


# ---- integrity and optimisation (need profile rows) ----
def profile(org, r) -> Candidate:
    candidate = Candidate.objects.create(organization=org, full_name=r.name, email=r.email, phone=r.phone, summary=r.summary)
    for j in r.jobs:
        Employment.objects.create(
            candidate=candidate,
            title=j["title"],
            employer=j["employer"],
            start_date=dt.date.fromisoformat(j["start"] + "-01"),
            end_date=dt.date.fromisoformat(j["end"] + "-01") if j["end"] else None,
            is_current=not j["end"],
            bullets=j["bullets"],
        )
    for e in r.education:
        Education.objects.create(candidate=candidate, degree=e["degree"], institution=e["institution"])
    for c in r.credentials:
        Certification.objects.create(candidate=candidate, name=c["name"], issuer=c["issuer"])
    for s in r.skills:
        Skill.objects.create(candidate=candidate, name=s)
    return candidate


def words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}|\d+", text.lower()))


def integrity_and_optimisation(resumes, vacancies) -> tuple[dict, dict]:
    strict, loose = [0, 0, 0], [0, 0, 0]
    runs = improved = violations = invented = 0
    gain = 0.0
    examples = []

    class Rollback(Exception):
        pass

    try:
        with transaction.atomic():
            org = current_organization(register_user("ats-eval@example.invalid", "not-a-real-password-1234"))
            for r in resumes:
                candidate = profile(org, r)
                evidence = integrity.Evidence(candidate)
                for claim, bad in [(c, False) for c in r.supported] + [(c, True) for c in r.unsupported]:
                    for counts, flagged in (
                        (strict, bool(integrity.rewrite_problems(evidence.text, claim))),
                        (loose, bool(integrity.statement_problems(claim, evidence))),
                    ):
                        counts[0] += bad and flagged
                        counts[1] += flagged and not bad
                        counts[2] += bad and not flagged
                content = from_profile(candidate)
                source = words(content.plain_text() + " " + evidence.text)
                for v in [v for v in vacancies if v.family == r.family][:1]:
                    best, report = optimizer.optimise(
                        content, analyze_job(v.title, v.text), candidate, "ats_standard", default_settings(), use_ai=False
                    )
                    runs += 1
                    delta = report["optimised_score"] - report["original_score"]
                    gain += delta
                    improved += delta > 0
                    violations += bool(set(integrity.check(best, candidate, evidence)) - set(report["baseline"]["integrity_problems"]))
                    # The headline is an explicitly labelled "Target role", not a claim.
                    body = best.model_copy(deep=True)
                    body.header.headline = ""
                    new = words(body.plain_text()) - source - words(content.plain_text())
                    invented += bool(new - HEADING_WORDS)
                    if new - HEADING_WORDS and len(examples) < 5:
                        examples.append(sorted(new - HEADING_WORDS)[:8])
            raise Rollback
    except Rollback:
        pass
    return (
        {"claims": 2 * len(resumes), "text_claim_check": prf(*loose), "rewrite_check": prf(*strict)},
        {
            "reports": runs,
            "improved": improved,
            "mean_score_change": round(gain / runs, 2),
            "integrity_violations": violations,
            "documents_with_words_not_in_profile": invented,
            "examples": examples,
        },
    )


HEADING_WORDS = words(
    "professional summary experience employment history education certifications skills technical core competencies key projects "
    "awards honors volunteer military service languages present january february march april june july august september october november "
    "december jan feb mar apr may jun jul aug sep oct nov dec in progress includes with years"
)


# ---- public human-annotated vacancy sentences ----
def public(directory: Path) -> dict:
    out = {}
    for name, keys in (("skillspan", ("tags_skill", "tags_knowledge")), ("green", ("tags_skill",))):
        path = directory / name / "test.json"
        if not path.exists():
            continue
        tp = fp = covered = total = 0
        for line in path.read_text().splitlines():
            row = json.loads(line)
            offsets, text = [], ""
            for token in row["tokens"]:
                offsets.append((len(text), len(text) + len(token)))
                text += token + " "
            gold = []
            for key in keys:
                start = None
                for i, tag in enumerate([*row[key], "O"]):
                    kind = tag.partition("-")[2]
                    wanted = tag != "O" and (name == "skillspan" or kind in ("SKILL", "QUALIFICATION"))
                    if start is not None and (not wanted or tag.startswith("B")):
                        gold.append((offsets[start][0], offsets[i - 1][1]))
                        start = None
                    if wanted and start is None:
                        start = i
            predicted = [m.span() for surface in find_terms(text).values() for m in re.finditer(re.escape(surface), text)]
            tp += sum(any(overlaps(p, g) for g in gold) for p in predicted)
            fp += sum(not any(overlaps(p, g) for g in gold) for p in predicted)
            total += len(gold)
            covered += sum(any(overlaps(p, g) for p in predicted) for g in gold)
        precision, recall = tp / (tp + fp) if tp + fp else 0.0, covered / total if total else 0.0
        out[name] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(2 * precision * recall / (precision + recall), 3) if precision + recall else 0.0,
            "gold_spans": total,
            "predicted": tp + fp,
        }
    return out


def evaluate(split: str, embed_model: str) -> dict:
    resumes, vacancies = load(split)
    parsed = {}
    for r in resumes:
        fmt, data = render(r)
        text = data.decode() if fmt == "txt" else extract_text(fmt, data)[0]
        parsed[r.index] = parse_resume(text)
    claims, optimisation = integrity_and_optimisation(resumes, vacancies)
    return {
        "resumes": len(resumes),
        "vacancies": len(vacancies),
        "parsing": parsing(resumes, parsed),
        "date_conflicts": conflicts(resumes, parsed),
        "requirements": requirements(vacancies),
        "missing_credentials": missing_credentials(resumes, vacancies),
        "relevance": relevance(resumes, vacancies, embed_model),
        "factual_integrity": claims,
        "optimisation": optimisation,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="current")
    parser.add_argument("--public", type=Path, default=ROOT / "eval_data")
    parser.add_argument("--embeddings", default="")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    run = {split: evaluate(split, args.embeddings) for split in ("dev", "test")}
    run["public"] = public(args.public)
    print(json.dumps(run, indent=1))
    if args.write:
        saved = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
        saved[args.label] = run
        RESULTS.write_text(json.dumps(saved, indent=1) + "\n")


if __name__ == "__main__":
    main()
