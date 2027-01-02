"""Vocabulary of skills and technologies from O*NET and ESCO.

Built by scripts/build_skill_lexicon.py. Each line of skills.tsv.gz is: name, type, source, aliases separated by "|".
An alias that starts with "=" only matches with the same capitals, because in lower case it is an ordinary word.
"""

import gzip
import re
from functools import cache
from pathlib import Path
from typing import NamedTuple

DATA = Path(__file__).parent / "data" / "skills.tsv.gz"
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#.&'’-]*[A-Za-z0-9+#]|[A-Za-z0-9]")
MAX_WORDS = 6


class Concept(NamedTuple):
    name: str
    type: str  # technology / knowledge / skill
    source: str  # onet / esco


class Hit(NamedTuple):
    start: int
    end: int
    concept: Concept


def key(text: str) -> str:
    return " ".join(WORD.findall(text.replace("’", "'").replace("-", " ")))


@cache
def _tables() -> tuple[dict[str, Concept], dict[str, Concept]]:
    """(lower-case alias -> concept, exact-case alias -> concept)."""
    loose: dict[str, Concept] = {}
    strict: dict[str, Concept] = {}
    with gzip.open(DATA, "rt", encoding="utf-8") as handle:
        for line in handle:
            name, kind, source, aliases = line.rstrip("\n").split("\t")
            concept = Concept(name, kind, source)
            for alias in aliases.split("|"):
                if alias.startswith("="):
                    strict.setdefault(key(alias[1:]), concept)
                else:
                    loose.setdefault(key(alias).lower(), concept)
    return loose, strict


def find(text: str) -> list[Hit]:
    """Longest vocabulary entries in the text, left to right, without overlaps."""
    loose, strict = _tables()
    # Hyphens separate words here so that "problem-solving" and "problem solving" are the same entry.
    words = [(m.start(), m.end(), m[0]) for m in WORD.finditer(text.replace("’", "'").replace("-", " "))]
    hits, i = [], 0
    while i < len(words):
        for size in range(min(MAX_WORDS, len(words) - i), 0, -1):
            chunk = words[i : i + size]
            # Only spaces or hyphens may separate the words of one entry.
            if text[chunk[0][0] : chunk[-1][1]].strip(" ") and re.search(r"[,;:()\n/]|\.\s", text[chunk[0][0] : chunk[-1][1]]):
                continue
            phrase = " ".join(w for *_, w in chunk)
            concept = strict.get(phrase) or loose.get(phrase.lower())
            if concept:
                hits.append(Hit(chunk[0][0], chunk[-1][1], concept))
                i += size
                break
        else:
            i += 1
    return hits


def lookup(name: str) -> Concept | None:
    """The concept a whole phrase names, if the vocabulary has it."""
    loose, strict = _tables()
    phrase = key(name)
    return strict.get(phrase) or loose.get(phrase.lower())
