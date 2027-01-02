#!/usr/bin/env python
"""Score skill extraction on third-party annotated vacancy sentences, and measure its cost.

    python scripts/benchmark_extraction.py --data eval_data --split dev            # while developing
    python scripts/benchmark_extraction.py --data eval_data --split test --write  # once, for reporting

SkillSpan (skills and knowledge) and GREEN (skills and qualifications), both CC BY 4.0. Systems compared:
the earlier curated list, the O*NET/ESCO vocabulary, the trained tagger, and the combination the application runs.
"""

import argparse
import json
import os
import resource
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_DEBUG", "1")

import django  # noqa: E402

django.setup()

from apps.ats_engine.nlp import lexicon, tagger  # noqa: E402
from apps.ats_engine.nlp.extract import extract  # noqa: E402
from apps.ats_engine.taxonomy import find_spans  # noqa: E402
from scripts.spans import gold_spans, prf_report, rows, score  # noqa: E402

RESULTS = ROOT / "fixtures" / "ats_eval" / "extraction.json"
NOT_SKILLS = {"occupation", "domain", "experience"}


def sentence_of(row: dict) -> tuple[str, list[tuple[int, int]]]:
    offsets, text = [], ""
    for token in row["tokens"]:
        offsets.append((len(text), len(text) + len(token)))
        text += token + " "
    return text, offsets


def to_tokens(offsets, found: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out = set()
    for start, end in found:
        inside = [i for i, (a, b) in enumerate(offsets) if a < end and start < b]
        if inside:
            out.add((inside[0], inside[-1] + 1))
    return sorted(out)


def systems(texts: list[str]) -> dict:
    model = tagger.get()
    tagged = model.tag(texts) if model else [[] for _ in texts]
    return {
        "curated list (before Phase 3)": [[(s, e) for s, e, _ in find_spans(t)] for t in texts],
        "O*NET and ESCO vocabulary": [[(h.start, h.end) for h in lexicon.find(t)] for t in texts],
        "trained tagger": [[(e.start, e.end) for e in es if e.label.lower() not in NOT_SKILLS] for es in tagged],
        "application (combined)": [[(m.start, m.end) for m in ms if m.kind not in NOT_SKILLS] for ms in extract(texts)],
    }


def rounded(result: dict) -> dict:
    return {k: [round(x, 3) for x in v] if isinstance(v, tuple) else v for k, v in result.items()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=ROOT / "eval_data")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report: dict = {"split": args.split}
    for name in ("skillspan", "green"):
        examples = rows(args.data, name, args.split)
        prepared = [sentence_of(r) for r in examples]
        gold = [gold_spans(r) for r in examples]
        found = systems([text for text, _ in prepared])
        entry: dict = {"sentences": len(examples)}
        for system, predictions in found.items():
            guessed = [to_tokens(offsets, p) for (_, offsets), p in zip(prepared, predictions, strict=True)]
            entry[system] = rounded(score(gold, guessed))
            prf_report(f"{name} {system}"[:60], score(gold, guessed))
            if system == "application (combined)":
                for source in sorted({r.get("source") for r in examples if r.get("source")}):
                    keep = [i for i, r in enumerate(examples) if r.get("source") == source]
                    entry[f"combined, source={source}"] = rounded(score([gold[i] for i in keep], [guessed[i] for i in keep]))
        report[name] = entry

    sample = [sentence_of(r)[0] for r in rows(args.data, "skillspan", args.split)[:400]]
    extract(sample[:8])  # load models before timing
    started = time.perf_counter()
    for text in sample[:100]:
        extract([text])
    single = (time.perf_counter() - started) / 100
    started = time.perf_counter()
    extract(sample)
    report["cost"] = {
        "ms_per_sentence_one_at_a_time": round(1000 * single, 1),
        "ms_per_sentence_batched": round(1000 * (time.perf_counter() - started) / len(sample), 1),
        "peak_memory_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
        "tagger_file_mb": round((tagger.DIRECTORY / "model.onnx").stat().st_size / 1e6, 1) if tagger.get() else None,
        "vocabulary_file_mb": round(lexicon.DATA.stat().st_size / 1e6, 2),
        "cpu_threads": int(os.environ.get("NLP_THREADS", "2")),
    }
    print(json.dumps(report["cost"]))
    if args.write:
        saved = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
        saved[args.split] = report
        RESULTS.write_text(json.dumps(saved, indent=1) + "\n")


if __name__ == "__main__":
    main()
