"""The one place "today" is decided."""

from __future__ import annotations

from datetime import date, datetime

#: Dates in this app are calendar dates a person lived through, so nothing
#: earlier than this is a real entry -- it is a mistyped year. The bound matters
#: because the trend draws one point per day from the first logged date: a single
#: "0206" asked for 660,000 of them.
EARLIEST_DATE = date(2000, 1, 1)


def today() -> date:
    """The local calendar date, from the container's TZ.

    Everything stored is a LOCAL date (BUILD_SPEC §5.1), so comparing it with the
    UTC date is wrong for the first hour or two after midnight: a goal started
    "today" would not have begun yet.
    """
    return datetime.now().astimezone().date()
