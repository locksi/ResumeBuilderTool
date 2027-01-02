#!/usr/bin/env python
"""Build apps/ats_engine/nlp/data/skills.tsv.gz from O*NET and ESCO.

    python scripts/build_skill_lexicon.py --onet DIR --esco esco.json --train skillspan-train.json green-train.json

--onet   unpacked O*NET text database (CC BY 4.0, U.S. Department of Labor)
--esco   JSON written from the ESCO API: {uri: {"label", "alt", "type"}} (European Commission, free reuse with attribution)
--train  annotated *training* sentences. They decide which aliases are ordinary words and drop aliases that are usually
         not skills. Development and test sentences must never be passed here.
"""

import argparse
import collections
import csv
import gzip
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from apps.ats_engine.nlp import lexicon  # noqa: E402

VENDORS = (
    "The MathWorks|Microsoft|Adobe|Oracle|Autodesk|IBM|Google|Amazon|Apache|Atlassian|Intuit|Apple|ESRI|Cisco|VMware|Red Hat|"
    "Citrix|Hewlett Packard|Dassault Systemes|Corel|Symantec|McAfee|NetSuite|Sage|Epic|Trimble|Bentley|Ansys|ANSYS|JetBrains"
).split("|")
ACRONYM = re.compile(r"^(.*\b[a-z].*) ([A-Z][A-Z0-9/+&-]{1,7})$")


def software(row: str) -> tuple[str, list[str]] | None:
    """('Structured query language SQL') -> name and aliases."""
    name = re.sub(r"\s+(software|systems?|programs?|tools?)$", "", row.strip())
    if name != row.strip() and not re.search(r"[A-Z]", name[1:]) and " " in name:
        return None  # "Web browser software": a category, not a product
    aliases = [name]
    if match := ACRONYM.match(name):
        aliases += [match[1], match[2]]
    for vendor in VENDORS:
        if name.startswith(vendor + " ") and len(name) > len(vendor) + 2:
            aliases.append(name[len(vendor) + 1 :])
    return name, aliases


def sentences(path: Path):
    for line in path.read_text().splitlines():
        row = json.loads(line)
        gold = [False] * len(row["tokens"])
        for name in ("tags_skill", "tags_knowledge"):
            for i, tag in enumerate(row.get(name, [])):
                gold[i] |= tag != "O" and tag.partition("-")[2] not in ("OCCUPATION", "DOMAIN")
        text, marks = "", []
        for token, inside in zip(row["tokens"], gold, strict=True):
            marks.append((len(text), len(text) + len(token), inside))
            text += token + " "
        yield text, marks


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--onet", type=Path, required=True)
    parser.add_argument("--esco", type=Path, required=True)
    parser.add_argument("--train", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    if any("train" not in p.name for p in args.train):
        raise SystemExit("--train accepts training splits only")
    rows = [r for p in args.train for r in sentences(p)]
    common = collections.Counter(w for text, _ in rows for w in re.findall(r"\b[a-z]{2,}\b", text))

    entries: dict[str, tuple[str, str, set[str]]] = {}
    seen: dict[str, str] = {}

    def add(name: str, kind: str, source: str, aliases: list[str]) -> None:
        kept = set()
        for alias in aliases:
            phrase = lexicon.key(alias)
            if not 1 <= len(phrase.split()) <= lexicon.MAX_WORDS or len(phrase) < 2 or phrase.isdigit():
                continue
            if phrase.lower() in seen:
                continue
            # A single everyday word, or a very short one, must keep its capitals to count as a product name.
            ordinary = " " not in phrase and (common[phrase.lower()] > 0 or len(phrase) <= 3) and kind == "technology"
            if ordinary and not re.search(r"[A-Z]", phrase):
                continue
            seen[phrase.lower()] = name
            kept.add("=" + phrase if ordinary else phrase)
        if kept:
            kind, source, before = entries.get(name, (kind, source, set()))
            entries[name] = (kind, source, before | kept)

    with (args.onet / "Software Skills.txt").open(encoding="utf-8") as handle:
        counts = collections.Counter(r["Workplace Example"] for r in csv.DictReader(handle, delimiter="\t"))
    for raw, _ in counts.most_common():
        if parsed := software(raw):
            add(parsed[0], "technology", "onet", parsed[1])
    concepts = list(json.loads(args.esco.read_text()).values())
    # Preferred labels first, so that "project management" is not filed under another concept that lists it as an alternative.
    for item in [{**c, "alt": []} for c in concepts] + concepts:
        label = re.sub(r"\s*\((?:computer programming|.*?)\)$", "", item["label"])
        kind = "knowledge" if "knowledge" in item["type"] else "skill"
        aliases = [re.sub(r"\s*\(.*?\)$", "", a) for a in item["alt"]]
        # ESCO files broad single words under narrow concepts ("design" under "think creatively"). Keep one only when
        # it is the concept's own word.
        own = {w[:5].lower() for w in re.findall(r"\w+", label)}
        aliases = [a for a in aliases if " " in lexicon.key(a) or a[:5].lower() in own or re.fullmatch(r"[A-Z0-9][A-Z0-9+/.-]+", a)]
        if re.fullmatch(r"(?:[A-Z][\w.+#-]*)(?: [A-Z][\w.+#-]*)?", label) and "computer programming" in item["label"]:
            kind = "technology"
        add(label, kind, "esco", [label, *aliases] if not item["alt"] else aliases)

    def write() -> None:
        lexicon.DATA.parent.mkdir(exist_ok=True)
        with gzip.GzipFile(lexicon.DATA, "wb", mtime=0) as out:
            for name, (kind, source, aliases) in sorted(entries.items()):
                out.write(("\t".join([name, kind, source, "|".join(sorted(aliases))]) + "\n").encode())
        lexicon._tables.cache_clear()

    write()
    # Drop aliases that the training annotators mostly did not mark as skills.
    good: collections.Counter = collections.Counter()
    bad: collections.Counter = collections.Counter()
    for text, marks in rows:
        for hit in lexicon.find(text):
            inside = any(ok for start, end, ok in marks if start < hit.end and hit.start < end)
            (good if inside else bad)[lexicon.key(text[hit.start : hit.end]).lower()] += 1
    noisy = {alias for alias in bad if bad[alias] >= 2 and good[alias] / (good[alias] + bad[alias]) < 0.5}
    for name, (kind, source, aliases) in list(entries.items()):
        aliases = {a for a in aliases if a.lstrip("=").lower() not in noisy}
        entries[name] = (kind, source, aliases)
        if not aliases:
            del entries[name]
    write()
    print(f"{len(entries)} concepts, {sum(len(e[2]) for e in entries.values())} aliases, {len(noisy)} noisy aliases dropped")
    print(f"{lexicon.DATA}: {lexicon.DATA.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
