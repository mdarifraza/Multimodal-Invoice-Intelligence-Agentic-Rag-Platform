"""Self-query: turn natural-language constraints into metadata filters (vendor, month, year, amount range)."""
from __future__ import annotations

import re

MONTHS = {m: f"{i:02d}" for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], 1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})


def extract_filters(question: str, known_vendors: list[str]) -> dict:
    q = question.lower()
    filt: dict = {}
    vendors = sorted((v for v in known_vendors if v and v.lower() in q), key=len, reverse=True)
    if vendors:
        filt["vendor"] = vendors[0]
    amt = r"(?:rs\.?|inr|₹|\$|aed)?\s*([\d,]+(?:\.\d+)?)"
    if m := re.search(r"(?:above|over|more than|greater than|exceeding|at least|>)\s*" + amt, q):
        filt["total_gt"] = float(m.group(1).replace(",", ""))
    if m := re.search(r"(?:below|under|less than|cheaper than|<)\s*" + amt, q):
        filt["total_lt"] = float(m.group(1).replace(",", ""))
    year = re.search(r"\b(20\d{2})\b", q)
    month = re.search(r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b(?:\s+(20\d{2}))?", q)
    if month and month.group(1) == "may" and not re.search(r"\b(?:in|of|during|for)\s+may\b|\bmay\s+20\d{2}", q):
        month = None                      # the verb "may", not the month
    if month:
        mm = MONTHS[month.group(1)]
        y = month.group(2) or (year.group(1) if year else None)
        if y:
            filt["month"] = f"{y}-{mm}"
        else:
            filt["month_of_year"] = mm
    elif year:
        filt["year"] = int(year.group(1))
    return filt
