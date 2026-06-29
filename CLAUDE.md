# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

### Development and Testing
- **Run tests**: `.venv/bin/pytest` (configured in pyproject.toml `[tool.pytest.ini_options]` with coverage)
- **Install dependencies**: `uv sync`
- **Linting**: `.venv/bin/ruff check aws_cost_analysis tests`
- **Type checking**: `uv run mypy aws_cost_analysis`
- **Build**: `uv build`

### CLI Usage
- **Main CLI**: `aws-costs` - Primary command for cost analysis operations

### CLI Commands
- `aws-costs analyze-accounts` - Analyze costs across AWS accounts
- `aws-costs analyze-services` - Analyze costs across AWS services
- `aws-costs analyze-usage <service>` - Analyze usage costs for specific service
- `aws-costs analyze-usage-types <service>` - Analyze service costs by usage type
- `aws-costs analyze-alerts` - Generate cost change alerts
- `aws-costs list-available-services` - List AWS services with costs

### Common CLI Options
- `--months N` - Number of months of history (default: 2)
- `--format json|csv|html|tsv` - Output format (default: json)
- `--table` - Display results in terminal table
- `--sheets` - Display CSV format for spreadsheet import (accounts only)
- `--include-current` - Include current month in analysis
- `--output-dir PATH` - Directory for output files (default: cost_reports)

## Architecture

### Core Modules
- **cli.py** - Click-based command line interface with commands for different analysis types
- **cost_analysis.py** - Core AWS Cost Explorer integration, data processing, and visualization; returns `list[dict]` records
- **billing.py** - Billing period calculations and time range utilities
- **cost_alerts.py** - Cost change detection and alerting logic (operates on raw numeric records)
- **findings.py** - Security Hub findings

### Data Flow
1. CLI commands invoke cost_analysis functions
2. cost_analysis uses boto3 Cost Explorer API to fetch AWS billing data
3. Raw data is shaped into `list[dict]` records: `[{"month": "YYYY-MM", "key": str, "cost": float}]`
4. Data is pivoted for month-over-month comparisons
5. Results are output as JSON/CSV files and optionally displayed as tables
6. Visualizations are created using Plotly (optional `[viz]` extra)

### Output Structure
- Files saved to `cost_reports/{aws_profile}/` directories
- Timestamped files with format: `{type}_{months}m_{timestamp}_{raw|pivot}.{ext}`
- Raw data contains detailed records, pivot data contains summary comparisons

### AWS Integration
- Uses boto3 Cost Explorer client (us-east-1 region)
- Requires AWS credentials configured (profiles supported via AWS_PROFILE)
- Organizations API used for account name resolution
- Service name normalization handles common aliases (rds -> Amazon Relational Database Service)

### Key Features
- Multi-account cost analysis across AWS Organizations
- Service-level cost breakdown and trending
- Usage type analysis for detailed service costs
- Cost change alerting with configurable thresholds (operates on raw `list[dict]` records)
- Multiple output formats (JSON, CSV, HTML, TSV)
- Interactive CLI tables and spreadsheet-friendly output
- Time period flexibility with current month inclusion option
