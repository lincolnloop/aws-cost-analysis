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


def _parse_currency(s: str) -> float:
    """Strip formatting and return a float (e.g. ``"$1,234.56"`` → ``1234.56``)."""
    return float(s.replace("$", "").replace(",", ""))


def _parse_percent(s: str) -> float:
    """Strip formatting and return a float (e.g. ``"13%"`` → ``13.0``)."""
    return float(s.rstrip("%"))


def analyze_cost_changes(
    pivot: list[dict],
    threshold_amount: float = 10.0,
    threshold_percent: float = 10.0,
) -> list[CostAlert]:
    """Return alerts where both the absolute and percent change exceed thresholds.

    Args:
        pivot: Records produced by ``create_cost_pivot`` (``list[dict]``).
        threshold_amount: Minimum absolute dollar change to trigger an alert.
        threshold_percent: Minimum percent change to trigger an alert.

    Returns:
        Alerts sorted by absolute change amount descending.
    """
    alerts: list[CostAlert] = []

    for row in pivot:
        # Identify the label column ("Service" or "Account").
        label = row.get("Service", row.get("Account"))

        # Skip the synthetic Total summary row.
        if label == "Total":
            continue

        # Skip entries with missing data.
        if "-" in (row["+/- $"], row["+/- %"]):
            continue

        change_amount = _parse_currency(row["+/- $"])
        change_percent = _parse_percent(row["+/- %"])

        if not (
            abs(change_amount) >= threshold_amount
            and abs(change_percent) >= threshold_percent
        ):
            continue

        # Identify month columns: everything that is not the label, "+/- $", "+/- %".
        skip_keys = {"+/- $", "+/- %", "Service", "Account"}
        month_cols = [k for k in row if k not in skip_keys]

        prev_cost = _parse_currency(row[month_cols[0]])
        curr_cost = _parse_currency(row[month_cols[-1]])

        alerts.append(
            CostAlert(
                service=label,
                prev_cost=prev_cost,
                curr_cost=curr_cost,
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
