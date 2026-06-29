from unittest.mock import Mock, patch

import pytest

from aws_cost_analysis.cost_analysis import (
    cost_explorer_client,
    create_cost_dataframe,
    create_cost_pivot,
    format_currency,
    format_percent,
    get_costs_by_dimension,
    normalize_service_name,
)


# Test data fixtures
@pytest.fixture
def sample_cost_results():
    return [
        {
            "TimePeriod": {"Start": "2024-01-01", "End": "2024-02-01"},
            "Groups": [
                {
                    "Keys": ["AWS Lambda"],
                    "Metrics": {"UnblendedCost": {"Amount": "100.50", "Unit": "USD"}},
                },
                {
                    "Keys": ["Amazon S3"],
                    "Metrics": {"UnblendedCost": {"Amount": "50.25", "Unit": "USD"}},
                },
            ],
        },
        {
            "TimePeriod": {"Start": "2024-02-01", "End": "2024-03-01"},
            "Groups": [
                {
                    "Keys": ["AWS Lambda"],
                    "Metrics": {"UnblendedCost": {"Amount": "120.75", "Unit": "USD"}},
                },
                {
                    "Keys": ["Amazon S3"],
                    "Metrics": {"UnblendedCost": {"Amount": "45.25", "Unit": "USD"}},
                },
            ],
        },
    ]


@pytest.fixture
def sample_records():
    return [
        {"month": "2024-01", "key": "AWS Lambda", "cost": 100.50},
        {"month": "2024-01", "key": "Amazon S3", "cost": 50.25},
        {"month": "2024-02", "key": "AWS Lambda", "cost": 120.75},
        {"month": "2024-02", "key": "Amazon S3", "cost": 45.25},
    ]


class TestNormalizeServiceName:
    @pytest.mark.parametrize(
        "input_name,expected",
        [
            ("rds", "Amazon Relational Database Service"),
            ("ec2", "Amazon Elastic Compute Cloud - Compute"),
            ("s3", "Amazon Simple Storage Service"),
            ("lambda", "AWS Lambda"),
            ("unknown_service", "unknown_service"),
            ("RDS", "Amazon Relational Database Service"),
            ("Amazon RDS", "Amazon Relational Database Service"),
        ],
    )
    def test_normalize_service_name(self, input_name, expected):
        assert normalize_service_name(input_name) == expected


class TestCreateCostDataframe:
    def test_create_cost_dataframe(self, sample_cost_results):
        records = create_cost_dataframe(sample_cost_results)

        assert len(records) == 4
        keys = list(records[0].keys())
        assert set(keys) == {"month", "key", "cost"}
        months = {r["month"] for r in records}
        assert "2024-01" in months
        assert sum(r["cost"] for r in records) == pytest.approx(316.75)

    def test_create_cost_dataframe_empty(self):
        records = create_cost_dataframe([])
        assert records == []

    def test_create_cost_dataframe_with_negligible_costs(self):
        results = [
            {
                "TimePeriod": {"Start": "2024-01-01", "End": "2024-02-01"},
                "Groups": [
                    {
                        "Keys": ["AWS Lambda"],
                        "Metrics": {
                            "UnblendedCost": {"Amount": "0.0000001", "Unit": "USD"}
                        },
                    }
                ],
            }
        ]
        records = create_cost_dataframe(results)
        assert len(records) == 0

    def test_data_transfer_is_included(self):
        """AWS Data Transfer is no longer silently dropped."""
        results = [
            {
                "TimePeriod": {"Start": "2024-01-01", "End": "2024-02-01"},
                "Groups": [
                    {
                        "Keys": ["AWS Data Transfer"],
                        "Metrics": {
                            "UnblendedCost": {"Amount": "42.00", "Unit": "USD"}
                        },
                    }
                ],
            }
        ]
        records = create_cost_dataframe(results)
        assert "AWS Data Transfer" in {r["key"] for r in records}

    def test_region_prefix_preserved(self):
        """Usage-type region prefixes are preserved, not stripped/merged."""
        results = [
            {
                "TimePeriod": {"Start": "2024-01-01", "End": "2024-02-01"},
                "Groups": [
                    {
                        "Keys": ["USW2-NodeUsage"],
                        "Metrics": {
                            "UnblendedCost": {"Amount": "10.00", "Unit": "USD"}
                        },
                    }
                ],
            }
        ]
        records = create_cost_dataframe(results)
        assert "USW2-NodeUsage" in {r["key"] for r in records}


