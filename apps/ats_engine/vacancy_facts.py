"""Dates and pay stated in vacancy text. Only what is written is returned; nothing is estimated."""

import datetime as dt
import re

MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_DATE = (
    r"(?:(?:mon|tues?|wednes|thurs?|fri|satur|sun)\w*,?\s+)?"
    r"(\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)?(?:\s+of)?\s+[A-Za-z]{3,9},?\s+\d{4}|[A-Za-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})"
)
DEADLINE = re.compile(
    r"(?:deadline|closing date|apply by|apply before|applications? close[sd]?|advertised until|no later than|"
    rf"applications? (?:must be )?(?:received|submitted) by)(?:\s+on)?[:\s]*{_DATE}",
    re.I,
)
_CURRENCY = r"(?:USD|CAD|GBP|EUR|JMD|TTD|BBD|XCD|US\$|CA\$|C\$|J\$|TT\$|\$|£|€)"
_AMOUNT = r"\d{1,3}(?:,\d{3})+(?:\.\d\d?)?|\d+(?:\.\d\d?)?\s?[kK]\b|\d+(?:\.\d\d?)?"
SALARY = re.compile(
    rf"(?<![A-Za-z])({_CURRENCY})\s?({_AMOUNT})"
    rf"(?:\s*(?:-|–|—|to)\s*(?:{_CURRENCY})?\s?({_AMOUNT}))?"
    rf"(?:\s*(USD|CAD|GBP|EUR|JMD|TTD)\b)?",
    re.I,
)
SYMBOLS = {"US$": "USD", "CA$": "CAD", "C$": "CAD", "J$": "JMD", "TT$": "TTD", "£": "GBP", "€": "EUR", "$": ""}
PERIODS = {
    "hour": (r"per hour|an hour|/\s?h(?:ou)?r\b|\bhourly\b", 2080),
    "day": (r"per day|a day\b|/\s?day\b|\bday rate\b|\bdaily rate\b", 260),
    "biweekly": (r"bi-?weekly|every two weeks|fortnightly", 26),
    "week": (r"per week\b|/\s?week\b|\bweekly\b(?! hours)", 52),
    "month": (r"per month|a month|/\s?month\b|\bmonthly\b", 12),
    "year": (r"per (?:year|annum)|a year|/\s?y(?:ea)?r\b|\bannual(?:ly)?\b|\bp\.?a\.?(?![a-z])", 1),
}
PAY_CONTEXT = re.compile(r"salary|wage|compensation|\bpay\b|remuneration|stipend|\bOTE\b", re.I)


def iso_date(text: str) -> str:
    """'31st December, 2026' or 'December 31, 2026' as 2026-12-31; '' if it is not a real date."""
    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b|,|\bof\b", r"\1 ", text.strip())
    parts = cleaned.split()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned.strip()):
            return dt.date.fromisoformat(cleaned.strip()).isoformat()
        day, month, year = parts if parts[0].isdigit() else (parts[1], parts[0], parts[2])
        return dt.date(int(year), MONTHS[month[:3].lower()], int(day)).isoformat()
    except (ValueError, KeyError, IndexError):
        return ""


def deadline(text: str) -> str:
    match = DEADLINE.search(text)
    return iso_date(match[1]) if match else ""


def _number(value: str) -> float:
    value = value.lower().replace(",", "").strip()
    return float(value[:-1]) * 1000 if value.endswith("k") else float(value)


def salary(text: str) -> dict | None:
    """The first amount that reads as pay: it needs a pay period, a pay word nearby, or to be a range of salary size."""
    for match in SALARY.finditer(text):
        around = text[max(0, match.start() - 60) : match.end() + 40]
        after = text[match.end() : match.end() + 30]
        period = next((name for name, (pattern, _) in PERIODS.items() if re.search(pattern, after, re.I)), "")
        low = _number(match[2])
        high = _number(match[3]) if match[3] else low
        if match[3] and match[3].lower().endswith("k") and low < 1000:
            low *= 1000
        if re.match(r"\s*(million|billion|m\b|bn\b)", after, re.I):
            continue
        if not period:
            if not (PAY_CONTEXT.search(around) and low >= 1000) and not (match[3] and low >= 10_000):
                continue
            period = "year" if low >= 10_000 else ""
        if not period or high < low:
            continue
        currency = (match[4] or SYMBOLS.get(match[1].upper(), match[1])).upper()
        total = re.search(r"\bOTE\b|on[- ]target|total (?:compensation|package|rewards)", around, re.I)
        basis = "total" if total else "base" if re.search(r"\bbase (?:salary|pay|compensation)\b", around, re.I) else "unstated"
        return {"min": low, "max": high, "currency": currency, "period": period, "basis": basis, "evidence": match[0].strip()}
    return None


def annual(amount: float, period: str) -> int:
    return round(amount * PERIODS[period][1])
