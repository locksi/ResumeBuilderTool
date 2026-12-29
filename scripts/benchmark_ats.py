"""Measure the deterministic ATS engine against the synthetic corpus.

Usage: python scripts/benchmark_ats.py [--write]
"""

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

from apps.ats_engine.document_checks import check_pdf  # noqa: E402
from apps.ats_engine.job_analysis import analyze_job  # noqa: E402
from apps.ats_engine.scoring import score  # noqa: E402
from apps.documents.files import extract_text  # noqa: E402
from apps.documents.parsing import parse_resume  # noqa: E402
from apps.resumes.render import html_to_pdf, render  # noqa: E402
from apps.resumes.schema import Header, Item, ResumeContent, Section  # noqa: E402
from apps.resumes.templates_catalog import TEMPLATES, default_settings  # noqa: E402

CORPUS = ROOT / "fixtures" / "ats_corpus"


def load(name):
    return json.loads((CORPUS / f"{name}.json").read_text())


def content_for(row) -> ResumeContent:
    items = [
        Item(
            title=j["title"],
            subtitle=j["employer"],
            start=_month(j["start_date"]),
            end="Present" if j["is_current"] else _month(j["end_date"]),
            bullets=j["bullets"],
        )
        for j in row["employment"]
    ]
    return ResumeContent(
        header=Header(name=row["name"], email=row["email"], phone="+1 876 555 0100"),
        sections=[
            Section(type="skills", title="Skills", keywords=row["written_skills"]),
            Section(type="experience", title="Experience", items=items),
        ],
    )


def _month(value):
    import datetime as dt

    return dt.date.fromisoformat(value).strftime("%b %Y")


def ratio(hit, total):
    return round(hit / total, 3) if total else None


def prf(tp, fp, fn):
    precision, recall = ratio(tp, tp + fp), ratio(tp, tp + fn)
    return {"precision": precision, "recall": recall, "true_positive": tp, "false_positive": fp, "false_negative": fn}


def extraction_metrics(jobs):
    tp = fp = fn = level_ok = 0
    for job in jobs:
        found = {r["term"]: r["level"] for r in analyze_job(job["title"], job["description"])["requirements"]}
        truth = {**dict.fromkeys(job["required"], "mandatory"), **dict.fromkeys(job["preferred"], "preferred")}
        tp += len(found.keys() & truth.keys())
        fp += len(found.keys() - truth.keys())
        fn += len(truth.keys() - found.keys())
        level_ok += sum(found[t] == truth[t] for t in found.keys() & truth.keys())
    return {**prf(tp, fp, fn), "level_accuracy": ratio(level_ok, tp)}


def matching_metrics(resumes, jobs):
    """For every resume/job pair, is each required or preferred skill correctly reported as present?"""
    tp = fp = fn = 0
    for job in jobs:
        analysis = analyze_job(job["title"], job["description"])
        wanted = set(job["required"] + job["preferred"])
        for row in resumes:
            result = score(content_for(row), analysis, [], 0, None)
            reported = set(result["matched_required"] + result["matched_preferred"])
            truth = wanted & set(row["skills"])
            tp += len(reported & truth)
            fp += len(reported - truth)
            fn += len(truth - reported)
    return {**prf(tp, fp, fn), "pairs": len(resumes) * len(jobs)}


def parsing_metrics(resumes):
    totals = dict.fromkeys(["name", "email", "employers", "titles", "start_dates", "skills"], 0)
    hits = dict.fromkeys(totals, 0)
    templates = list(TEMPLATES)
    for index, row in enumerate(resumes):
        fmt, template = ("pdf", "docx")[index % 2], templates[index % len(templates)]
        text, _ = extract_text(fmt, render(content_for(row), fmt, template, default_settings()))
        parsed = parse_resume(text)
        hits["name"] += parsed["contact"]["full_name"].lower() == row["name"].lower()
        hits["email"] += parsed["contact"]["email"] == row["email"]
        totals["name"] += 1
        totals["email"] += 1
        for job in row["employment"]:
            match = next((p for p in parsed["employment"] if p["start_date"] == job["start_date"]), None)
            totals["employers"] += 1
            totals["titles"] += 1
            totals["start_dates"] += 1
            hits["start_dates"] += bool(match)
            hits["employers"] += bool(match and match["employer"] == job["employer"])
            hits["titles"] += bool(match and match["title"] == job["title"])
        found = {s["name"] for s in parsed["skills"]}
        totals["skills"] += len(row["written_skills"])
        hits["skills"] += len(found & set(row["written_skills"]))
    return {key: ratio(hits[key], totals[key]) for key in totals}


def defect_metrics(resumes):
    """Documents with a known layout defect, and clean documents that must not be flagged."""
    words = "".join(f"<p>Administered production systems, task {i}.</p>" for i in range(18))
    cases = {
        "columns": f"<div style='display:flex;gap:60px'><div style='width:45%'>{words}</div><div style='width:45%'>{words}</div></div>",
        "hidden_text": f"{words}<p style='color:white'>Kubernetes Terraform Ansible Linux Docker</p>",
        "tiny_text": f"{words}<p style='font-size:1pt'>Kubernetes Terraform Ansible Linux Docker Python Java</p>",
        "image_only": "<div style='width:300px;height:400px;background:#ccc'></div>",
    }
    detected = {}
    for name, html in cases.items():
        codes = {i["code"] for i in check_pdf(html_to_pdf(f"<html><body>{html}</body></html>"))[0]}
        detected[name] = sorted(codes)
    false_alarms = 0
    clean = resumes[:8]
    for index, row in enumerate(clean):
        issues, _ = check_pdf(render(content_for(row), "pdf", list(TEMPLATES)[index], default_settings()))
        false_alarms += any(i["severity"] != "minor" for i in issues)
    return {"codes_reported": detected, "clean_documents": len(clean), "clean_documents_flagged": false_alarms}


def run() -> dict:
    resumes, jobs = load("resumes"), load("jobs")
    started = time.perf_counter()
    result = {
        "corpus": {"resumes": len(resumes), "jobs": len(jobs), "labels": "generator-derived, not independently annotated"},
        "requirement_extraction": extraction_metrics(jobs),
        "skill_matching": matching_metrics(resumes, jobs),
        "resume_parsing": parsing_metrics(resumes),
        "layout_defects": defect_metrics(resumes),
    }
    result["seconds"] = round(time.perf_counter() - started, 1)
    return result


if __name__ == "__main__":
    results = run()
    print(json.dumps(results, indent=2))
    if "--write" in sys.argv:
        (CORPUS / "results.json").write_text(json.dumps(results, indent=2) + "\n")
