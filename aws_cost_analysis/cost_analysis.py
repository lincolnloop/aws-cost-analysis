"""AWS Cost Analysis and Visualization.

Functionality to analyze and visualize AWS costs across accounts and services
via the AWS Cost Explorer API.
"""
from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dateutil.relativedelta import relativedelta

from .billing import time_period_month_range

if TYPE_CHECKING:
    from boto3.session import Session


def _client(service_name: str, session: Session | None = None, **kwargs: Any) -> Any:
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


def create_cost_bar_graph(records: list[dict]) -> Any:
    """Create a stacked bar graph of monthly costs.

    Requires the ``[viz]`` extra (plotly).
    """
    import plotly.express as px  # noqa: PLC0415

    return px.bar(
        records,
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
    except (ClientError, BotoCoreError):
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
) -> list[dict]:
    """Convert Cost Explorer results into a list of row dicts.

    Each row has keys ``month``, ``key``, and ``cost``.  Rows with
    ``abs(cost) < 0.01`` are dropped.  When *combine_keys* is ``True`` and a
    group has more than one key, the keys are joined with `` : `` (excluding
    ``"NoInstanceType"``).
    """
    if not results_by_time or not any(r.get("Groups") for r in results_by_time):
        return []

    # Accumulate costs per (month, key) so we can aggregate duplicates.
    aggregated: dict[tuple[str, str], float] = {}

    for result in results_by_time:
        month = datetime.datetime.strptime(
            result["TimePeriod"]["Start"], "%Y-%m-%d"
        ).strftime("%Y-%m")

        for group in result["Groups"]:
            cost = float(group["Metrics"]["UnblendedCost"]["Amount"])
            if abs(cost) < 0.01:
                continue

            if combine_keys and len(group["Keys"]) > 1:
                key = " : ".join(k for k in group["Keys"] if k != "NoInstanceType")
            else:
                key = group["Keys"][0]

            aggregated[(month, key)] = aggregated.get((month, key), 0.0) + cost

    if not aggregated:
        return []

    return [
        {"month": month, "key": key, "cost": cost}
        for (month, key), cost in aggregated.items()
    ]


def format_currency(val: float | str | None) -> str:
    """Format a numeric value as a dollar string, or ``"-"`` for missing data."""
    if val is None or val == "-":
        return "-"
    try:
        f = float(val)
    except (TypeError, ValueError):
        return "-"
    return f"${f:,.2f}"


def format_percent(val: float | str | None) -> str:
    """Format a numeric value as a percentage string, or ``"-"`` for missing data."""
    if val is None or val == "-":
        return "-"
    try:
        f = float(val)
    except (TypeError, ValueError):
        return "-"
    return f"{f / 100:.0%}"


