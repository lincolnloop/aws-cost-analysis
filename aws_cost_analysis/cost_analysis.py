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


def time_period_month_range(
    start_months_ago: int = 2,
    *,
    include_current: bool = False,
    end_months_ago: int = 0
) -> Dict[str, str]:
    """Calculate time period for AWS Cost Explorer queries."""
    today = datetime.datetime.today()
    print(f"Debug: Today's date: {today}")
    
    if include_current:
        end_date = today
        print(f"Debug: Including current month, end_date: {end_date}")
    else:
        # Get first day of current month
        current_month_start = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        print(f"Debug: First day of current month: {current_month_start}")
        
        # Get first day of previous month
        prev_month_start = current_month_start - relativedelta(months=1)
        prev_month_start = prev_month_start.replace(hour=0, minute=0, second=0, microsecond=0)
        print(f"Debug: First day of previous month: {prev_month_start}")
        
        # Get first day of next month and use that as the end date
        end_date = prev_month_start + relativedelta(months=1)
        end_date = end_date.replace(hour=0, minute=0, second=0, microsecond=0)
        print(f"Debug: End date (first day of next month): {end_date}")
    
    # Start at first day of month N months ago
    start_month = end_date - relativedelta(months=start_months_ago)
    start_date = start_month.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    print(f"Debug: Start date: {start_date}")
    print(f"Debug: Final time period: {start_date.strftime('%Y-%m-%d %H:%M:%S')} to {end_date.strftime('%Y-%m-%d %H:%M:%S')}")
    
    return {
        "Start": start_date.strftime("%Y-%m-%d"),
        "End": end_date.strftime("%Y-%m-%d")
    }


def get_costs_by_dimension(dimension: str, months: int = 2, *, include_current: bool = False) -> List[Dict]:
    """Get costs grouped by the specified dimension."""
    time_period = time_period_month_range(
        start_months_ago=months,
        include_current=include_current
    )
    
    print(f"Debug: Querying Cost Explorer with time period: {json.dumps(time_period, indent=2)}")
    
    response = CostExplorerClient.get_cost_and_usage(
        TimePeriod=time_period,
        Granularity='MONTHLY',
        Metrics=[
            'UnblendedCost',
            'BlendedCost',
            'AmortizedCost',
            'NetAmortizedCost',
            'NetUnblendedCost'
        ],
        GroupBy=[{'Type': 'DIMENSION', 'Key': dimension}]
    )
    
    print(f"Debug: Cost Explorer response metrics for first group:")
    if response['ResultsByTime'] and response['ResultsByTime'][0].get('Groups'):
        first_group = response['ResultsByTime'][0]['Groups'][0]
        print(json.dumps(first_group['Metrics'], indent=2))
    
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
    """Convert Cost Explorer results into a DataFrame."""
    if not results_by_time or not any(result.get('Groups', []) for result in results_by_time):
        return pd.DataFrame(columns=['month', 'key', 'cost'])
    
    data = []
    for result in results_by_time:
        month = datetime.datetime.strptime(
            result["TimePeriod"]["Start"], "%Y-%m-%d"
        ).strftime("%Y-%m")
        
        monthly_costs = {}
        
        for group in result["Groups"]:
            cost = float(group["Metrics"]["UnblendedCost"]["Amount"])
            
            if abs(cost) < 0.01:  # Ignore costs less than 1 cent
                continue
                
            if combine_keys and len(group["Keys"]) > 1:
                key = " : ".join(k for k in group["Keys"] if k != "NoInstanceType")
            else:
                key = group["Keys"][0]
            
            if key == "AWS Data Transfer":
                continue  # Skip Data Transfer as a separate line item
            
            if key in ["AWS Fargate", "Amazon Elastic Container Service"]:
                key = "Amazon Elastic Container Service"
            
            monthly_costs[key] = monthly_costs.get(key, 0) + cost
            
        for key, cost in monthly_costs.items():
            data.append({
                "month": month,
                "key": key.replace("USW2-", ""),
                "cost": cost
            })
    
    df = pd.DataFrame(data)
    if df.empty:
        return pd.DataFrame(columns=['month', 'key', 'cost'])
    
    return df.groupby(['month', 'key'])['cost'].sum().reset_index()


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

    # Sort by the most recent month's cost, highest first
    pivot_df = pivot_df.sort_values(by=last_month, ascending=False)

    # Add Total row
    total_row = {
        "Account": "Total",
        **{month: pivot_df[month].sum() for month in all_months},
        "+/- $": pivot_df["+/- $"].sum(),
    }
    # Calculate total percentage change
    if total_row[first_month]:
        total_row["+/- %"] = ((total_row[last_month] - total_row[first_month]) / total_row[first_month] * 100)
    else:
        total_row["+/- %"] = None

    # Format columns before adding total
    for col in all_months:
        pivot_df[col] = pivot_df[col].apply(format_currency)
    pivot_df["+/- %"] = pivot_df["+/- %"].apply(format_percent)
    pivot_df["+/- $"] = pivot_df["+/- $"].apply(format_currency)

    # Format total row values
    for col in all_months:
        total_row[col] = format_currency(total_row[col])
    total_row["+/- %"] = format_percent(total_row["+/- %"])
    total_row["+/- $"] = format_currency(total_row["+/- $"])

    # Add total row to DataFrame
    pivot_df = pd.concat([pivot_df, pd.DataFrame([total_row])], ignore_index=True)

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
def analyze_account_costs(months: int = 2, *, include_current: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze costs across AWS accounts.
    
    Args:
        months: Number of months of history
        include_current: Whether to include current month
        
    Returns:
        Tuple of (raw cost DataFrame, pivot table)
    """
    costs = get_costs_by_dimension("LINKED_ACCOUNT", months=months, include_current=include_current)
    account_names = get_account_names()
    
    df = create_cost_dataframe(costs)
    if df.empty:
        return pd.DataFrame(columns=['month', 'key', 'cost']), pd.DataFrame(columns=['key', 'cost'])
    return df, create_cost_pivot(df)


def analyze_service_costs(months: int = 2, *, include_current: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze costs across AWS services."""
    costs = get_costs_by_dimension("SERVICE", months=months, include_current=include_current)
    df = create_cost_dataframe(costs)
    pivot = create_cost_pivot(df)
    pivot = pivot.rename(columns={"Account": "Service"})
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
