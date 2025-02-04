"""AWS Cost Analysis and Visualization.

This module provides functionality to analyze and visualize AWS costs across accounts
and services using the AWS Cost Explorer API.
"""

from __future__ import annotations

import datetime
import json
from typing import Any, Dict, Sequence, Optional
from collections.abc import Sequence as ABCSequence

import boto3
import math
import pandas as pd
import plotly.express as px
from .billing import time_period_month_range

CostExplorerClient = boto3.client("ce", region_name="us-east-1")

def create_cost_dataframe(results_by_time: Sequence[Dict[str, Any]], combine_keys: bool = False) -> pd.DataFrame:
    """Convert Cost Explorer results into a DataFrame."""
    data = []
    for result in results_by_time:
        month = datetime.datetime.strptime(
            result["TimePeriod"]["Start"], "%Y-%m-%d"
        ).strftime("%Y-%m")
        
        for group in result["Groups"]:
            cost = float(group["Metrics"]["UnblendedCost"]["Amount"])
            if cost < 0.05:  # Filter out negligible costs
                continue
            
            key = group["Keys"][0]
            if combine_keys and len(group["Keys"]) > 1:
                key = " : ".join(k for k in group["Keys"] if k != "NoInstanceType")
                
            data.append({
                "month": month,  # Keep lowercase for consistency
                "key": key,      # Keep lowercase for consistency
                "cost": cost     # Keep lowercase for consistency
            })
    
    return pd.DataFrame(data)

def create_cost_pivot(df: pd.DataFrame) -> pd.DataFrame:
    """Create a pivot table comparing costs across months."""
    # Ensure we're working with lowercase column names
    df = df.rename(columns=str.lower)
    
    pivot_df = df.pivot(index="key", columns="month", values="cost")
    if pivot_df.empty:
        raise ValueError("No data to pivot")
        
    months = pivot_df.columns
    if len(months) < 2:
        raise ValueError("Need at least 2 months of data")
        
    prev_month, curr_month = months[-2:]
    pivot_df = pivot_df[[prev_month, curr_month]].reset_index()
    
    # Calculate differences
    pivot_df["+/- $"] = pivot_df[curr_month] - pivot_df[prev_month] 
    pivot_df["+/- %"] = pivot_df.apply(
        lambda row: (
            ((row[curr_month] - row[prev_month]) / row[prev_month] * 100)
            if row[prev_month] and not pd.isna(row[prev_month])
            else None
        ),
        axis=1,
    )

    # Sort by percentage change before formatting
    pivot_df = pivot_df.sort_values(by="+/- %", ascending=False, na_position="last")

    # Format columns
    for col in [prev_month, curr_month]:
        pivot_df[col] = pivot_df[col].apply(format_currency)
    pivot_df["+/- %"] = pivot_df["+/- %"].apply(format_percent)
    pivot_df["+/- $"] = pivot_df["+/- $"].apply(format_currency)

    # Clean up
    pivot_df = pivot_df.reset_index(drop=True)
    
    return pivot_df

# [Keep all other utility functions the same...]

def analyze_account_costs(months: int = 2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze costs across AWS accounts."""
    costs = get_costs_by_dimension("LINKED_ACCOUNT", months)
    account_names = get_account_names()
    
    df = create_cost_dataframe(costs)
    # Make sure we use lowercase column names consistently
    df = df.rename(columns=str.lower)
    df["key"] = df["key"].map(account_names)
    
    return df, create_cost_pivot(df)

def analyze_service_costs(months: int = 2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze costs across AWS services."""
    costs = get_costs_by_dimension("SERVICE", months)
    df = create_cost_dataframe(costs)
    return df, create_cost_pivot(df)

# [Keep all other analysis functions the same...]
