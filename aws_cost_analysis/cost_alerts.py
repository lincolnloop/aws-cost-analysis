"""Cost analysis and alerting functionality."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import pandas as pd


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
    df: pd.DataFrame,
    threshold_amount: float = 10.0,
    threshold_percent: float = 10.0,
) -> List[CostAlert]:
    """Analyze cost changes for significant variations.
    
    Args:
        df: DataFrame with Service, month columns and +/- columns
        threshold_amount: Minimum dollar change to alert on
        threshold_percent: Minimum percent change to alert on
        
    Returns:
        List of alerts for significant changes
    """
    alerts = []
    
    for _, row in df.iterrows():
        # Skip entries with missing data
        if "-" in (row["+/- $"], row["+/- %"]):
            continue
            
        # Extract numeric values
        change_amount = float(row["+/- $"].replace("$", "").replace(",", ""))
        change_percent = float(row["+/- %"].rstrip("%"))
        
        # Check for significant changes
        if (abs(change_amount) >= threshold_amount and 
            abs(change_percent) >= threshold_percent):
            
            prev_cost = float(row[row.index[-4]].replace("$", "").replace(",", ""))
            curr_cost = float(row[row.index[-3]].replace("$", "").replace(",", ""))
            
            alerts.append(
                CostAlert(
                    service=row["Service"],
                    prev_cost=prev_cost,
                    curr_cost=curr_cost,
                    change_amount=change_amount,
                    change_percent=change_percent,
                )
            )
    
    # Sort by absolute change amount
    return sorted(alerts, key=lambda x: abs(x.change_amount), reverse=True)


def format_alert(alert: CostAlert) -> str:
    """Format a cost alert for display.
    
    Args:
        alert: Cost alert to format
        
    Returns:
        Formatted alert string
    """
    direction = "increased" if alert.is_increase else "decreased"
    return (
        f"{alert.service} costs {direction} by ${abs(alert.change_amount):,.2f} "
        f"({abs(alert.change_percent):+.1f}%) from "
        f"${alert.prev_cost:,.2f} to ${alert.curr_cost:,.2f}"
    )