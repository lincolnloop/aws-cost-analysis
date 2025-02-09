from __future__ import annotations

from dateutil.relativedelta import relativedelta

"""AWS Cost Analysis and Visualization.

This module provides functionality to analyze and visualize AWS costs across accounts
and services using the AWS Cost Explorer API.
"""

import datetime
import json
from typing import Any, Dict, List, Optional

import boto3
import math
import pandas as pd
import plotly.express as px
from .billing import time_period_month_range

CostExplorerClient = boto3.client("ce", region_name="us-east-1")


def normalize_service_name(service: str) -> str:
    """Convert common service names to their AWS Cost Explorer form.
    
    Args:
        service: Service name as provided by user
        
    Returns:
        Normalized service name
    """
    mappings = {
        "rds": "Amazon Relational Database Service",
        "amazon rds": "Amazon Relational Database Service",
        "relational database service": "Amazon Relational Database Service",
        "amazonrds": "Amazon Relational Database Service",
        "ec2": "Amazon Elastic Compute Cloud - Compute",
        "elastic compute cloud": "Amazon Elastic Compute Cloud - Compute",
        "amazonec2": "Amazon Elastic Compute Cloud - Compute",
        "s3": "Amazon Simple Storage Service",
        "simple storage service": "Amazon Simple Storage Service",
        "amazons3": "Amazon Simple Storage Service",
        "ecs": "Amazon Elastic Container Service",
        "elastic container service": "Amazon Elastic Container Service",
        "amazonecs": "Amazon Elastic Container Service",
        "fargate": "Amazon Elastic Container Service",
        "cloudwatch": "AmazonCloudWatch",
        "amazon cloudwatch": "AmazonCloudWatch",
        "amazoncloudwatch": "AmazonCloudWatch",
        "cloudwatchevents": "CloudWatch Events",
        "events": "CloudWatch Events",
        "dynamodb": "Amazon DynamoDB",
        "amazondynamodb": "Amazon DynamoDB",
        "lambda": "AWS Lambda",
        "awslambda": "AWS Lambda",
        "sns": "Amazon Simple Notification Service",
        "simple notification service": "Amazon Simple Notification Service",
        "amazonsns": "Amazon Simple Notification Service",
        "sqs": "Amazon Simple Queue Service",
        "simple queue service": "Amazon Simple Queue Service",
        "amazonsqs": "Amazon Simple Queue Service",
        "vpc": "Amazon Virtual Private Cloud",
        "virtual private cloud": "Amazon Virtual Private Cloud",
        "amazonvpc": "Amazon Virtual Private Cloud",
        "ecr": "Amazon EC2 Container Registry (ECR)",
        "container registry": "Amazon EC2 Container Registry (ECR)",
        "amazonecr": "Amazon EC2 Container Registry (ECR)",
    }
    # Remove spaces, convert to lowercase, and remove any 'aws' or 'amazon' prefix
    lookup = service.lower().replace(" ", "")
    lookup = lookup.replace("aws", "").replace("amazon", "")
    return mappings.get(lookup, service)


def create_cost_bar_graph(df: pd.DataFrame) -> px.bar:
    """Create a stacked bar graph of costs over time.
    
    Args:
        df: DataFrame with Month, UnblendedCost and Key columns
        
    Returns:
        Plotly bar chart figure
    """
    return px.bar(
        df,
        title="Monthly Unblended Cost",
        x="Month",
        y="UnblendedCost", 
        color="Key",
        labels={"UnblendedCost": "Cost"},
        height=400,
    ).update_layout(barmode="stack")


def get_account_name() -> str:
    """Retrieve the current AWS account name using Organizations API.
    
    Returns:
        str: The account name
    """
    session = boto3.Session()
    account_id = session.client("sts").get_caller_identity()["Account"]
    return session.client("organizations").describe_account(
        AccountId=account_id
    )["Account"]["Name"]


def get_costs_by_dimension(dimension: str, months: int = 12) -> List[Dict]:
    """Get costs grouped by the specified dimension."""
    client = boto3.client('ce')
    
    end_date = datetime.datetime.now()
    start_date = end_date - datetime.timedelta(days=30 * months)
    
    response = client.get_cost_and_usage(
        TimePeriod={
            'Start': start_date.strftime('%Y-%m-%d'),
            'End': end_date.strftime('%Y-%m-%d')
        },
        Granularity='MONTHLY',
        Metrics=['UnblendedCost'],
        GroupBy=[{'Type': 'DIMENSION', 'Key': dimension}]
    )
    
    return response['ResultsByTime']


