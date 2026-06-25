"""AWS Cost Analysis and Visualization.

Functionality to analyze and visualize AWS costs across accounts and services
via the AWS Cost Explorer API.
"""
from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Any

import boto3
import pandas as pd
import plotly.express as px
from dateutil.relativedelta import relativedelta

from .billing import time_period_month_range

if TYPE_CHECKING:
    from boto3.session import Session


def _client(service_name: str, session: Session | None = None, **kwargs: Any):
    """Construct a boto3 client, using ``session`` when provided.

    When ``session`` is ``None`` the module-level ``boto3.client`` is used,
    which resolves credentials through the standard boto3 chain (env vars,
    shared config, ``AWS_PROFILE``, instance role, etc.). Passing an explicit
    ``boto3.Session`` lets callers drive a specific profile or assumed-role
    credentials without touching process-wide state.
    """
    return (session or boto3).client(service_name, **kwargs)


def cost_explorer_client(session: Session | None = None):
    """Construct a Cost Explorer client (us-east-1 is the only region)."""
    return _client("ce", session, region_name="us-east-1")


SERVICE_ALIASES = {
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


def normalize_service_name(service: str) -> str:
    """Convert common service names/aliases to their Cost Explorer form."""
    lookup = service.lower().replace(" ", "").replace("aws", "").replace("amazon", "")
    return SERVICE_ALIASES.get(lookup, service)


def create_cost_bar_graph(df: pd.DataFrame) -> px.bar:
    """Create a stacked bar graph of monthly costs."""
    return px.bar(
        df,
        title="Monthly Unblended Cost",
        x="month",
        y="cost",
        color="key",
        labels={"cost": "Cost"},
        height=400,
    ).update_layout(barmode="stack")


def get_account_names(session: Session | None = None) -> dict[str, str]:
    """Return {account_id: name} from Organizations, falling back to STS."""
    try:
        organizations = _client("organizations", session)
        accounts = organizations.list_accounts()["Accounts"]
        if accounts:
            return {a["Id"]: a["Name"] for a in accounts}
    except Exception:
        pass
    sts = _client("sts", session)
    account_id = sts.get_caller_identity()["Account"]
    return {account_id: f"Account {account_id}"}


def get_costs_by_dimension(
    dimension: str,
    months: int = 2,
    *,
    include_current: bool = False,
    session: Session | None = None,
) -> list[dict]:
    """Get costs grouped by the specified Cost Explorer dimension."""
    return cost_explorer_client(session).get_cost_and_usage(
        TimePeriod=time_period_month_range(months, include_current=include_current),
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        GroupBy=[{"Type": "DIMENSION", "Key": dimension}],
    )["ResultsByTime"]


def create_cost_dataframe(
    results_by_time: list[dict[str, Any]],
    combine_keys: bool = False,
) -> pd.DataFrame:
    """Convert Cost Explorer results into a tidy DataFrame."""
    if not results_by_time or not any(r.get("Groups") for r in results_by_time):
        return pd.DataFrame(columns=["month", "key", "cost"])

    rows = []
    for result in results_by_time:
        month = datetime.datetime.strptime(
            result["TimePeriod"]["Start"], "%Y-%m-%d"
        ).strftime("%Y-%m")

        monthly_costs: dict[str, float] = {}
        for group in result["Groups"]:
            cost = float(group["Metrics"]["UnblendedCost"]["Amount"])
            if abs(cost) < 0.01:
                continue

            if combine_keys and len(group["Keys"]) > 1:
                key = " : ".join(k for k in group["Keys"] if k != "NoInstanceType")
            else:
                key = group["Keys"][0]

            if key == "AWS Data Transfer":
                continue
            if key in ("AWS Fargate", "Amazon Elastic Container Service"):
                key = "Amazon Elastic Container Service"

            monthly_costs[key] = monthly_costs.get(key, 0) + cost

        for key, cost in monthly_costs.items():
            rows.append({"month": month, "key": key.replace("USW2-", ""), "cost": cost})

    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["month", "key", "cost"])

    return df.groupby(["month", "key"], as_index=False)["cost"].sum()


