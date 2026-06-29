"""AWS Cost Analysis CLI."""
from __future__ import annotations

import csv
import functools
import io
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from os import environ
from pathlib import Path
from typing import Any

import boto3
import click
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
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


def _handle_aws_errors[F: Callable[..., Any]](f: F) -> F:
    """Decorator that converts AWS/botocore exceptions to clean ClickExceptions."""

    @functools.wraps(f)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return f(*args, **kwargs)
        except NoCredentialsError as exc:
            raise click.ClickException(f"AWS credentials not found: {exc}") from exc
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "Unknown")
            msg = exc.response.get("Error", {}).get("Message", str(exc))
            raise click.ClickException(f"AWS error [{code}]: {msg}") from exc
        except BotoCoreError as exc:
            raise click.ClickException(f"AWS error: {exc}") from exc

    return wrapper  # type: ignore[return-value]


def _timestamped_path(base_path: Path, prefix: str) -> Path:
    return base_path / f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"


def _records_to_html_table(records: list[dict]) -> str:
    """Render a list of dicts as a minimal HTML table."""
    if not records:
        return "<table><tr><td>No data</td></tr></table>"
    headers = list(records[0].keys())
    rows_html = "\n".join(
        "<tr>"
        + "".join(f"<td>{row.get(h, '')}</td>" for h in headers)
        + "</tr>"
        for row in records
    )
    header_html = "<tr>" + "".join(f"<th>{h}</th>" for h in headers) + "</tr>"
    return f"<table>\n{header_html}\n{rows_html}\n</table>"


def _write_csv(records: list[dict], path: str, delimiter: str = ",") -> None:
    """Write records to a CSV/TSV file using stdlib csv."""
    if not records:
        Path(path).write_text("")
        return
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(records[0].keys()), delimiter=delimiter
        )
        writer.writeheader()
        writer.writerows(records)


def _write_outputs(
    raw: list[dict],
    pivot: list[dict],
    base_path: Path,
    fmt: str,
) -> None:
    """Write raw and pivot records to disk in the chosen format."""
    match fmt:
        case OutputFormat.HTML:
            Path(f"{base_path}_raw.html").write_text(_records_to_html_table(raw))
            Path(f"{base_path}_pivot.html").write_text(_records_to_html_table(pivot))
            ca.create_cost_bar_graph(raw).write_html(str(base_path.with_suffix(".html")))
        case OutputFormat.JSON:
            Path(f"{base_path}_raw.json").write_text(json.dumps(raw, indent=2))
            Path(f"{base_path}_pivot.json").write_text(json.dumps(pivot, indent=2))
        case OutputFormat.CSV:
            _write_csv(raw, f"{base_path}_raw.csv")
            _write_csv(pivot, f"{base_path}_pivot.csv")
        case OutputFormat.TSV:
            _write_csv(raw, f"{base_path}_raw.tsv", delimiter="\t")
            _write_csv(pivot, f"{base_path}_pivot.tsv", delimiter="\t")


def _format_options[F: Callable[..., Any]](f: F) -> F:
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
@_handle_aws_errors
def analyze_accounts(
    ctx: click.Context,
    months: int,
    fmt: str,
    table: bool,
    sheets: bool,
    include_current: bool,
) -> None:
    """Analyze costs across AWS accounts."""
    raw, pivot = ca.analyze_account_costs(
        months, include_current=include_current, session=ctx.obj["session"]
    )

    if sheets:
        buf = io.StringIO()
        if pivot:
            writer = csv.DictWriter(buf, fieldnames=list(pivot[0].keys()))
            writer.writeheader()
            writer.writerows(pivot)
        click.echo(buf.getvalue())
    elif table:
        click.echo("\nAccount Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql"))
        click.echo()

    profile_dir = ctx.obj["config"].get_profile_dir()
    base = _timestamped_path(profile_dir, f"account_costs_{months}m")
    _write_outputs(raw, pivot, base, fmt)


@cli.command()
@_format_options
@click.pass_context
@_handle_aws_errors
def analyze_services(
    ctx: click.Context,
    months: int,
    fmt: str,
    table: bool,
    include_current: bool,
) -> None:
    """Analyze costs across AWS services."""
    raw, pivot = ca.analyze_service_costs(
        months=months, include_current=include_current, session=ctx.obj["session"]
    )

    if table:
        click.echo("\nService Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql"))
        click.echo()

    profile_dir = ctx.obj["config"].get_profile_dir()
    base = _timestamped_path(profile_dir, f"service_costs_{months}m")
    _write_outputs(raw, pivot, base, fmt)


@cli.command()
@click.option("--amount", default=10.0, type=float, help="Minimum dollar change")
@click.option("--percent", default=10.0, type=float, help="Minimum percent change")
@click.pass_context
@_handle_aws_errors
def analyze_alerts(ctx: click.Context, amount: float, percent: float) -> None:
    """Analyze recent cost data for concerning changes."""
    raw, _ = ca.analyze_service_costs(months=2, session=ctx.obj["session"])
    alerts = cost_alerts.analyze_cost_changes(
        raw,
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
@_handle_aws_errors
def analyze_usage(
    ctx: click.Context,
    service: str,
    months: int,
    fmt: str,
    table: bool,
    include_current: bool,
) -> None:
    """Analyze usage costs for a specific service (e.g. 'Amazon RDS')."""
    raw, pivot = ca.analyze_service_usage(
        service, months, include_current=include_current, session=ctx.obj["session"]
    )

    if table:
        click.echo(f"\n{service} Usage Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql"))
        click.echo()

    profile_dir = ctx.obj["config"].get_profile_dir()
    slug = service.lower().replace(" ", "_")
    base = _timestamped_path(profile_dir, f"{slug}_usage_{months}m")
    _write_outputs(raw, pivot, base, fmt)


@cli.command()
@click.argument("service")
@_format_options
@click.pass_context
@_handle_aws_errors
def analyze_usage_types(
    ctx: click.Context,
    service: str,
    months: int,
    fmt: str,
    table: bool,
    include_current: bool,
) -> None:
    """Analyze service costs broken down by usage type (e.g. 'EC2', 'RDS')."""
    raw, pivot = ca.get_service_usage_breakdown(
        service, months, include_current=include_current, session=ctx.obj["session"]
    )

    if table:
        click.echo(f"\n{service} Usage Type Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql"))
        click.echo()

    profile_dir = ctx.obj["config"].get_profile_dir()
    slug = service.lower().replace(" ", "_")
    base = _timestamped_path(profile_dir, f"{slug}_usage_types_{months}m")
    _write_outputs(raw, pivot, base, fmt)


@cli.command()
@click.pass_context
@_handle_aws_errors
def list_available_services(ctx: click.Context) -> None:
    """List all AWS services with costs in the most recent billing period."""
    services = ca.list_services(session=ctx.obj["session"])
    click.echo("\nAvailable AWS Services:\n")
    for service in services:
        click.echo(f"  - {service}")
    click.echo()


if __name__ == "__main__":
    cli()