def get_account_names() -> dict[str, str]:
    """Get mapping of account IDs to names from Organizations.
    
    Returns:
        Dict mapping account IDs to names
    """
    try:
        organizations = boto3.client("organizations")
        accounts = organizations.list_accounts()["Accounts"]
        if not accounts:
            raise ValueError("No accounts found")
        return {a["Id"]: a["Name"] for a in accounts}
    except Exception:
        # If organizations API fails, use account ID as name
        sts = boto3.client("sts")
        account_id = sts.get_caller_identity()["Account"]
        return {account_id: f"Account {account_id}"}


def create_cost_dataframe(results_by_time: List[Dict[str, Any]], combine_keys: bool = False) -> pd.DataFrame:
    """Convert Cost Explorer results into a DataFrame.
    
    Args:
        results_by_time: Cost data from Cost Explorer API
        combine_keys: If True, combine multiple keys with ':' separator
        
    Returns:
        DataFrame with columns: Month, Key, UnblendedCost
    """
    # Initialize empty DataFrame with correct columns if no results
    if not results_by_time or not any(result.get('Groups', []) for result in results_by_time):
        return pd.DataFrame(columns=['month', 'key', 'cost'])
    
    data = []
    for result in results_by_time:
        month = datetime.datetime.strptime(
            result["TimePeriod"]["Start"], "%Y-%m-%d"
        ).strftime("%Y-%m")
        
        for group in result["Groups"]:
            cost = float(group["Metrics"]["UnblendedCost"]["Amount"])
            if abs(cost) < 0.000001:  # Only filter truly negligible costs
                continue
            
            if combine_keys and len(group["Keys"]) > 1:
                key = " : ".join(k for k in group["Keys"] if k != "NoInstanceType")
            else:
                key = group["Keys"][0]
                
            data.append({
                "month": month,
                "key": key.replace("USW2-", ""),  # Clean up usage type names
                "cost": cost
            })
    
    df = pd.DataFrame(data)
    return df if not df.empty else pd.DataFrame(columns=['month', 'key', 'cost'])


def create_cost_pivot(df: pd.DataFrame) -> pd.DataFrame:
    """Create a pivot table comparing costs across months.
    
    Args:
        df: DataFrame with month, key, cost columns
        
    Returns:
        Pivot table with cost comparisons
    """
    if df.empty:
        return pd.DataFrame(columns=["Account", "No data available"])
        
    # First aggregate any duplicate entries
    df = df.groupby(['key', 'month'])['cost'].sum().reset_index()
    pivot_df = df.pivot(index="key", columns="month", values="cost")
        
    # Get the most recent months we have data for
    months = sorted(df['month'].unique())
    if len(months) < 2:
        # Create an empty month column for comparison if we don't have enough data
        if len(months) == 1:
            curr_month = months[0]
            prev_month = (datetime.datetime.strptime(curr_month, '%Y-%m') - relativedelta(months=1)).strftime('%Y-%m')
            months = [prev_month, curr_month]
        else:
            # If no data at all, use last two months
            today = datetime.datetime.now()
            curr_month = (today.replace(day=1) - relativedelta(months=1)).strftime('%Y-%m')
            prev_month = (today.replace(day=1) - relativedelta(months=2)).strftime('%Y-%m')
            months = [prev_month, curr_month]
            
    # Get all months in chronological order
    all_months = sorted(months)
    pivot_df = pivot_df[all_months].reset_index()
    # Rename columns for display
    pivot_df = pivot_df.rename(columns={"key": "Account"})
    
    # Calculate differences between first and last month
    first_month, last_month = all_months[0], all_months[-1]
    pivot_df["+/- $"] = pivot_df[last_month] - pivot_df[first_month]
    pivot_df["+/- %"] = pivot_df.apply(
        lambda row: (
            ((row[last_month] - row[first_month]) / row[first_month] * 100)
            if row[first_month] and not pd.isna(row[first_month])
            else None
        ),
        axis=1,
    )

    # Sort by percentage change before formatting
    pivot_df = pivot_df.sort_values(by="+/- %", ascending=False, na_position="last")

    # Format columns
    # Format all month columns
    for col in all_months:
        pivot_df[col] = pivot_df[col].apply(format_currency)
    pivot_df["+/- %"] = pivot_df["+/- %"].apply(format_percent)
    pivot_df["+/- $"] = pivot_df["+/- $"].apply(format_currency)

    # Clean up
    pivot_df = pivot_df.reset_index(drop=True)
    
    return pivot_df


def format_currency(val: float) -> str:
    """Format a number as currency.
    
    Args:
        val: Number to format
        
    Returns:
        Formatted currency string
    """
    if pd.isna(val) or val == "-":
        return "-"
    return f"${val:,.2f}"


