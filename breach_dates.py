"""Normalize provider dates into inclusive calendar ranges."""

import re
from calendar import monthrange
from datetime import date, datetime


DATE_FIELDS = {
    "breach": "breach_date",
    "index": "index_date",
    "publication": "published_mo_yr",
}
MISSING = {"", "-", "unknown", "n/a", "none", "null", "datebreached",
           "dateadded", "acquisition_date", "??/??/????"}
MONTHS = {name: i for i, name in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1
)}


def interval(year, month=None, day=None):
    if day is not None:
        start = end = date(year, month, day)
        precision = "day"
    elif month is not None:
        start = date(year, month, 1)
        end = date(year, month, monthrange(year, month)[1])
        precision = "month"
    else:
        start, end = date(year, 1, 1), date(year, 12, 31)
        precision = "year"
    return {"start": start.isoformat(), "end": end.isoformat(), "precision": precision}


def parse_date(value, provider, kind):
    # XposedOrNot encodes breach months as midnight on the first day.
    month_precision = kind == "publication" or (provider == "XposedOrNot" and kind == "breach")
    if match := re.fullmatch(r"(\d{4})\s*[-–]\s*(\d{4})", value):
        first, last = map(int, match.groups())
        if first <= last:
            return {"start": date(first, 1, 1).isoformat(),
                    "end": date(last, 12, 31).isoformat(), "precision": "range"}
        return None

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?", value):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        # Preserve the calendar date stated by the provider.
        day = None if month_precision else parsed.day
        return interval(parsed.year, parsed.month, day)

    if match := re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", value):
        year, month, day = (int(part) if part else None for part in match.groups())
        if provider in {"BreachNet.pw", "LeakBase.pw"} and kind == "breach":
            month, day = month or None, day or None
            if month is None and day is not None:
                return None
        if month_precision:
            if day is not None:
                date(year, month, day)
            day = None
        return interval(year, month, day)

    if provider == "Hacked-Emails" and kind == "index":
        if match := re.fullmatch(r"([a-z]{3})\s*-\s*(\d{4})", value.lower()):
            month, year = match.groups()
            if month in MONTHS:
                return interval(int(year), MONTHS[month])

    if provider == "WeLeakInfo_1" and kind == "breach":
        if match := re.fullmatch(r"(\d{4})/(\d{2})(?:/(\d{2}))?", value):
            return interval(*(int(part) if part else None for part in match.groups()))
        if match := re.fullmatch(r"(\d{2})[/.](\d{4})", value):
            month, year = map(int, match.groups())
            return interval(year, month)

    if match := re.fullmatch(r"(\d{2}|\?\?)/(\d{2}|\?\?)/(\d{4})", value):
        first, second, year = match.groups()
        if (provider, kind) in {("DeepSearch", "breach"), ("databases.today", "index")}:
            if second == "??" and first != "??":
                return None
            return interval(int(year), None if second == "??" else int(second),
                            None if first == "??" else int(first))
        if (provider, kind) == ("WeLeakInfo_1", "index"):
            return interval(int(year), int(first), int(second))
        if (provider, kind) == ("WeLeakInfo_1", "breach") and "??" not in (first, second):
            a, b = int(first), int(second)
            if a == b or max(a, b) > 12:
                return interval(int(year), min(a, b), max(a, b))

    return None


def normalize_dates(row, provider, coverage):
    normalized = {}
    for kind, field in DATE_FIELDS.items():
        raw = row.get(field)
        if raw is None or str(raw).strip().lower() in MISSING or raw in (
            "0000", "0000-00", "0000-00-00"
        ):
            coverage[kind]["missing"] += 1
            continue
        values = [str(raw).strip()]
        if provider == "HackNotice.com" and kind == "breach":
            values = [value.strip().strip('"') for value in values[0].split('","')]
        ranges = []
        for value in values:
            try:
                parsed = parse_date(value, provider, kind)
            except ValueError:
                parsed = None
            if parsed and parsed not in ranges:
                ranges.append(parsed)
            if not parsed:
                coverage[kind]["unparsed_values"] += 1
        if ranges:
            normalized[kind] = sorted(ranges, key=lambda item: (item["start"], item["end"]))
            coverage[kind]["valid"] += 1
        else:
            coverage[kind]["unresolved"] += 1
    return normalized
