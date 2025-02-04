"""FastMCP server for AWS Cost Analysis."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum, auto
from pathlib import Path
from typing import Annotated, Optional

from mcp.server.fastmcp import FastMCP, Context

from . import cost_analysis as ca
from . import cost_alerts
from .cli import OutputFormat


class OutputFormat(StrEnum):
    """Output formats supported by analysis tools."""
    JSON = auto()
    CSV = auto()
    HTML = auto()


# Create FastMCP server with required dependencies
mcp = FastMCP(
    "AWS Cost Analysis",
    dependencies=[
        "boto3",
        "pandas",
        "plotly",
        "tabulate",
    ],
)


@mcp.tool()
async def analyze_accounts(
    months: Annotated[int, "Number of months of history to analyze"] = 2,
    output_format: Annotated[OutputFormat, "Desired output format"] = OutputFormat.JSON,
    ctx: Context | None = None,
) -> dict:
    """Analyze costs across AWS accounts."""
    if ctx:
        ctx.info(f"Analyzing account costs over {months} months")
        ctx.info(f"Output format: {output_format}")

    # Get raw data and pivot
    df, pivot = ca.analyze_account_costs(months)
    
    # Create visualization if HTML output
    if output_format == OutputFormat.HTML:
        fig = ca.create_cost_bar_graph(df)
        
    # Return formatted results
    return {
        "raw_data": df.to_dict(orient="records"),
        "pivot_data": pivot.to_dict(orient="records"),
        "plot_html": fig.to_html() if output_format == OutputFormat.HTML else None,
    }


@mcp.tool()
async def analyze_services(
    months: Annotated[int, "Number of months of history to analyze"] = 2,
    output_format: Annotated[OutputFormat, "Desired output format"] = OutputFormat.JSON,
    ctx: Context | None = None,
) -> dict:
    """Analyze costs across AWS services."""
    if ctx:
        ctx.info(f"Analyzing service costs over {months} months")
        ctx.info(f"Output format: {output_format}")

    # Get raw data and pivot
    df, pivot = ca.analyze_service_costs(months)
    
    # Create visualization if HTML output
    if output_format == OutputFormat.HTML:
        fig = ca.create_cost_bar_graph(df)
        
    return {
        "raw_data": df.to_dict(orient="records"),
        "pivot_data": pivot.to_dict(orient="records"),
        "plot_html": fig.to_html() if output_format == OutputFormat.HTML else None,
    }


@mcp.tool()
async def analyze_usage(
    service: Annotated[str, "AWS service to analyze (e.g. 'Amazon RDS')"],
    months: Annotated[int, "Number of months of history to analyze"] = 2,
    output_format: Annotated[OutputFormat, "Desired output format"] = OutputFormat.JSON,
    ctx: Context | None = None,
) -> dict:
    """Analyze usage costs for a specific service."""
    if ctx:
        ctx.info(f"Analyzing usage for {service} over {months} months")
        ctx.info(f"Output format: {output_format}")

    # Get raw data and pivot
    df, pivot = ca.analyze_service_usage(service, months)
    
    # Create visualization if HTML output
    if output_format == OutputFormat.HTML:
        fig = ca.create_cost_bar_graph(df)
        
    return {
        "raw_data": df.to_dict(orient="records"),
        "pivot_data": pivot.to_dict(orient="records"),
        "plot_html": fig.to_html() if output_format == OutputFormat.HTML else None,
    }


@mcp.tool()
async def analyze_alerts(
    amount: Annotated[float, "Minimum dollar change to alert on"] = 10.0,
    percent: Annotated[float, "Minimum percent change to alert on"] = 10.0,
    ctx: Context | None = None,
) -> list[dict]:
    """Analyze recent cost data for concerning changes."""
    if ctx:
        ctx.info(f"Analyzing alerts (${amount:,.2f}, {percent}%)")

    # Get service costs and analyze changes
    _, service_pivot = ca.analyze_service_costs(months=2)
    alerts = cost_alerts.analyze_cost_changes(
        service_pivot,
        threshold_amount=amount,
        threshold_percent=percent,
    )
    
    # Convert alerts to dicts for JSON serialization
    return [
        {
            "service": alert.service,
            "prev_cost": alert.prev_cost,
            "curr_cost": alert.curr_cost,
            "change_amount": alert.change_amount,
            "change_percent": alert.change_percent,
            "is_increase": alert.is_increase,
            "formatted": cost_alerts.format_alert(alert),
        }
        for alert in alerts
    ]


@mcp.resource("services://list/{months}")
def list_available_services(months: int = 1) -> list[str]:
    """List all AWS services with costs in the given period."""
    return ca.list_services(months=months)


def run_mcp_server() -> None:
    """Run the MCP server."""
    mcp.run()


if __name__ == "__main__":
    run_mcp_server()
