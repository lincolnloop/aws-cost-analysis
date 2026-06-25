from unittest.mock import Mock, patch

import pandas as pd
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
                    "Metrics": {"UnblendedCost": {"Amount": "100.50", "Unit": "USD"}}
                },
                {
                    "Keys": ["Amazon S3"],
                    "Metrics": {"UnblendedCost": {"Amount": "50.25", "Unit": "USD"}}
                }
            ]
        },
        {
            "TimePeriod": {"Start": "2024-02-01", "End": "2024-03-01"},
            "Groups": [
                {
                    "Keys": ["AWS Lambda"],
                    "Metrics": {"UnblendedCost": {"Amount": "120.75", "Unit": "USD"}}
                },
                {
                    "Keys": ["Amazon S3"],
                    "Metrics": {"UnblendedCost": {"Amount": "45.25", "Unit": "USD"}}
                }
            ]
        }
    ]

@pytest.fixture
def sample_dataframe():
    return pd.DataFrame({
        'month': ['2024-01', '2024-01', '2024-02', '2024-02'],
        'key': ['AWS Lambda', 'Amazon S3', 'AWS Lambda', 'Amazon S3'],
        'cost': [100.50, 50.25, 120.75, 45.25]
    })

class TestNormalizeServiceName:
    @pytest.mark.parametrize("input_name,expected", [
        ("rds", "Amazon Relational Database Service"),
        ("ec2", "Amazon Elastic Compute Cloud - Compute"),
        ("s3", "Amazon Simple Storage Service"),
        ("lambda", "AWS Lambda"),
        ("unknown_service", "unknown_service"),
        ("RDS", "Amazon Relational Database Service"),
        ("Amazon RDS", "Amazon Relational Database Service"),
    ])
    def test_normalize_service_name(self, input_name, expected):
        assert normalize_service_name(input_name) == expected

class TestCreateCostDataframe:
    def test_create_cost_dataframe(self, sample_cost_results):
        df = create_cost_dataframe(sample_cost_results)

        assert len(df) == 4
        assert list(df.columns) == ['month', 'key', 'cost']
        assert df['month'].iloc[0] == '2024-01'
        assert df['cost'].sum() == pytest.approx(316.75)

    def test_create_cost_dataframe_empty(self):
        df = create_cost_dataframe([])
        assert len(df) == 0
        assert list(df.columns) == ['month', 'key', 'cost']

    def test_create_cost_dataframe_with_negligible_costs(self):
        results = [{
            "TimePeriod": {"Start": "2024-01-01", "End": "2024-02-01"},
            "Groups": [
                {
                    "Keys": ["AWS Lambda"],
                    "Metrics": {"UnblendedCost": {"Amount": "0.0000001", "Unit": "USD"}}
                }
            ]
        }]
        df = create_cost_dataframe(results)
        assert len(df) == 0

    def test_data_transfer_is_included(self):
        """AWS Data Transfer is no longer silently dropped."""
        results = [{
            "TimePeriod": {"Start": "2024-01-01", "End": "2024-02-01"},
            "Groups": [
                {
                    "Keys": ["AWS Data Transfer"],
                    "Metrics": {"UnblendedCost": {"Amount": "42.00", "Unit": "USD"}}
                }
            ]
        }]
        df = create_cost_dataframe(results)
        assert "AWS Data Transfer" in df["key"].values

    def test_region_prefix_preserved(self):
        """Usage-type region prefixes are preserved, not stripped/merged."""
        results = [{
            "TimePeriod": {"Start": "2024-01-01", "End": "2024-02-01"},
            "Groups": [
                {
                    "Keys": ["USW2-NodeUsage"],
                    "Metrics": {"UnblendedCost": {"Amount": "10.00", "Unit": "USD"}}
                }
            ]
        }]
        df = create_cost_dataframe(results)
        assert "USW2-NodeUsage" in df["key"].values

class TestCreateCostPivot:
    def test_create_cost_pivot(self, sample_dataframe):
        pivot_df = create_cost_pivot(sample_dataframe)

        assert 'Account' in pivot_df.columns
        assert '+/- $' in pivot_df.columns
        assert '+/- %' in pivot_df.columns
        # Two services plus a Total row
        assert len(pivot_df) == 3
        assert pivot_df.iloc[-1]['Account'] == 'Total'

    def test_create_cost_pivot_empty(self):
        empty_df = pd.DataFrame(columns=['month', 'key', 'cost'])
        pivot_df = create_cost_pivot(empty_df)
        assert 'Account' in pivot_df.columns
        assert 'No data available' in pivot_df.columns

class TestFormatting:
    @pytest.mark.parametrize("input_val,expected", [
        (100.50, "$100.50"),
        (0, "$0.00"),
        (1000.999, "$1,001.00"),
        (None, "-"),
        ("-", "-"),
    ])
    def test_format_currency(self, input_val, expected):
        assert format_currency(input_val) == expected

    @pytest.mark.parametrize("input_val,expected", [
        (10.0, "10%"),
        (0, "0%"),
        (-5.0, "-5%"),
        (None, "-"),
        ("-", "-"),
    ])
    def test_format_percent(self, input_val, expected):
        assert format_percent(input_val) == expected

class TestAWSIntegration:
    @patch('aws_cost_analysis.cost_analysis.boto3.client')
    def test_get_costs_by_dimension(self, mock_boto3_client):
        # Create mock client
        mock_ce = Mock()
        mock_boto3_client.return_value = mock_ce

        # Set up mock response
        mock_ce.get_cost_and_usage.return_value = {
            "ResultsByTime": [
                {
                    "TimePeriod": {"Start": "2024-01-01", "End": "2024-02-01"},
                    "Groups": []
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
    def test_total_row_excluded(self):
        """The synthetic Total row must not surface as a service alert."""
        from aws_cost_analysis.cost_alerts import analyze_cost_changes

        pivot = pd.DataFrame(
            [
                {"Service": "Amazon RDS", "2024-01": "$100.00", "2024-02": "$200.00",
                 "+/- $": "$100.00", "+/- %": "100%"},
                {"Service": "Total", "2024-01": "$100.00", "2024-02": "$200.00",
                 "+/- $": "$100.00", "+/- %": "100%"},
            ]
        )
        alerts = analyze_cost_changes(pivot, threshold_amount=10, threshold_percent=10)
        services = [a.service for a in alerts]
        assert "Total" not in services
        assert "Amazon RDS" in services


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
