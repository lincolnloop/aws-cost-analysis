"""Tests for aws_cost_analysis.cli."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from click.testing import CliRunner

from aws_cost_analysis.cli import cli

# ---------------------------------------------------------------------------
# Shared fixtures and helpers
# ---------------------------------------------------------------------------

RAW_RECORDS = [
    {"month": "2024-01", "key": "AWS Lambda", "cost": 100.0},
    {"month": "2024-02", "key": "AWS Lambda", "cost": 120.0},
    {"month": "2024-01", "key": "Amazon S3", "cost": 50.0},
    {"month": "2024-02", "key": "Amazon S3", "cost": 45.0},
]

PIVOT_RECORDS = [
    {
        "Account": "AWS Lambda",
        "2024-01": "$100.00",
        "2024-02": "$120.00",
        "+/- $": "$20.00",
        "+/- %": "20%",
    },
    {
        "Account": "Amazon S3",
        "2024-01": "$50.00",
        "2024-02": "$45.00",
        "+/- $": "-$5.00",
        "+/- %": "-10%",
    },
    {
        "Account": "Total",
        "2024-01": "$150.00",
        "2024-02": "$165.00",
        "+/- $": "$15.00",
        "+/- %": "10%",
    },
]

SERVICE_PIVOT_RECORDS = [
    {
        "Service": "AWS Lambda",
        "2024-01": "$100.00",
        "2024-02": "$120.00",
        "+/- $": "$20.00",
        "+/- %": "20%",
    },
]


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def mock_analyze_account_costs():
    with patch("aws_cost_analysis.cli.ca.analyze_account_costs") as m:
        m.return_value = (RAW_RECORDS, PIVOT_RECORDS)
        yield m


@pytest.fixture
def mock_analyze_service_costs():
    with patch("aws_cost_analysis.cli.ca.analyze_service_costs") as m:
        m.return_value = (RAW_RECORDS, SERVICE_PIVOT_RECORDS)
        yield m


@pytest.fixture
def mock_analyze_service_usage():
    with patch("aws_cost_analysis.cli.ca.analyze_service_usage") as m:
        m.return_value = (RAW_RECORDS, PIVOT_RECORDS)
        yield m


@pytest.fixture
def mock_get_service_usage_breakdown():
    with patch("aws_cost_analysis.cli.ca.get_service_usage_breakdown") as m:
        m.return_value = (RAW_RECORDS, PIVOT_RECORDS)
        yield m


@pytest.fixture
def mock_list_services():
    with patch("aws_cost_analysis.cli.ca.list_services") as m:
        m.return_value = ["Amazon EC2", "Amazon RDS", "AWS Lambda"]
        yield m


# ---------------------------------------------------------------------------
# analyze-accounts
# ---------------------------------------------------------------------------


class TestAnalyzeAccounts:
    def test_basic_json_output(
        self, runner: CliRunner, mock_analyze_account_costs: MagicMock, tmp_path: Path
    ) -> None:
        result = runner.invoke(cli, ["--output-dir", str(tmp_path), "analyze-accounts"])
        assert result.exit_code == 0, result.output
        raw_files = list(tmp_path.rglob("*_raw.json"))
        assert raw_files, "Expected a raw JSON file"
        data = json.loads(raw_files[0].read_text())
        assert data == RAW_RECORDS

    def test_table_flag(
        self, runner: CliRunner, mock_analyze_account_costs: MagicMock, tmp_path: Path
    ) -> None:
        result = runner.invoke(
            cli, ["--output-dir", str(tmp_path), "analyze-accounts", "--table"]
        )
        assert result.exit_code == 0
        assert "Account Cost Analysis" in result.output

    def test_sheets_flag(
        self, runner: CliRunner, mock_analyze_account_costs: MagicMock, tmp_path: Path
    ) -> None:
        result = runner.invoke(
            cli, ["--output-dir", str(tmp_path), "analyze-accounts", "--sheets"]
        )
        assert result.exit_code == 0
        assert "Account" in result.output

    def test_format_csv(
        self, runner: CliRunner, mock_analyze_account_costs: MagicMock, tmp_path: Path
    ) -> None:
        result = runner.invoke(
            cli,
            ["--output-dir", str(tmp_path), "analyze-accounts", "--format", "csv"],
        )
        assert result.exit_code == 0
        csv_files = list(tmp_path.rglob("*_raw.csv"))
        assert csv_files

    def test_format_tsv(
        self, runner: CliRunner, mock_analyze_account_costs: MagicMock, tmp_path: Path
    ) -> None:
        result = runner.invoke(
            cli,
            ["--output-dir", str(tmp_path), "analyze-accounts", "--format", "tsv"],
        )
        assert result.exit_code == 0
        tsv_files = list(tmp_path.rglob("*_raw.tsv"))
        assert tsv_files


# ---------------------------------------------------------------------------
# analyze-services
# ---------------------------------------------------------------------------


class TestAnalyzeServices:
    def test_basic(
        self, runner: CliRunner, mock_analyze_service_costs: MagicMock, tmp_path: Path
    ) -> None:
        result = runner.invoke(cli, ["--output-dir", str(tmp_path), "analyze-services"])
        assert result.exit_code == 0
        json_files = list(tmp_path.rglob("*_raw.json"))
        assert json_files

    def test_table_flag(
        self, runner: CliRunner, mock_analyze_service_costs: MagicMock, tmp_path: Path
    ) -> None:
        result = runner.invoke(
            cli, ["--output-dir", str(tmp_path), "analyze-services", "--table"]
        )
        assert result.exit_code == 0
        assert "Service Cost Analysis" in result.output

    def test_months_option(
        self, runner: CliRunner, mock_analyze_service_costs: MagicMock, tmp_path: Path
    ) -> None:
        result = runner.invoke(
            cli, ["--output-dir", str(tmp_path), "analyze-services", "--months", "6"]
        )
        assert result.exit_code == 0
        mock_analyze_service_costs.assert_called_once_with(
            months=6, include_current=False, session=None
        )


# ---------------------------------------------------------------------------
# analyze-alerts
# ---------------------------------------------------------------------------


class TestAnalyzeAlerts:
    def test_no_alerts(
        self, runner: CliRunner, mock_analyze_service_costs: MagicMock, tmp_path: Path
    ) -> None:
        # Use records where cost change is below threshold
        no_change_records = [
            {"month": "2024-01", "key": "AWS Lambda", "cost": 100.0},
            {"month": "2024-02", "key": "AWS Lambda", "cost": 100.5},
        ]
        mock_analyze_service_costs.return_value = (
            no_change_records,
            SERVICE_PIVOT_RECORDS,
        )
        result = runner.invoke(
            cli,
            [
                "--output-dir",
                str(tmp_path),
                "analyze-alerts",
                "--amount",
                "10",
                "--percent",
                "10",
            ],
        )
        assert result.exit_code == 0
        assert "No significant cost changes" in result.output

    def test_with_alerts(
        self, runner: CliRunner, mock_analyze_service_costs: MagicMock, tmp_path: Path
    ) -> None:
        # RAW_RECORDS has Lambda 100->120 (20% change, $20 change) — above defaults
        mock_analyze_service_costs.return_value = (RAW_RECORDS, SERVICE_PIVOT_RECORDS)
        result = runner.invoke(
            cli, ["--output-dir", str(tmp_path), "analyze-alerts"]
        )
        assert result.exit_code == 0
        assert "significant cost changes" in result.output

    def test_aws_error_exits_cleanly(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        with patch("aws_cost_analysis.cli.ca.analyze_service_costs") as m:
            m.side_effect = ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "Denied"}},
                "GetCostAndUsage",
            )
            result = runner.invoke(
                cli, ["--output-dir", str(tmp_path), "analyze-alerts"]
            )
        assert result.exit_code != 0
        assert "AccessDeniedException" in result.output
        assert "Traceback" not in result.output


# ---------------------------------------------------------------------------
# analyze-usage
# ---------------------------------------------------------------------------


class TestAnalyzeUsage:
    def test_basic(
        self,
        runner: CliRunner,
        mock_analyze_service_usage: MagicMock,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            cli,
            ["--output-dir", str(tmp_path), "analyze-usage", "Amazon RDS"],
        )
        assert result.exit_code == 0
        mock_analyze_service_usage.assert_called_once()

    def test_table_flag(
        self,
        runner: CliRunner,
        mock_analyze_service_usage: MagicMock,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            cli,
            ["--output-dir", str(tmp_path), "analyze-usage", "Amazon RDS", "--table"],
        )
        assert result.exit_code == 0
        assert "Usage Cost Analysis" in result.output


# ---------------------------------------------------------------------------
# analyze-usage-types
# ---------------------------------------------------------------------------


class TestAnalyzeUsageTypes:
    def test_basic(
        self,
        runner: CliRunner,
        mock_get_service_usage_breakdown: MagicMock,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            cli,
            ["--output-dir", str(tmp_path), "analyze-usage-types", "EC2"],
        )
        assert result.exit_code == 0
        mock_get_service_usage_breakdown.assert_called_once()

    def test_table_flag(
        self,
        runner: CliRunner,
        mock_get_service_usage_breakdown: MagicMock,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            cli,
            [
                "--output-dir",
                str(tmp_path),
                "analyze-usage-types",
                "EC2",
                "--table",
            ],
        )
        assert result.exit_code == 0
        assert "Usage Type Cost Analysis" in result.output


# ---------------------------------------------------------------------------
# list-available-services
# ---------------------------------------------------------------------------


class TestListAvailableServices:
    def test_lists_services(
        self,
        runner: CliRunner,
        mock_list_services: MagicMock,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            cli, ["--output-dir", str(tmp_path), "list-available-services"]
        )
        assert result.exit_code == 0
        assert "Amazon EC2" in result.output
        assert "Amazon RDS" in result.output
        assert "AWS Lambda" in result.output


# ---------------------------------------------------------------------------
# AWS error handling decorator
# ---------------------------------------------------------------------------


class TestAwsErrorHandling:
    @pytest.mark.parametrize(
        "exc,match",
        [
            (
                ClientError(
                    {
                        "Error": {
                            "Code": "AccessDeniedException",
                            "Message": "Access denied",
                        }
                    },
                    "GetCostAndUsage",
                ),
                "AccessDeniedException",
            ),
            (
                NoCredentialsError(),
                "credentials",
            ),
        ],
    )
    def test_error_exits_with_clean_message(
        self, runner: CliRunner, tmp_path: Path, exc: Exception, match: str
    ) -> None:
        with patch("aws_cost_analysis.cli.ca.analyze_account_costs") as m:
            m.side_effect = exc
            result = runner.invoke(
                cli, ["--output-dir", str(tmp_path), "analyze-accounts"]
            )
        assert result.exit_code != 0
        assert match.lower() in result.output.lower()
        assert "Traceback" not in result.output

    def test_botocore_error_exits_cleanly(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        with patch("aws_cost_analysis.cli.ca.analyze_service_costs") as m:
            m.side_effect = BotoCoreError()
            result = runner.invoke(
                cli, ["--output-dir", str(tmp_path), "analyze-services"]
            )
        assert result.exit_code != 0
        assert "AWS error" in result.output
        assert "Traceback" not in result.output

    def test_list_services_error(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        with patch("aws_cost_analysis.cli.ca.list_services") as m:
            m.side_effect = ClientError(
                {"Error": {"Code": "ThrottlingException", "Message": "Rate exceeded"}},
                "GetCostAndUsage",
            )
            result = runner.invoke(
                cli, ["--output-dir", str(tmp_path), "list-available-services"]
            )
        assert result.exit_code != 0
        assert "ThrottlingException" in result.output
        assert "Traceback" not in result.output
