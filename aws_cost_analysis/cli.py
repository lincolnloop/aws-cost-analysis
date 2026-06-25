"""AWS Cost Analysis CLI."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from os import environ
from pathlib import Path

import boto3
import click
import pandas as pd
from tabulate import tabulate

from . import cost_alerts
from . import cost_analysis as ca

DEFAULT_OUTPUT_DIR = Path("cost_reports")


class OutputFormat(StrEnum):
    JSON = "json"
    CSV = "csv"
    HTML = "html"
    TSV = "tsv"


@dataclass(frozen=True, slots=True)
class CliConfig:
    output_dir: Path
    profile: str

    @classmethod
    def create(cls, output_dir: Path, profile: str | None = None) -> CliConfig:
        output_dir.mkdir(exist_ok=True)
        return cls(
            output_dir=output_dir,
            profile=profile or environ.get("AWS_PROFILE", "default"),
        )

    def get_profile_dir(self) -> Path:
        profile_dir = self.output_dir / self.profile
        profile_dir.mkdir(exist_ok=True)
        return profile_dir


def _timestamped_path(base_path: Path, prefix: str) -> Path:
    return base_path / f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"


def _write_outputs(
    df: pd.DataFrame,
    pivot: pd.DataFrame,
    base_path: Path,
    fmt: str,
) -> None:
    """Write raw and pivot DataFrames to disk in the chosen format."""
    match fmt:
        case OutputFormat.HTML:
            df.to_html(f"{base_path}_raw.html")
            pivot.to_html(f"{base_path}_pivot.html")
            ca.create_cost_bar_graph(df).write_html(str(base_path.with_suffix(".html")))
        case OutputFormat.JSON:
            df.to_json(f"{base_path}_raw.json", orient="records", indent=2)
            pivot.to_json(f"{base_path}_pivot.json", orient="records", indent=2)
        case OutputFormat.CSV:
            df.to_csv(f"{base_path}_raw.csv", index=False)
            pivot.to_csv(f"{base_path}_pivot.csv", index=False)
        case OutputFormat.TSV:
            df.to_csv(f"{base_path}_raw.tsv", index=False, sep="\t")
            pivot.to_csv(f"{base_path}_pivot.tsv", index=False, sep="\t")


def _format_options(f):
    """Decorator bundling --format / --table / --include-current."""
    f = click.option("--include-current", is_flag=True, help="Include current month")(f)
    f = click.option("--table", is_flag=True, help="Display in terminal as a table")(f)
    f = click.option(
        "--format",
        "fmt",
        type=click.Choice([fmt.value for fmt in OutputFormat]),
        default=OutputFormat.JSON.value,
        help="Output format",
    )(f)
    f = click.option("--months", default=2, help="Months of history to analyze")(f)
    return f


@click.group()
@click.option(
    "--output-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=DEFAULT_OUTPUT_DIR,
    help="Directory for output files",
)
@click.option(
    "--profile",
    "aws_profile",
    default=None,
    help=(
        "AWS profile name for the boto3 session. "
        "Defaults to the standard credential chain (env vars, AWS_PROFILE, "
        "instance role, etc.)."
    ),
)
@click.option(
    "--region",
    default=None,
    help="AWS region for the boto3 session.",
)
@click.pass_context
def cli(
    ctx: click.Context,
    output_dir: Path,
    aws_profile: str | None,
    region: str | None,
) -> None:
    """Analyze AWS costs across accounts and services."""
    ctx.ensure_object(dict)
    ctx.obj["config"] = CliConfig.create(output_dir, aws_profile)
    ctx.obj["session"] = (
        boto3.Session(profile_name=aws_profile, region_name=region)
        if (aws_profile or region)
        else None
    )


@cli.command()
@_format_options
@click.option(
    "--sheets",
    is_flag=True,
    help="Print pivot as CSV for spreadsheet import",
)
@click.pass_context
def analyze_accounts(
    ctx: click.Context,
    months: int,
    fmt: str,
    table: bool,
    sheets: bool,
    include_current: bool,
) -> None:
    """Analyze costs across AWS accounts."""
    df, pivot = ca.analyze_account_costs(
        months, include_current=include_current, session=ctx.obj["session"]
    )

    if sheets:
        click.echo(pivot.to_csv(index=False))
    elif table:
        click.echo("\nAccount Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql", showindex=False))
        click.echo()

    profile_dir = ctx.obj["config"].get_profile_dir()
    base = _timestamped_path(profile_dir, f"account_costs_{months}m")
    _write_outputs(df, pivot, base, fmt)


@cli.command()
@_format_options
@click.pass_context
def analyze_services(
    ctx: click.Context,
    months: int,
    fmt: str,
    table: bool,
    include_current: bool,
) -> None:
    """Analyze costs across AWS services."""
    df, pivot = ca.analyze_service_costs(
        months=months, include_current=include_current, session=ctx.obj["session"]
    )

    if table:
        click.echo("\nService Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql", showindex=False))
        click.echo()

    profile_dir = ctx.obj["config"].get_profile_dir()
    base = _timestamped_path(profile_dir, f"service_costs_{months}m")
    _write_outputs(df, pivot, base, fmt)


@cli.command()
@click.option("--amount", default=10.0, type=float, help="Minimum dollar change")
@click.option("--percent", default=10.0, type=float, help="Minimum percent change")
@click.pass_context
def analyze_alerts(ctx: click.Context, amount: float, percent: float) -> None:
    """Analyze recent cost data for concerning changes."""
    _, service_pivot = ca.analyze_service_costs(months=2, session=ctx.obj["session"])
    alerts = cost_alerts.analyze_cost_changes(
        service_pivot,
        threshold_amount=amount,
        threshold_percent=percent,
    )

    if not alerts:
        click.echo("No significant cost changes found.")
        return

    click.echo(f"\nFound {len(alerts)} significant cost changes:\n")
    for alert in alerts:
        click.echo(f"- {cost_alerts.format_alert(alert)}")


@cli.command()
@click.argument("service")
@_format_options
@click.pass_context
def analyze_usage(
    ctx: click.Context,
    service: str,
    months: int,
    fmt: str,
    table: bool,
    include_current: bool,
) -> None:
    """Analyze usage costs for a specific service (e.g. 'Amazon RDS')."""
    df, pivot = ca.analyze_service_usage(
        service, months, include_current=include_current, session=ctx.obj["session"]
    )

    if table:
        click.echo(f"\n{service} Usage Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql", showindex=False))
        click.echo()

    profile_dir = ctx.obj["config"].get_profile_dir()
    slug = service.lower().replace(" ", "_")
    base = _timestamped_path(profile_dir, f"{slug}_usage_{months}m")
    _write_outputs(df, pivot, base, fmt)


@cli.command()
@click.argument("service")
@_format_options
@click.pass_context
def analyze_usage_types(
    ctx: click.Context,
    service: str,
    months: int,
    fmt: str,
    table: bool,
    include_current: bool,
) -> None:
    """Analyze service costs broken down by usage type (e.g. 'EC2', 'RDS')."""
    df, pivot = ca.get_service_usage_breakdown(
        service, months, include_current=include_current, session=ctx.obj["session"]
    )

    if table:
        click.echo(f"\n{service} Usage Type Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql", showindex=False))
        click.echo()

    profile_dir = ctx.obj["config"].get_profile_dir()
    slug = service.lower().replace(" ", "_")
    base = _timestamped_path(profile_dir, f"{slug}_usage_types_{months}m")
    _write_outputs(df, pivot, base, fmt)


@cli.command()
@click.pass_context
def list_available_services(ctx: click.Context) -> None:
    """List all AWS services with costs in the most recent billing period."""
    services = ca.list_services(session=ctx.obj["session"])
    click.echo("\nAvailable AWS Services:\n")
    for service in services:
        click.echo(f"  - {service}")
    click.echo()


if __name__ == "__main__":
    cli()
