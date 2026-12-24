import re
from datetime import date

STATED = re.compile(r"(\d{1,2})(?:\.\d)?\s*(?:\+|plus)?\s*(?:(?:-|–|—|to)\s*(\d{1,2})\s*\+?)?\s*(?:years?|yrs?)\b", re.I)
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
POINT = r"(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*|(\d{1,2})/)?((?:19|20)\d{2}|'\d{2})"
RANGE = re.compile(rf"\b{POINT}\s*(?:-|–|—|to)\s*(?:{POINT}|(present|current|now|today|till date|ongoing))", re.I)

LEVELS = (
    (re.compile(r"\b(intern|internship|trainee|apprentice|working student)\b", re.I), (0, 0)),
    (re.compile(r"\b(junior|jr|graduate|entry level|fresher)\b", re.I), (0, 2)),
    (re.compile(r"\b(director|head|vp|vice president|chief)\b", re.I), (12, None)),
    (re.compile(r"\b(principal|distinguished|fellow)\b", re.I), (10, None)),
    (re.compile(r"\b(staff|manager)\b", re.I), (8, None)),
    (re.compile(r"\b(lead|architect)\b", re.I), (7, None)),
    (re.compile(r"\b(senior|sr)\b", re.I), (5, None)),
)


def required_years(title: str, description: str) -> tuple[int | None, int | None]:
    found = []
    for line in [title, *description.splitlines()]:
        if re.search(r"\bexp(?:erience)?\b", line, re.I):
            for low, high in STATED.findall(line):
                if int(low) <= 15:
                    found.append((int(low), int(high) if high and int(high) >= int(low) else None))
    if found:
        return max(found, key=lambda years: years[0])
    return next((years for pattern, years in LEVELS if pattern.search(title)), (None, None))


def month_index(month: str, number: str, year: str) -> int:
    full = 2000 + int(year[1:]) if year.startswith("'") else int(year)
    position = MONTHS.index(month.lower()) if month else min(max(int(number), 1), 12) - 1 if number else 0
    return full * 12 + position


def worked_years(text: str) -> float | None:
    today = date.today()
    this_month = today.year * 12 + today.month
    spans = []
    for m1, n1, y1, m2, n2, y2, ongoing in RANGE.findall(text):
        start = month_index(m1, n1, y1)
        end = this_month if ongoing else month_index(m2, n2, y2) + (1 if m2 or n2 else 0)
        if start < end <= this_month:
            spans.append((start, end))
    if not spans:
        return None
    total, reached = 0, 0
    for start, end in sorted(spans):
        total += max(0, end - max(start, reached))
        reached = max(reached, end)
    return round(total / 12, 1)