class TestCreateCostPivot:
    def test_create_cost_pivot(self, sample_records):
        pivot = create_cost_pivot(sample_records)

        # All records must have an "Account" key.
        assert all("Account" in rec for rec in pivot)
        assert all("+/- $" in rec for rec in pivot)
        assert all("+/- %" in rec for rec in pivot)
        # Two services plus a Total row.
        assert len(pivot) == 3
        assert pivot[-1]["Account"] == "Total"

    def test_create_cost_pivot_empty(self):
        pivot = create_cost_pivot([])
        assert pivot == []

    def test_create_cost_pivot_single_month(self):
        """Single-month input synthesises a prev-month column with '-'."""
        records = [{"month": "2024-02", "key": "AWS Lambda", "cost": 9.99}]
        pivot = create_cost_pivot(records)
        assert len(pivot) == 2  # one service + Total
        service_row = pivot[0]
        assert service_row["Account"] == "AWS Lambda"
        assert service_row["2024-01"] == "-"
        assert service_row["2024-02"] == "$9.99"
        assert service_row["+/- $"] == "-"
        assert service_row["+/- %"] == "-"

    def test_create_cost_pivot_golden(self):
        """Verify exact formatting from the golden reference."""
        records = [
            {"month": "2026-04", "key": "135549385118", "cost": 420.55},
            {"month": "2026-05", "key": "135549385118", "cost": 475.37},
            {"month": "2026-04", "key": "other", "cost": 242.12},
            {"month": "2026-05", "key": "other", "cost": 279.81},
        ]
        pivot = create_cost_pivot(records)
        # Find the 135549385118 row.
        row = next(r for r in pivot if r["Account"] == "135549385118")
        assert row["2026-04"] == "$420.55"
        assert row["2026-05"] == "$475.37"
        assert row["+/- $"] == "$54.82"
        assert row["+/- %"] == "13%"
        # Total row.
        total = pivot[-1]
        assert total["Account"] == "Total"
        assert total["2026-04"] == "$662.67"
        assert total["2026-05"] == "$755.18"
        assert total["+/- $"] == "$92.51"
        assert total["+/- %"] == "14%"


class TestFormatting:
    @pytest.mark.parametrize(
        "input_val,expected",
        [
            (100.50, "$100.50"),
            (0, "$0.00"),
            (1000.999, "$1,001.00"),
            (None, "-"),
            ("-", "-"),
        ],
    )
    def test_format_currency(self, input_val, expected):
        assert format_currency(input_val) == expected

    @pytest.mark.parametrize(
        "input_val,expected",
        [
            (10.0, "10%"),
            (0, "0%"),
            (-5.0, "-5%"),
            (None, "-"),
            ("-", "-"),
        ],
    )
    def test_format_percent(self, input_val, expected):
        assert format_percent(input_val) == expected


class TestAWSIntegration:
    @patch("aws_cost_analysis.cost_analysis.boto3.client")
    def test_get_costs_by_dimension(self, mock_boto3_client):
        # Create mock client
        mock_ce = Mock()
        mock_boto3_client.return_value = mock_ce

        # Set up mock response
        mock_ce.get_cost_and_usage.return_value = {
            "ResultsByTime": [
                {
                    "TimePeriod": {"Start": "2024-01-01", "End": "2024-02-01"},
                    "Groups": [],
                }
            ]
        }

        # Call the function under test
        get_costs_by_dimension(dimension="SERVICE", months=1)

        # Verify the call
        mock_ce.get_cost_and_usage.assert_called_once()

        # Additional assertions for the call parameters
        call_args = mock_ce.get_cost_and_usage.call_args[1]
        assert call_args["Granularity"] == "MONTHLY"
        assert call_args["Metrics"] == ["UnblendedCost"]
        assert "GroupBy" in call_args
        assert len(call_args["GroupBy"]) == 1
        assert call_args["GroupBy"][0]["Type"] == "DIMENSION"
        assert call_args["GroupBy"][0]["Key"] == "SERVICE"


