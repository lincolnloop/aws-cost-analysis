# aws-cost-analysis

CLI, web, and MCP tools for analyzing AWS costs across accounts and services.
Wraps the AWS Cost Explorer API and adds month-over-month pivots, change
alerts, usage-type breakdowns, and Plotly visualizations.

## Install

```bash
pyenv install 3.12  # if not already installed
uv sync
```

`uv sync` builds a virtualenv in `.venv` and installs the project in editable
mode.

## AWS credentials

The tools use the standard boto3 credential chain. Pick a profile via
`AWS_PROFILE`:

```bash
export AWS_PROFILE=my-profile
```

Required IAM permissions:

- `ce:GetCostAndUsage`
- `organizations:ListAccounts` (for account-name resolution)
- `securityhub:GetFindings` (only for the `/findings` endpoint)

## CLI

```bash
aws-costs analyze-accounts --months 3 --table
aws-costs analyze-services --months 6 --format csv
aws-costs analyze-usage "Amazon RDS" --months 2 --table
aws-costs analyze-usage-types ec2 --months 3 --table
aws-costs analyze-alerts --amount 50 --percent 15
aws-costs list-available-services
```

Common options:

| flag | description |
|---|---|
| `--months N` | Months of history (default `2`) |
| `--include-current` | Include the current (incomplete) month |
| `--format json\|csv\|tsv\|html` | Persisted output format |
| `--table` | Print pivot table to terminal |
| `--sheets` | Print CSV to stdout (accounts only) |
| `--output-dir DIR` | Output directory (default `cost_reports/`) |

Outputs land in `cost_reports/{AWS_PROFILE}/` with timestamped filenames like
`account_costs_2m_20260504_171500_pivot.json`.

## Web server

```bash
aws-cost-server  # binds 0.0.0.0:8000
```

Endpoints:

- `GET /accounts?months=N&include_current=bool`
- `GET /services?months=N&include_current=bool`
- `GET /services/{service}/usage?months=N`
- `GET /alerts?amount=10&percent=10`
- `GET /findings?severity=HIGH&days=30`

## MCP server

```bash
aws-cost-mcp
```

Exposes `analyze_accounts`, `analyze_services`, `analyze_usage`,
`analyze_alerts` as tools, plus a `services://list/{months}` resource.

## Development

```bash
uv sync
.venv/bin/pytest
.venv/bin/ruff check aws_cost_analysis tests
.venv/bin/black aws_cost_analysis tests
```

## Architecture

```
aws_cost_analysis/
├── billing.py          # Time-period helpers
├── cost_analysis.py    # Cost Explorer queries + DataFrame shaping
├── cost_alerts.py      # Threshold-based change detection
├── findings.py         # Security Hub findings
├── cli.py              # Click CLI (entry: aws-costs)
├── server.py           # FastAPI server (entry: aws-cost-server)
└── mcp.py              # FastMCP server (entry: aws-cost-mcp)
```

Cost Explorer results flow through `create_cost_dataframe` → `create_cost_pivot`,
which produces a tidy DataFrame plus a formatted pivot with `+/- $` and `+/- %`
delta columns and a `Total` row.
