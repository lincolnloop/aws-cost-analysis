"""Cost analysis and alerting functionality."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CostAlert:
    """Represents a cost alert for significant changes."""

    service: str
    prev_cost: float
    curr_cost: float
    change_amount: float
    change_percent: float

    @property
    def is_increase(self) -> bool:
        """Whether this represents a cost increase."""
        return self.change_amount > 0


def analyze_cost_changes(
    records: list[dict],
    threshold_amount: float = 10.0,
    threshold_percent: float = 10.0,
) -> list[CostAlert]:
    """Return alerts where both the absolute and percent change exceed thresholds.

    Args:
        records: Raw cost records produced by ``create_cost_dataframe`` —
            each dict has keys ``month`` (``"YYYY-MM"``), ``key`` (service
            name), and ``cost`` (float).
        threshold_amount: Minimum absolute dollar change to trigger an alert.
        threshold_percent: Minimum percent change to trigger an alert.

    Returns:
        Alerts sorted by absolute change amount descending.
    """
    # Collect all months per key: {key: {month: cost}}
    key_months: dict[str, dict[str, float]] = {}
    for row in records:
        key = row["key"]
        month = row["month"]
        cost = float(row["cost"])
        if key not in key_months:
            key_months[key] = {}
        key_months[key][month] = key_months[key].get(month, 0.0) + cost

    alerts: list[CostAlert] = []
    for key, month_costs in key_months.items():
        sorted_months = sorted(month_costs)
        if len(sorted_months) < 2:
            continue

        prev = month_costs[sorted_months[0]]
        curr = month_costs[sorted_months[-1]]

        if not prev:
            continue

        change_amount = curr - prev
        change_percent = (curr - prev) / prev * 100

        if (
            abs(change_amount) >= threshold_amount
            and abs(change_percent) >= threshold_percent
        ):
            alerts.append(
                CostAlert(
                    service=key,
                    prev_cost=prev,
                    curr_cost=curr,
                    change_amount=change_amount,
                    change_percent=change_percent,
                )
            )

    return sorted(alerts, key=lambda x: abs(x.change_amount), reverse=True)


def format_alert(alert: CostAlert) -> str:
    """Format a cost alert for human display."""
    direction = "increased" if alert.is_increase else "decreased"
    return (
        f"{alert.service} costs {direction} by ${abs(alert.change_amount):,.2f} "
        f"({abs(alert.change_percent):+.1f}%) from "
        f"${alert.prev_cost:,.2f} to ${alert.curr_cost:,.2f}"
    )