class TestSessionInjection:
    @patch("aws_cost_analysis.cost_analysis.boto3.client")
    def test_default_uses_module_level_boto3(self, mock_boto3_client):
        """With no session, the ambient boto3.client builds the CE client."""
        cost_explorer_client()
        mock_boto3_client.assert_called_once_with("ce", region_name="us-east-1")

    @patch("aws_cost_analysis.cost_analysis.boto3.client")
    def test_injected_session_is_used(self, mock_boto3_client):
        """An explicit session builds clients off the session, not ambient boto3."""
        session = Mock()
        cost_explorer_client(session)
        session.client.assert_called_once_with("ce", region_name="us-east-1")
        mock_boto3_client.assert_not_called()

    def test_session_threads_through_to_query(self):
        """A session passed to a high-level query reaches the CE client call."""
        session = Mock()
        session.client.return_value.get_cost_and_usage.return_value = {
            "ResultsByTime": []
        }
        get_costs_by_dimension(dimension="SERVICE", months=1, session=session)
        session.client.assert_called_once_with("ce", region_name="us-east-1")


class TestCostAlerts:
    def test_alert_on_raw_records(self):
        """analyze_cost_changes works on raw numeric records."""
        from aws_cost_analysis.cost_alerts import analyze_cost_changes

        records = [
            {"month": "2024-01", "key": "Amazon RDS", "cost": 100.0},
            {"month": "2024-02", "key": "Amazon RDS", "cost": 200.0},
        ]
        alerts = analyze_cost_changes(
            records, threshold_amount=10, threshold_percent=10
        )
        assert len(alerts) == 1
        assert alerts[0].service == "Amazon RDS"
        assert alerts[0].prev_cost == 100.0
        assert alerts[0].curr_cost == 200.0
        assert alerts[0].change_amount == pytest.approx(100.0)
        assert alerts[0].change_percent == pytest.approx(100.0)

    def test_below_threshold_not_alerted(self):
        """Records below both thresholds produce no alerts."""
        from aws_cost_analysis.cost_alerts import analyze_cost_changes

        records = [
            {"month": "2024-01", "key": "Amazon S3", "cost": 5.0},
            {"month": "2024-02", "key": "Amazon S3", "cost": 5.50},
        ]
        alerts = analyze_cost_changes(
            records, threshold_amount=10, threshold_percent=10
        )
        assert alerts == []

    def test_single_month_key_skipped(self):
        """A key with only one month present is skipped."""
        from aws_cost_analysis.cost_alerts import analyze_cost_changes

        records = [
            {"month": "2024-01", "key": "AWS Lambda", "cost": 500.0},
        ]
        alerts = analyze_cost_changes(records, threshold_amount=1, threshold_percent=1)
        assert alerts == []

    def test_sorted_by_change_amount_descending(self):
        """Alerts are sorted by absolute change descending."""
        from aws_cost_analysis.cost_alerts import analyze_cost_changes

        records = [
            {"month": "2024-01", "key": "A", "cost": 100.0},
            {"month": "2024-02", "key": "A", "cost": 150.0},
            {"month": "2024-01", "key": "B", "cost": 100.0},
            {"month": "2024-02", "key": "B", "cost": 300.0},
        ]
        alerts = analyze_cost_changes(
            records, threshold_amount=10, threshold_percent=10
        )
        assert alerts[0].service == "B"
        assert alerts[1].service == "A"


class TestFindings:
    @patch("aws_cost_analysis.findings.boto3.client")
    def test_date_filter_uses_daterange_only(self, mock_boto3_client):
        """UpdatedAt must use DateRange alone — never DateRange plus Start."""
        from aws_cost_analysis.findings import get_findings

        mock_client = Mock()
        mock_boto3_client.return_value = mock_client
        mock_client.get_findings.return_value = {"Findings": []}

        get_findings(days=14)

        updated_at = mock_client.get_findings.call_args[1]["Filters"]["UpdatedAt"][0]
        assert updated_at == {"DateRange": {"Unit": "DAYS", "Value": 14}}
        assert "Start" not in updated_at
