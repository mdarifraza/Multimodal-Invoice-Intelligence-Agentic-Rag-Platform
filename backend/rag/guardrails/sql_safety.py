"""Allow-list SQL validator for the text-to-SQL route: single read-only SELECT over approved tables only."""
from __future__ import annotations

import re

ALLOWED_TABLES = {"approved_records"}
_FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|replace|truncate|grant|revoke|exec|execute|vacuum|copy|call)\b", re.I)


class UnsafeSQL(ValueError):
    pass


def validate_sql(sql: str, allowed: set[str] | None = None, max_rows: int = 100) -> str:
    allowed = allowed or ALLOWED_TABLES
    s = sql.strip().rstrip(";").strip()
    if not s:
        raise UnsafeSQL("empty query")
    if ";" in s:
        raise UnsafeSQL("multiple statements are not allowed")
    if "--" in s or "/*" in s:
        raise UnsafeSQL("comments are not allowed")
    if not re.match(r"(?is)^\s*(select|with)\b", s):
        raise UnsafeSQL("only SELECT queries are allowed")
    if _FORBIDDEN.search(s):
        raise UnsafeSQL("query contains a forbidden keyword")
    tables = {t.lower() for t in re.findall(r"(?i)\b(?:from|join)\s+([A-Za-z_][\w\.]*)", s)}
    if not tables or not tables <= allowed:
        raise UnsafeSQL(f"table not allowed: {sorted(tables - allowed)}")
    if not re.search(r"(?i)\blimit\s+\d+\s*$", s):
        s = f"{s} LIMIT {max_rows}"
    return s