def create_cost_pivot(df: pd.DataFrame) -> pd.DataFrame:
    """Create a pivot table comparing costs across months with deltas."""
    if df.empty:
        return pd.DataFrame(columns=["Account", "No data available"])

    df = df.groupby(["key", "month"], as_index=False)["cost"].sum()
    pivot_df = df.pivot(index="key", columns="month", values="cost")

    months = sorted(df["month"].unique())
    if len(months) < 2:
        if len(months) == 1:
            curr = months[0]
            prev = (
                datetime.datetime.strptime(curr, "%Y-%m") - relativedelta(months=1)
            ).strftime("%Y-%m")
            months = [prev, curr]
        else:
            today = datetime.datetime.now()
            curr = (today.replace(day=1) - relativedelta(months=1)).strftime("%Y-%m")
            prev = (today.replace(day=1) - relativedelta(months=2)).strftime("%Y-%m")
            months = [prev, curr]

    pivot_df = pivot_df.reindex(columns=months).reset_index()
    pivot_df = pivot_df.rename(columns={"key": "Account"})

    first_month, last_month = months[0], months[-1]
    pivot_df["+/- $"] = pivot_df[last_month] - pivot_df[first_month]
    pivot_df["+/- %"] = pivot_df.apply(
        lambda row: (
            ((row[last_month] - row[first_month]) / row[first_month] * 100)
            if row[first_month] and not pd.isna(row[first_month])
            else None
        ),
        axis=1,
    )

    pivot_df = pivot_df.sort_values(by=last_month, ascending=False)

    total_row = {
        "Account": "Total",
        **{m: pivot_df[m].sum() for m in months},
        "+/- $": pivot_df["+/- $"].sum(),
    }
    if total_row[first_month]:
        total_row["+/- %"] = (
            (total_row[last_month] - total_row[first_month])
            / total_row[first_month]
            * 100
        )
    else:
        total_row["+/- %"] = None

    for col in months:
        pivot_df[col] = pivot_df[col].apply(format_currency)
    pivot_df["+/- %"] = pivot_df["+/- %"].apply(format_percent)
    pivot_df["+/- $"] = pivot_df["+/- $"].apply(format_currency)

    for col in months:
        total_row[col] = format_currency(total_row[col])
    total_row["+/- %"] = format_percent(total_row["+/- %"])
    total_row["+/- $"] = format_currency(total_row["+/- $"])

    return pd.concat([pivot_df, pd.DataFrame([total_row])], ignore_index=True)


def format_currency(val: float) -> str:
    if pd.isna(val) or val == "-":
        return "-"
    return f"${val:,.2f}"


def format_percent(val: float | None) -> str:
    if pd.isna(val) or val == "-":
        return "-"
    return f"{val/100:.0%}"


def analyze_account_costs(
    months: int = 2, *, include_current: bool = False, session: Session | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze costs across AWS accounts."""
    costs = get_costs_by_dimension(
        "LINKED_ACCOUNT",
        months=months,
        include_current=include_current,
        session=session,
    )
    df = create_cost_dataframe(costs)
    if df.empty:
        return df, pd.DataFrame(columns=["key", "cost"])
    return df, create_cost_pivot(df)


def analyze_service_costs(
    months: int = 2, *, include_current: bool = False, session: Session | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze costs across AWS services."""
    costs = get_costs_by_dimension(
        "SERVICE", months=months, include_current=include_current, session=session
    )
    df = create_cost_dataframe(costs)
    pivot = create_cost_pivot(df).rename(columns={"Account": "Service"})
    return df, pivot


def get_service_usage_costs(
    service: str,
    months: int = 2,
    *,
    include_current: bool = False,
    session: Session | None = None,
) -> list[dict[str, Any]]:
    """Get detailed usage costs for a specific service."""
    return cost_explorer_client(session).get_cost_and_usage(
        TimePeriod=time_period_month_range(months, include_current=include_current),
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        GroupBy=[
            {"Type": "DIMENSION", "Key": "USAGE_TYPE"},
            {"Type": "DIMENSION", "Key": "INSTANCE_TYPE"},
        ],
        Filter={"Dimensions": {"Key": "SERVICE", "Values": [service]}},
    )["ResultsByTime"]


def get_service_usage_breakdown(
    service: str,
    months: int = 2,
    *,
    include_current: bool = False,
    session: Session | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Get a breakdown of service costs by usage type."""
    normalized = normalize_service_name(service)
    results = cost_explorer_client(session).get_cost_and_usage(
        TimePeriod=time_period_month_range(months, include_current=include_current),
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        GroupBy=[{"Type": "DIMENSION", "Key": "USAGE_TYPE"}],
        Filter={"Dimensions": {"Key": "SERVICE", "Values": [normalized]}},
    )["ResultsByTime"]
    df = create_cost_dataframe(results)
    return df, create_cost_pivot(df)


def list_services(months: int = 1, *, session: Session | None = None) -> list[str]:
    """List all AWS services with costs in the given period."""
    results = get_costs_by_dimension("SERVICE", months=months, session=session)
    services: set[str] = set()
    for period in results:
        for group in period["Groups"]:
            services.add(group["Keys"][0])
    return sorted(services)


def analyze_service_usage(
    service: str,
    months: int = 2,
    *,
    include_current: bool = False,
    session: Session | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Analyze usage costs for a specific service."""
    normalized = normalize_service_name(service)
    costs = get_service_usage_costs(
        normalized, months, include_current=include_current, session=session
    )
    df = create_cost_dataframe(costs, combine_keys=True)
    return df, create_cost_pivot(df)
