"""Find skill mentions in text and say what kind of mention each one is.

Order of work for each sentence:
  1. the curated list and the O*NET/ESCO vocabulary find names they know;
  2. the trained tagger marks skills, knowledge and qualifications in their context;
  3. overlapping finds are merged and given one normal name;
  4. wording around the mention decides whether it is negated, and how strongly a person claims it.
Nothing here infers a skill that the text does not mention.
"""

import re
from dataclasses import asdict, dataclass, field

from ..taxonomy import CERTIFICATIONS, find_spans
from . import lexicon, tagger

QUALIFICATION = re.compile(
    r"\b(degree|diploma|bachelor|master'?s|b\.?sc|m\.?sc|ph\.?d|mba|gcse|a[- ]levels?|nvq|hnd|certificat\w+|certified|licen[cs]\w+|"
    r"accredit\w+|chartered|qualification|qualified)\b",
    re.I,
)
CERTIFICATE = re.compile(r"\b(certificat\w+|certified|licen[cs]\w+|accredit\w+|registration)\b", re.I)
NEGATED = re.compile(
    r"\b(?:no|without|not? (?:need|require)\w*(?: any)?|don'?t need|do not need|never used|lack(?:s|ing)?)\s+"
    r"(?:\w+\s+){0,3}?$|\b(?:no|not? have|have not|haven'?t|never)\s+(?:\w+\s+){0,3}?(?:experience|worked|exposure|knowledge)\s+(?:\w+\s+){0,2}?$",
    re.I,
)
NEGATED_AFTER = re.compile(r"^[^,;.]{0,40}?\b(?:(?:is|are) )?(?:not|n't) (?:required|necessary|needed|essential|expected)", re.I)
LEARNING = re.compile(
    r"\b(learning|studying|currently (?:pursuing|completing|taking)|working towards?|in progress|enrolled|preparing for)\b", re.I
)
EXPOSURE = re.compile(
    r"\b(exposure to|exposed to|familiar(?:ity)? with|aware(?:ness)? of|basic|introductory|beginner|some|shadow\w*|observ\w+|assist\w*|"
    r"help\w*|interest(?:ed)? in|coursework)\b",
    re.I,
)
OTHERS = re.compile(
    r"\b(?:team|clients?|customers?|company|department|colleagues?|vendor)\s+(?:that |who |which )?(?:us\w+|ran|runs?|work\w*)\b", re.I
)
DONE = re.compile(
    r"^\W*(?:\w+ly )?(?:\w+ed|built|led|ran|wrote|taught|kept|made|set|won|oversaw|administer|manage|maintain|configure|deploy|develop|"
    r"design|operate|install|support|monitor|prepare|process|handle|provide|create|train|supervise|\w+ing)\b",
    re.I,
)


@dataclass
class Mention:
    start: int
    end: int
    text: str
    name: str  # normal name when a vocabulary knows it, otherwise the wording itself
    kind: str  # technology / knowledge / skill / certification / qualification / experience / occupation / domain
    sources: list[str] = field(default_factory=list)
    negated: bool = False
    confidence: float = 1.0

    def as_dict(self) -> dict:
        return asdict(self)


def negated(sentence: str, start: int, end: int) -> bool:
    return bool(NEGATED.search(sentence[max(0, start - 60) : start]) or NEGATED_AFTER.search(sentence[end:]))


def claim_strength(sentence: str, start: int, end: int, listed: bool = False) -> str:
    """How a resume sentence claims a skill: none, learning, exposure, mentioned, listed or demonstrated."""
    before = sentence[:end]
    if negated(sentence, start, end):
        return "none"
    if LEARNING.search(sentence):
        return "learning"
    if OTHERS.search(before):
        return "mentioned"
    if EXPOSURE.search(sentence[max(0, start - 50) : start]):
        return "exposure"
    if listed:
        return "listed"
    return "demonstrated" if DONE.search(sentence) else "mentioned"


KIND = {
    "SKILL": "skill",
    "KNOWLEDGE": "knowledge",
    "QUALIFICATION": "qualification",
    "EXPERIENCE": "experience",
    "OCCUPATION": "occupation",
    "DOMAIN": "domain",
}


def _known(sentence: str) -> list[Mention]:
    found = [
        Mention(start, end, sentence[start:end], name, "certification" if name in CERTIFICATIONS else "technology", ["list"])
        for start, end, name in find_spans(sentence)
    ]
    for hit in lexicon.find(sentence):
        if any(hit.start < m.end and m.start < hit.end for m in found):
            continue
        found.append(Mention(hit.start, hit.end, sentence[hit.start : hit.end], hit.concept.name, hit.concept.type, [hit.concept.source]))
    return found


def extract(sentences: list[str], include: tuple[str, ...] = ("technology", "knowledge", "skill")) -> list[list[Mention]]:
    """Mentions in each sentence, in order.

    With the model, what counts as a mention is its decision; the lists name and confirm what it found and add
    certifications. Adding every list hit as well cost 4 points of precision on the development data for 1 of recall
    (fixtures/ats_eval/extraction.json). Without the model the lists are all there is.
    """
    model = tagger.get()
    tagged = model.tag(sentences) if model else [[] for _ in sentences]
    out = []
    for sentence, entities in zip(sentences, tagged, strict=True):
        known = {(m.start, m.end): m for m in _known(sentence) if m.kind in (*include, "certification")}
        mentions = {span: m for span, m in known.items() if not model or m.kind == "certification"}
        for entity in entities:
            text = sentence[entity.start : entity.end]
            span = (entity.start, entity.end)
            if same := mentions.get(span) or known.get(span):
                mentions[span] = same
                same.sources.append("model")
                same.confidence = max(same.confidence, entity.score)
                continue
            kind = KIND[entity.label]
            if kind in ("knowledge", "skill", "qualification") and QUALIFICATION.search(text):
                kind = "certification" if CERTIFICATE.search(text) else "qualification"
            concept = lexicon.lookup(text) if kind in ("knowledge", "skill") else None
            mentions[span] = Mention(
                *span, text, concept.name if concept and concept.type == "technology" else text, kind, ["model"], confidence=entity.score
            )
        for mention in mentions.values():
            mention.negated = negated(sentence, mention.start, mention.end)
        out.append(sorted(mentions.values(), key=lambda m: (m.start, m.end)))
    return out
