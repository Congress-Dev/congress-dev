"""Which Congress sits when"""

from datetime import date, timedelta
from typing import List

# For how long the previous Congress is still imported. Its last bills are published and
# signed in the first weeks of the new one
OVERLAP = timedelta(days=90)


def congress_for(day: date) -> int:
    """The Congress sitting on a day; a new one starts on January 3 of odd years"""
    year = day.year - 1 if (day.month, day.day) < (1, 3) else day.year
    return (year - 2001) // 2 + 107


def get_congress_start_date(congress_number: int) -> date:
    """Get the start date for a given Congress number."""
    start_year = 2001 + (congress_number - 107) * 2
    return date(start_year, 1, 3)


def congresses_to_import(day: date) -> List[int]:
    """The Congress sitting on a day, after the previous one if that just ended"""
    current = congress_for(day)
    if day - get_congress_start_date(current) < OVERLAP:
        return [current - 1, current]
    return [current]
