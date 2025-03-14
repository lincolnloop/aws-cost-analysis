"""AWS Cost Analysis CLI.

Provides command line interface for AWS cost analysis functionality.
"""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum, auto
from dataclasses import dataclass
from functools import partial
from os import environ
from pathlib import Path
from typing import Optional, Self

import click
import pandas as pd
from tabulate import tabulate

from . import cost_analysis as ca, cost_alerts

DEFAULT_OUTPUT_DIR = Path("cost_reports")


class OutputFormat(StrEnum):
    JSON = auto()
    CSV = auto()
    HTML = auto()
    TSV = auto()
    
@dataclass(frozen=True, slots=True)
class CliConfig:
    output_dir: Path
    profile: str = environ.get("AWS_PROFILE", "default")
    
    @classmethod
    def create(cls, output_dir: Path = DEFAULT_OUTPUT_DIR) -> Self:
        output_dir.mkdir(exist_ok=True)
        return cls(output_dir=output_dir)
        
    def get_profile_dir(self) -> Path:
        """Create and return profile-specific directory."""
        profile_dir = self.output_dir / self.profile
        profile_dir.mkdir(exist_ok=True)
        return profile_dir


@click.group()
@click.option(
    "--output-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=DEFAULT_OUTPUT_DIR,
    help="Directory for output files",
)
@click.pass_context
def cli(ctx: click.Context, output_dir: Path) -> None:
    """Analyze AWS costs across accounts and services."""
    ctx.ensure_object(dict)
    ctx.obj["config"] = CliConfig.create(output_dir)
    
def get_timestamped_path(base_path: Path, prefix: str) -> Path:
    """Create timestamped path for outputs."""
    return base_path / f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"


@cli.command()
@click.option("--months", default=2, help="Months of history to analyze")
@click.option(
    "--format",
    type=click.Choice([f.value for f in OutputFormat]),
    default=OutputFormat.JSON.value,
    help="Output format",
)
@click.option(
    "--table",
    is_flag=True,
    help="Display results in terminal as table",
)
@click.option(
    "--sheets",
    is_flag=True,
    help="Display results in terminal in a sheets-friendly comma-separated format",
)
@click.option(
    "--include-current",
    is_flag=True,
    help="Include current month in analysis",
)
@click.pass_context
def analyze_accounts(ctx: click.Context, months: int, format: str, table: bool, sheets: bool, include_current: bool) -> None:
    """Analyze costs across AWS accounts."""
    df, pivot = ca.analyze_account_costs(months, include_current=include_current)
    
    if sheets:
        click.echo(pivot.to_csv(index=False))
    elif table:
        click.echo("\nAccount Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql", showindex=False))
        click.echo()
    
    config = ctx.obj["config"]
    profile_dir = config.get_profile_dir()
    base_path = get_timestamped_path(profile_dir, f"account_costs_{months}m")

    match format:
        case OutputFormat.HTML.value:
            df.to_html(f"{base_path}_raw.html")
            pivot.to_html(f"{base_path}_pivot.html")
            fig = ca.create_cost_bar_graph(df)
            fig.write_html(str(base_path.with_suffix(".html")))
        case OutputFormat.JSON.value:
            df.to_json(f"{base_path}_raw.json", orient="records", indent=2)
            pivot.to_json(f"{base_path}_pivot.json", orient="records", indent=2)
        case OutputFormat.CSV.value:
            df.to_csv(f"{base_path}_raw.csv", index=False)
            pivot.to_csv(f"{base_path}_pivot.csv", index=False)
        case OutputFormat.TSV.value:
            df.to_csv(f"{base_path}_raw.tsv", index=False, sep='\t')
            pivot.to_csv(f"{base_path}_pivot.tsv", index=False, sep='\t')


@cli.command()
@click.option("--months", default=2, help="Months of history to analyze")
@click.option(
    "--format",
    type=click.Choice([f.value for f in OutputFormat]),
    default=OutputFormat.JSON.value,
    help="Output format",
)
@click.option(
    "--table",
    is_flag=True,
    help="Display results in terminal as table",
)
@click.option(
    "--include-current",
    is_flag=True,
    help="Include current month in analysis",
)
@click.pass_context
def analyze_services(ctx: click.Context, months: int, format: str, table: bool, include_current: bool) -> None:
    """Analyze costs across AWS services."""
    df, pivot = ca.analyze_service_costs(months=months, include_current=include_current)
    
    if table:
        click.echo("\nService Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql", showindex=False))
        click.echo()
    
    config = ctx.obj["config"]
    profile_dir = config.get_profile_dir()
    base_path = get_timestamped_path(profile_dir, f"service_costs_{months}m")
    
    match format:
        case OutputFormat.HTML.value:
            df.to_html(f"{base_path}_raw.html")
            pivot.to_html(f"{base_path}_pivot.html")
            fig = ca.create_cost_bar_graph(df)
            fig.write_html(str(base_path.with_suffix(".html")))
        case OutputFormat.JSON.value:
            df.to_json(f"{base_path}_raw.json", orient="records", indent=2)
            pivot.to_json(f"{base_path}_pivot.json", orient="records", indent=2)
        case OutputFormat.CSV.value:
            df.to_csv(f"{base_path}_raw.csv", index=False)
            pivot.to_csv(f"{base_path}_pivot.csv", index=False)
        case OutputFormat.TSV.value:
            df.to_csv(f"{base_path}_raw.tsv", index=False, sep='\t')
            pivot.to_csv(f"{base_path}_pivot.tsv", index=False, sep='\t')