def create_cost_pivot(records: list[dict]) -> list[dict]:
    """Create a pivot table comparing costs across months with deltas.

    Input is the ``list[dict]`` produced by :func:`create_cost_dataframe`.
    Each output record is::

        {"Account": <key>, "<month1>": "<formatted>", ...,
         "+/- $": "...", "+/- %": "..."}

    A ``Total`` row is appended last.  Records are sorted by the last month's
    numeric cost descending (missing values sorted last).
    """
    if not records:
        return []

    # Collect unique months and keys.
    months_set: set[str] = set()
    keys_set: set[str] = set()
    for row in records:
        months_set.add(row["month"])
        keys_set.add(row["key"])

    months = sorted(months_set)

    # If only one month of data, synthesise the previous month column.
    if len(months) == 1:
        curr = months[0]
        prev = (
            datetime.datetime.strptime(curr, "%Y-%m") - relativedelta(months=1)
        ).strftime("%Y-%m")
        months = [prev, curr]

    first_month, last_month = months[0], months[-1]

    # Build a lookup: (key, month) -> cost
    cost_lookup: dict[tuple[str, str], float] = {}
    for row in records:
        k = (row["key"], row["month"])
        cost_lookup[k] = cost_lookup.get(k, 0.0) + row["cost"]

    # Build per-key numeric data before formatting.
    key_rows: list[dict] = []
    for key in keys_set:
        first_val = cost_lookup.get((key, first_month))
        last_val = cost_lookup.get((key, last_month))

        if first_val is not None and last_val is not None:
            delta_dollar: float | None = last_val - first_val
            delta_pct: float | None = (
                (last_val - first_val) / first_val * 100 if first_val else None
            )
        else:
            delta_dollar = None
            delta_pct = None

        month_values = {m: cost_lookup.get((key, m)) for m in months}

        key_rows.append(
            {
                "_key": key,
                "_months": month_values,
                "_delta_dollar": delta_dollar,
                "_delta_pct": delta_pct,
                "_last_val": last_val,
            }
        )

    # Sort by last_month numeric value descending; missing values last.
    key_rows.sort(
        key=lambda r: (r["_last_val"] is None, -(r["_last_val"] or 0.0))
    )

    # Compute Total row numerics.
    total_month_vals: dict[str, float] = {m: 0.0 for m in months}
    for row in key_rows:
        for m in months:
            v = row["_months"].get(m)
            if v is not None:
                total_month_vals[m] += v

    total_first = total_month_vals.get(first_month, 0.0)
    total_last = total_month_vals.get(last_month, 0.0)

    # Sum only the per-row deltas that are present (not None).
    total_delta_dollar: float = sum(
        r["_delta_dollar"] for r in key_rows if r["_delta_dollar"] is not None
    )
    total_delta_pct: float | None = (
        (total_last - total_first) / total_first * 100 if total_first else None
    )

    # Format and assemble output records.
    output: list[dict] = []
    for row in key_rows:
        record: dict = {"Account": row["_key"]}
        for m in months:
            record[m] = format_currency(row["_months"].get(m))
        record["+/- $"] = format_currency(row["_delta_dollar"])
        record["+/- %"] = format_percent(row["_delta_pct"])
        output.append(record)

    # Total row.
    total_record: dict = {"Account": "Total"}
    for m in months:
        total_record[m] = format_currency(total_month_vals[m])
    total_record["+/- $"] = format_currency(total_delta_dollar)
    total_record["+/- %"] = format_percent(total_delta_pct)
    output.append(total_record)

    return output


def analyze_account_costs(
    months: int = 2, *, include_current: bool = False, session: Session | None = None
) -> tuple[list[dict], list[dict]]:
    """Analyze costs across AWS accounts."""
    costs = get_costs_by_dimension(
        "LINKED_ACCOUNT",
        months=months,
        include_current=include_current,
        session=session,
    )
    raw = create_cost_dataframe(costs)
    if not raw:
        return [], []
    return raw, create_cost_pivot(raw)


def analyze_service_costs(
    months: int = 2, *, include_current: bool = False, session: Session | None = None
) -> tuple[list[dict], list[dict]]:
    """Analyze costs across AWS services."""
    costs = get_costs_by_dimension(
        "SERVICE", months=months, include_current=include_current, session=session
    )
    raw = create_cost_dataframe(costs)
    pivot = create_cost_pivot(raw)
    # Rename the "Account" key to "Service" in each pivot record.
    pivot = [
        {("Service" if k == "Account" else k): v for k, v in rec.items()}
        for rec in pivot
    ]
    return raw, pivot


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
) -> tuple[list[dict], list[dict]]:
    """Get a breakdown of service costs by usage type."""
    normalized = normalize_service_name(service)
    results = cost_explorer_client(session).get_cost_and_usage(
        TimePeriod=time_period_month_range(months, include_current=include_current),
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        GroupBy=[{"Type": "DIMENSION", "Key": "USAGE_TYPE"}],
        Filter={"Dimensions": {"Key": "SERVICE", "Values": [normalized]}},
    )["ResultsByTime"]
    raw = create_cost_dataframe(results)
    return raw, create_cost_pivot(raw)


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
) -> tuple[list[dict], list[dict]]:
    """Analyze usage costs for a specific service."""
    normalized = normalize_service_name(service)
    costs = get_service_usage_costs(
        normalized, months, include_current=include_current, session=session
    )
    raw = create_cost_dataframe(costs, combine_keys=True)
    return raw, create_cost_pivot(raw)