def format_percent(val: Optional[float]) -> str:
    """Format a number as a percentage.
    
    Args:
        val: Number to format
        
    Returns:
        Formatted percentage string
    """
    if pd.isna(val) or val == "-":
        return "-"
    return f"{val/100:.0%}"


# Main analysis functions
def analyze_account_costs(months: int = 2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze costs across AWS accounts.
    
    Args:
        months: Number of months of history
        
    Returns:
        Tuple of (raw cost DataFrame, pivot table)
    """
    costs = get_costs_by_dimension("LINKED_ACCOUNT", months)
    account_names = get_account_names()
    
    df = create_cost_dataframe(costs)
    print(f"Debug columns: {df.columns}")
    # Keep the account ID as the key - no mapping needed
    
    if df.empty:
        return pd.DataFrame(columns=['month', 'key', 'cost']), pd.DataFrame(columns=['key', 'cost'])
    return df, create_cost_pivot(df)


def analyze_service_costs(months: int = 2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze costs across AWS services.
    
    Args:
        months: Number of months of history
        
    Returns:
        Tuple of (raw cost DataFrame, pivot table)
    """
    costs = get_costs_by_dimension("SERVICE", months)
    df = create_cost_dataframe(costs)
    pivot = create_cost_pivot(df)
    pivot = pivot.rename(columns={"Account": "Service"})  # Fix column name for service costs
    return df, pivot


def get_service_usage_costs(service: str, months: int = 2) -> List[Dict[str, Any]]:
    """Get detailed usage costs for a specific service.
    
    Args:
        service: The AWS service to analyze (e.g. 'Amazon RDS')
        months: Number of months of history
        
    Returns:
        List of cost data results by time period
    """
    kwargs = {
        "TimePeriod": time_period_month_range(start_months_ago=months, end_months_ago=0),
        "Granularity": "MONTHLY",
        "Metrics": ["UnblendedCost"],
        "GroupBy": [
            {"Type": "DIMENSION", "Key": "USAGE_TYPE"},
            {"Type": "DIMENSION", "Key": "INSTANCE_TYPE"}
        ],
        "Filter": {
            "Dimensions": {
                "Key": "SERVICE",
                "Values": [service]
            }
        }
    }
    
    results = CostExplorerClient.get_cost_and_usage(**kwargs)["ResultsByTime"]
    return results


def get_service_usage_breakdown(service: str, months: int = 2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Get detailed breakdown of service costs by usage type.
    
    Args:
        service: Service name (e.g. 'Amazon RDS', 'EC2')
        months: Number of months of history
        
    Returns:
        Tuple of (raw DataFrame, pivot table)
    """
    print(f"Debug: Input service name: {service}")
    normalized = normalize_service_name(service)
    print(f"Debug: Normalized service name: {normalized}")
    
    # Print out start and end dates for debugging
    time_period = time_period_month_range(start_months_ago=months, end_months_ago=0)
    print(f"Debug: Time period: {time_period}")
    
    kwargs = {
        "TimePeriod": time_period_month_range(start_months_ago=months, end_months_ago=0),
        "Granularity": "MONTHLY",
        "Metrics": ["UnblendedCost"],
        "GroupBy": [
            {"Type": "DIMENSION", "Key": "USAGE_TYPE"},
        ],
        "Filter": {
            "Dimensions": {
                "Key": "SERVICE",
                "Values": [normalized]
            }
        }
    }
    
    results = CostExplorerClient.get_cost_and_usage(**kwargs)["ResultsByTime"]
    df = create_cost_dataframe(results)
    return df, create_cost_pivot(df)


def list_services(months: int = 1) -> List[str]:
    """List all AWS services with costs in the given period.
    
    Args:
        months: Number of months to look back
        
    Returns:
        List of service names
    """
    results = get_costs_by_dimension("SERVICE", months=months)
    services = set()
    print("Debug: Listing services - results from AWS:")
    for period in results:
        print(json.dumps(period, indent=2))
        for group in period["Groups"]:
            services.add(group["Keys"][0])
    return sorted(services)


def analyze_service_usage(service: str, months: int = 2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze usage costs for a specific service.
    
    Args:
        service: The AWS service to analyze (e.g. 'Amazon RDS')
        months: Number of months of history
        
    Returns:
        Tuple of (raw cost DataFrame, pivot table)
    """
    # Normalize service name
    normalized = normalize_service_name(service)
    
    costs = get_service_usage_costs(normalized, months)
    df = create_cost_dataframe(costs, combine_keys=True)
    return df, create_cost_pivot(df)
