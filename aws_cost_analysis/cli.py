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

def get_timestamped_path(base_path: Path, prefix: str) -> Path:
    """Create timestamped path for outputs."""
    return base_path / f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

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
@click.pass_context
def analyze_accounts(ctx: click.Context, months: int, format: str, table: bool) -> None:
    """Analyze costs across AWS accounts."""
    df, pivot = ca.analyze_account_costs(months)
    
    if table:
        click.echo("\nAccount Cost Analysis:\n")
        click.echo(tabulate(pivot, headers="keys", tablefmt="psql", showindex=False))
        click.echo()
    
    config = ctx.obj["config"]
    profile_dir = config.get_profile_dir()
    base_path = get_timestamped_path(profile_dir, f"account_costs_{months}m")

    # Create graph figure based on raw data
    fig = ca.create_cost_bar_graph(df.rename(columns={
        "month": "Month",
        "key": "Key",
        "cost": "UnblendedCost"
    }))

    match format:
        case OutputFormat.HTML.value:
            df.to_html(f"{base_path}_raw.html")
            pivot.to_html(f"{base_path}_pivot.html")
            fig.write_html(str(base_path.with_suffix(".html")))
        case OutputFormat.JSON.value:
            df.to_json(f"{base_path}_raw.json", orient="records", indent=2)
            pivot.to_json(f"{base_path}_pivot.json", orient="records", indent=2)
        case OutputFormat.CSV.value:
            df.to_csv(f"{base_path}_raw.csv", index=False)
            pivot.to_csv(f"{base_path}_pivot.csv", index=False)

# [Keep all other command functions the same...]

if __name__ == "__main__":
    cli()