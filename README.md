# aws-cost-analysis

CLI, web, and MCP tools for analyzing AWS costs across accounts and services.
Wraps the AWS Cost Explorer API and adds month-over-month pivots, change
alerts, usage-type breakdowns, and Plotly visualizations.

## Install

```bash
pip install aws-cost-analysis          # core CLI — only boto3 + click + tabulate + python-dateutil
pip install "aws-cost-analysis[viz]"   # + plotly charts
pip install "aws-cost-analysis[server]" # + FastAPI / uvicorn web server
pip install "aws-cost-analysis[mcp]"   # + MCP server
pip install "aws-cost-analysis[all]"   # everything
```

Or run the CLI without installing:

```bash
uvx --from aws-cost-analysis aws-costs analyze-services --months 3 --table
```

For local development:

```bash
pyenv install 3.12  # if not already installed
uv sync             # builds .venv and installs the project editable
```

## AWS credentials

By default the tools use the standard boto3 credential chain. Pick a profile via
`AWS_PROFILE`, or pass `--profile` / `--region` to the CLI:

```bash
export AWS_PROFILE=my-profile
aws-costs --profile my-profile --region us-east-1 analyze-services --table
```

Library callers can inject any `boto3.Session` (see [Library usage](#library-usage)),
which is the supported way to drive a specific profile or assumed-role
credentials without mutating process-wide state.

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

## Library usage

The analysis functions are importable and return plain Python `list[dict]`
records — a tidy "raw" list and a formatted month-over-month pivot:

```python
from aws_cost_analysis.cost_analysis import analyze_service_costs

raw, pivot = analyze_service_costs(months=6)
# raw  → [{"month": "2026-04", "key": "AWS Lambda", "cost": 9.99}, ...]
# pivot → [{"Service": "AWS Lambda", "2026-04": "$9.99", ..., "+/- $": "...", "+/- %": "..."}, ...]
print(pivot)
```

Every function that talks to AWS accepts an optional `session` keyword. When
omitted, the standard boto3 credential chain is used. Pass an explicit
`boto3.Session` to target a specific profile or assumed-role credentials —
useful for multi-account tooling and tests, with no process-wide state:

```python
import boto3
from aws_cost_analysis.cost_analysis import analyze_account_costs

# A specific named profile
session = boto3.Session(profile_name="payer", region_name="us-east-1")
raw, pivot = analyze_account_costs(months=3, session=session)

# Or assumed-role credentials for a client's payer account
sts = boto3.client("sts")
creds = sts.assume_role(
    RoleArn="arn:aws:iam::123456789012:role/CostExplorerReadOnly",
    RoleSessionName="cost-analysis",
)["Credentials"]
session = boto3.Session(
    aws_access_key_id=creds["AccessKeyId"],
    aws_secret_access_key=creds["SecretAccessKey"],
    aws_session_token=creds["SessionToken"],
)
raw, pivot = analyze_account_costs(months=3, session=session)
```

`get_findings(...)` (Security Hub) and `list_services(...)` accept the same
`session` keyword.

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
which produces a tidy `list[dict]` of raw records plus a formatted pivot with
`+/- $` and `+/- %` delta columns and a `Total` row appended last.