@cli.command()
@click.option(
    "--amount",
    default=10.0,
    help="Minimum dollar change to alert on",
    type=float,
)
@click.option(
    "--percent",
    default=10.0,
    help="Minimum percent change to alert on",
    type=float,
)
@click.pass_context
def analyze_alerts(
    ctx: click.Context,
    amount: float,
    percent: float,
) -> None:
    """Analyze recent cost data for concerning changes."""
    _, service_pivot = ca.analyze_service_costs(months=2)
    service_pivot = service_pivot.rename(columns={"Account": "Service"})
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
@click.argument('service')
@click.option("--months", default=2, help="Months of history to analyze")
@click.option(
    "--format",
    type=click.Choice([f.value for f in OutputFormat]),
    default=OutputFormat.JSON.value,
    help="Output format",
)
@click.option(
    "--table",
    is_flag=True,
    help="Display results in terminal as table",
)
@click.option(
    "--include-current",
    is_flag=True,
    help="Include current month in analysis",
)
@click.pass_context
def analyze_usage(ctx: click.Context, service: str, months: int, format: str, table: bool, include_current: bool) -> None:
    """Analyze usage costs for a specific service (e.g. 'Amazon RDS')."""
    df, pivot = ca.analyze_service_usage(service, months, include_current=include_current)
    
    if table:
        click.echo(f"\n{service} Usage Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql", showindex=False))
        click.echo()
    
    config = ctx.obj["config"]
    profile_dir = config.get_profile_dir()
    base_path = get_timestamped_path(profile_dir, f"{service.lower().replace(' ', '_')}_usage_{months}m")

    match format:
        case OutputFormat.HTML.value:
            df.to_html(f"{base_path}_raw.html")
            pivot.to_html(f"{base_path}_pivot.html")
            fig = ca.create_cost_bar_graph(df)
            fig.write_html(str(base_path.with_suffix(".html")))
        case OutputFormat.JSON.value:
            df.to_json(f"{base_path}_raw.json", orient="records", indent=2)
            pivot.to_json(f"{base_path}_pivot.json", orient="records", indent=2)
        case OutputFormat.CSV.value:
            df.to_csv(f"{base_path}_raw.csv", index=False)
            pivot.to_csv(f"{base_path}_pivot.csv", index=False)
        case OutputFormat.TSV.value:
            df.to_csv(f"{base_path}_raw.tsv", index=False, sep='\t')
            pivot.to_csv(f"{base_path}_pivot.tsv", index=False, sep='\t')


@cli.command()
@click.argument('service')
@click.option("--months", default=2, help="Months of history to analyze")
@click.option(
    "--format",
    type=click.Choice([f.value for f in OutputFormat]),
    default=OutputFormat.JSON.value,
    help="Output format",
)
@click.option(
    "--table",
    is_flag=True,
    help="Display results in terminal as table",
)
@click.option(
    "--include-current",
    is_flag=True,
    help="Include current month in analysis",
)
@click.pass_context
def analyze_usage_types(ctx: click.Context, service: str, months: int, format: str, table: bool, include_current: bool) -> None:
    """Analyze service costs broken down by usage type (e.g. for 'EC2' or 'RDS')."""
    df, pivot = ca.get_service_usage_breakdown(service, months, include_current=include_current)
    
    if table:
        click.echo(f"\n{service} Usage Type Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql", showindex=False))
        click.echo()
    
    config = ctx.obj["config"]
    profile_dir = config.get_profile_dir()
    base_path = get_timestamped_path(profile_dir, f"{service.lower().replace(' ', '_')}_usage_types_{months}m")

    match format:
        case OutputFormat.HTML.value:
            df.to_html(f"{base_path}_raw.html")
            pivot.to_html(f"{base_path}_pivot.html")
            fig = ca.create_cost_bar_graph(df)
            fig.write_html(str(base_path.with_suffix(".html")))
        case OutputFormat.JSON.value:
            df.to_json(f"{base_path}_raw.json", orient="records", indent=2)
            pivot.to_json(f"{base_path}_pivot.json", orient="records", indent=2)
        case OutputFormat.CSV.value:
            df.to_csv(f"{base_path}_raw.csv", index=False)
            pivot.to_csv(f"{base_path}_pivot.csv", index=False)
        case OutputFormat.TSV.value:
            df.to_csv(f"{base_path}_raw.tsv", index=False, sep='\t')
            pivot.to_csv(f"{base_path}_pivot.tsv", index=False, sep='\t')


@cli.command()
@click.pass_context
def list_available_services(ctx: click.Context) -> None:
    """List all AWS services that have costs in the current billing period."""
    services = ca.list_services()
    click.echo("\nAvailable AWS Services:\n")
    for service in services:
        click.echo(f"  - {service}")
    click.echo()


if __name__ == "__main__":
    cli()