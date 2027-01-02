"""Reading the annotated datasets and scoring spans. Used by training and the external benchmark."""

import json
from pathlib import Path

GREEN = ["SKILL", "QUALIFICATION", "EXPERIENCE", "OCCUPATION", "DOMAIN"]


def rows(data: Path, name: str, split: str) -> list[dict]:
    out = []
    for line in (Path(data) / f"{name}-{split}.json").read_text().splitlines():
        row = json.loads(line)
        row["set"] = name
        out.append(row)
    return out


def spans(tags: list[str]) -> list[tuple[int, int, str]]:
    """BIO tags to (first token, one past last token, kind)."""
    found, start, kind = [], None, ""
    for index, tag in enumerate([*tags, "O"]):
        this = tag.partition("-")[2] or "X"
        if start is not None and (tag == "O" or tag[0] == "B" or this != kind):
            found.append((start, index, kind))
            start = None
        if tag != "O" and start is None:
            start, kind = index, this
    return found


def gold_spans(row: dict) -> list[tuple[int, int]]:
    """The spans a system is asked to find: SkillSpan skills and knowledge; GREEN skills and qualifications."""
    if row["set"] == "skillspan":
        return sorted({s[:2] for name in ("tags_skill", "tags_knowledge") for s in spans(row[name])})
    return [s[:2] for s in spans(row["tags_skill"]) if s[2] in ("SKILL", "QUALIFICATION")]


def _prf(true: int, false: int, missed: int) -> tuple[float, float, float]:
    precision = true / (true + false) if true + false else 0.0
    recall = true / (true + missed) if true + missed else 0.0
    return precision, recall, 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def score(gold: list[list[tuple[int, int]]], predicted: list[list[tuple[int, int]]]) -> dict:
    """Exact, partial (any overlap) and token precision/recall/F1 over sentences, with error counts."""
    exact, tokens = [0, 0, 0], [0, 0, 0]
    right_predictions = predictions = found_gold = golds = 0
    for truth, guess in zip(gold, predicted, strict=True):
        a, b = set(truth), set(guess)
        exact = [exact[0] + len(a & b), exact[1] + len(b - a), exact[2] + len(a - b)]
        predictions += len(b)
        golds += len(a)
        right_predictions += sum(any(s < d and c < e for c, d in a) for s, e in b)
        found_gold += sum(any(s < d and c < e for c, d in b) for s, e in a)
        in_truth = {i for s, e in a for i in range(s, e)}
        in_guess = {i for s, e in b for i in range(s, e)}
        tokens = [tokens[0] + len(in_truth & in_guess), tokens[1] + len(in_guess - in_truth), tokens[2] + len(in_truth - in_guess)]
    precision = right_predictions / predictions if predictions else 0.0
    recall = found_gold / golds if golds else 0.0
    partial = (precision, recall, 2 * precision * recall / (precision + recall) if precision + recall else 0.0)
    return {
        "exact": _prf(*exact),
        "partial": partial,
        "token": _prf(*tokens),
        "gold": golds,
        "predicted": predictions,
        "false_positives": predictions - right_predictions,
        "false_negatives": golds - found_gold,
    }


def prf_report(name: str, result: dict) -> None:
    parts = " | ".join(f"{key} " + "/".join(f"{x:.3f}" for x in result[key]) for key in ("exact", "partial", "token"))
    print(f"{name:32s} {parts} | gold {result['gold']} predicted {result['predicted']}", flush=True)
