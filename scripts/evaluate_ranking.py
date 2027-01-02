#!/usr/bin/env python
"""Rank vacancies for each resume of the hand-written evaluation set and measure how many relevant ones come first.

    python scripts/evaluate_ranking.py --split dev            # choose methods here
    python scripts/evaluate_ranking.py --split test --write   # once, for reporting

A vacancy is relevant to a resume when both were written for the same occupation (22 occupations, five each). Nothing
is stored: the profile rows live in a transaction that is rolled back.
"""

import argparse
import hashlib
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

from apps.accounts.services import current_organization, register_user  # noqa: E402
from apps.ats_engine import integrity  # noqa: E402
from apps.ats_engine.job_analysis import analyze_job  # noqa: E402
from apps.ats_engine.scoring import semantic_score  # noqa: E402
from apps.jobs import matching, ranking  # noqa: E402
from apps.jobs.models import Job  # noqa: E402
from scripts.ats_eval_data import load  # noqa: E402
from scripts.evaluate_ats import content_of, profile  # noqa: E402

RESULTS = ROOT / "fixtures" / "ats_eval" / "ranking.json"


def tie(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:4], "big")


def evaluate(split: str) -> dict:
    resumes, vacancies = load(split)
    # A fixed but meaningless order, so ties never follow the occupation.
    vacancies = sorted(vacancies, key=lambda v: tie(v.text))
    documents = [f"{v.title}\n{v.text}" for v in vacancies]
    analyses = [analyze_job(v.title, v.text) for v in vacancies]
    totals: dict[str, dict] = {}
    seconds: dict[str, float] = {}

    def record(name, scores, relevant, started):
        seconds[name] = seconds.get(name, 0) + time.perf_counter() - started
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        for key, value in ranking.metrics([relevant[i] for i in order], sum(relevant)).items():
            totals.setdefault(name, {}).setdefault(key, 0.0)
            totals[name][key] += value

    class Rollback(Exception):
        pass

    try:
        with transaction.atomic():
            org = current_organization(register_user("rank-eval@example.invalid", "not-a-real-password-1234"))
            for r in resumes:
                candidate = profile(org, r)
                evidence = integrity.Evidence(candidate)
                content = content_of(r)
                query = content.plain_text()
                relevant = [v.family == r.family for v in vacancies]

                started = time.perf_counter()
                lexical = [semantic_score(a, content) or 0 for a in analyses]
                record("lexical_similarity (earlier baseline)", lexical, relevant, started)

                started = time.perf_counter()
                evidenced = [
                    matching.compute(
                        candidate, Job(title=v.title, description=v.text, analysis=a, location="Remote", is_remote=True), evidence
                    )["score"]
                    for v, a in zip(vacancies, analyses, strict=True)
                ]
                record("evidence_match", evidenced, relevant, started)

                started = time.perf_counter()
                words = ranking.bm25(query, documents)
                record("bm25", words, relevant, started)

                started = time.perf_counter()
                meaning = ranking.dense(query, documents)
                if meaning is None:
                    raise SystemExit("Run scripts/fetch_models.py first")
                record("dense_embeddings", meaning, relevant, started)

                started = time.perf_counter()
                both = ranking.fuse(words, meaning)
                record("rrf(bm25, dense)", both, relevant, started)

                started = time.perf_counter()
                three = ranking.fuse(words, meaning, evidenced)
                record("rrf(bm25, dense, evidence)", three, relevant, started)

                started = time.perf_counter()
                record("cross_encoder_rerank(rrf)", ranking.rerank(query, documents, both), relevant, started)
            raise Rollback
    except Rollback:
        pass
    n = len(resumes)
    return {
        "resumes": n,
        "vacancies": len(vacancies),
        "relevant_per_resume": 5,
        "methods": {
            name: {**{k: round(v / n, 3) for k, v in values.items()}, "ms_per_candidate": round(1000 * seconds[name] / n, 1)}
            for name, values in totals.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = evaluate(args.split)
    for name, values in result["methods"].items():
        print(f"{name:40s} " + " ".join(f"{k}={v}" for k, v in values.items()))
    if args.write:
        saved = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
        saved[args.split] = result
        RESULTS.write_text(json.dumps(saved, indent=1) + "\n")


if __name__ == "__main__":
    main()
