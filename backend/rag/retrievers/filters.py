from __future__ import annotations

from typing import Any


def match_filter(meta: dict[str, Any], filt: dict[str, Any] | None) -> bool:
    """Metadata filter used by every retriever. Keys: vendor, month, year, doc_id, currency, kind, total_gt, total_lt."""
    if not filt:
        return True
    for key, want in filt.items():
        if want is None:
            continue
        if key == "vendor" and str(meta.get("vendor", "")).lower() != str(want).lower():
            return False
        if key == "month" and meta.get("month") != want:
            return False
        if key == "month_of_year" and str(meta.get("month", ""))[-2:] != want:
            return False
        if key == "year" and meta.get("year") != int(want):
            return False
        if key == "doc_id" and meta.get("doc_id") != want:
            return False
        if key == "currency" and str(meta.get("currency", "")).upper() != str(want).upper():
            return False
        if key == "kind" and meta.get("kind") != want:
            return False
        if key == "total_gt" and not (meta.get("total") is not None and meta["total"] > float(want)):
            return False
        if key == "total_lt" and not (meta.get("total") is not None and meta["total"] < float(want)):
            return False
    return True
