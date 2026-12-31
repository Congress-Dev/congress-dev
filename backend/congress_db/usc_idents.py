"""Finds the content at or below paths of the US Code, such as /us/usc/t42/s1395"""

from typing import Iterable, Optional

from sqlalchemy import false, or_


def is_at_or_below(column, idents: Iterable[Optional[str]]):
    """
    Whether the column has one of the idents, or one of something inside of it.

    /us/usc/t42/s1395 includes /us/usc/t42/s1395/a, but not the section
    /us/usc/t42/s1395a. Without idents, nothing matches.
    """
    conditions = []
    for ident in idents:
        # Some were stored with a wildcard at the end
        ident = (ident or "").strip().rstrip("/%")
        if ident:
            escaped = (
                ident.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            )
            conditions.append(column.ilike(escaped, escape="\\"))
            conditions.append(column.ilike(f"{escaped}/%", escape="\\"))
    return or_(*conditions) if conditions else false()
