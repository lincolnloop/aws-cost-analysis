"""Billing period calculations for AWS Cost Explorer queries."""
from __future__ import annotations

from datetime import date

from dateutil.relativedelta import relativedelta


def previous_month(count: int) -> tuple[date, date]:
    """Return (start, end) for the month `count` months before today.

    The end date is the first day of the following month, matching the
    half-open interval Cost Explorer expects.
    """
    today = date.today()
    start_date = today.replace(day=1) - relativedelta(months=count)
    end_date = start_date + relativedelta(months=1)
    return start_date, end_date


def time_period_month_range(
    start_months_ago: int = 2,
    *,
    include_current: bool = False,
) -> dict[str, str]:
    """Calculate the {Start, End} time period for Cost Explorer queries.

    By default, the range covers `start_months_ago` complete months ending at
    the first day of the current month. With `include_current=True`, the range
    extends through today.
    """
    today = date.today()

    if include_current:
        end_date = today
    else:
        end_date = today.replace(day=1)

    start_date = (end_date - relativedelta(months=start_months_ago)).replace(day=1)

    return {
        "Start": start_date.strftime("%Y-%m-%d"),
        "End": end_date.strftime("%Y-%m-%d"),
    }


def get_month_name(d: date) -> str:
    """Return a human-friendly month name like 'January 2026'."""
    return d.strftime("%B %Y")
