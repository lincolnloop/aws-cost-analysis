"""Tests for aws_cost_analysis.findings."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import Mock, patch

import pytest
from botocore.exceptions import ClientError

from aws_cost_analysis.findings import SecurityFinding, format_finding, get_findings

SAMPLE_FINDING = {
    "Id": "arn:aws:securityhub:us-east-1:123456789012:finding/abc123",
    "Title": "S3 bucket has public read access",
    "Description": "The S3 bucket grants public read access.",
    "Severity": {"Label": "HIGH"},
    "Workflow": {"Status": "NEW"},
    "UpdatedAt": datetime(2026, 1, 15, 10, 30, 0),
    "Resources": [
        {
            "Type": "AwsS3Bucket",
            "Id": "arn:aws:s3:::my-bucket",
        }
    ],
}


class TestSecurityFindingFromApi:
    def test_basic_fields(self):
        finding = SecurityFinding.from_api(SAMPLE_FINDING)
        assert finding.severity == "HIGH"
        assert finding.title == "S3 bucket has public read access"
        assert finding.description == "The S3 bucket grants public read access."
        assert finding.resource_type == "AwsS3Bucket"
        assert finding.resource_id == "arn:aws:s3:::my-bucket"
        assert finding.status == "NEW"
        assert (
            finding.finding_id
            == "arn:aws:securityhub:us-east-1:123456789012:finding/abc123"
        )

    def test_missing_resources_uses_unknown(self):
        raw = dict(SAMPLE_FINDING)
        raw["Resources"] = []
        finding = SecurityFinding.from_api(raw)
        assert finding.resource_type == "UNKNOWN"
        assert finding.resource_id == "UNKNOWN"

    def test_null_resources_key(self):
        raw = dict(SAMPLE_FINDING)
        raw["Resources"] = None  # type: ignore[assignment]
        finding = SecurityFinding.from_api(raw)
        assert finding.resource_type == "UNKNOWN"


class TestFormatFinding:
    @pytest.fixture
    def finding(self) -> SecurityFinding:
        return SecurityFinding.from_api(SAMPLE_FINDING)

    def test_non_verbose(self, finding: SecurityFinding) -> None:
        text = format_finding(finding, verbose=False)
        assert "HIGH" in text
        assert "S3 bucket has public read access" in text
        assert "AwsS3Bucket" in text
        assert "NEW" in text
        assert "Description" not in text
        assert "Finding ID" not in text

    def test_verbose(self, finding: SecurityFinding) -> None:
        text = format_finding(finding, verbose=True)
        assert "Description" in text
        assert "The S3 bucket grants public read access." in text
        assert "Finding ID" in text
        assert "abc123" in text


class TestGetFindings:
    def _make_client_error(self, code: str) -> ClientError:
        return ClientError(
            {"Error": {"Code": code, "Message": f"{code} error"}},
            "GetFindings",
        )

    @patch("aws_cost_analysis.findings.boto3")
    def test_date_filter_uses_daterange_only(self, mock_boto3: Mock) -> None:
        """UpdatedAt must use DateRange alone — never DateRange plus Start."""
        mock_client = Mock()
        mock_boto3.client.return_value = mock_client
        mock_client.get_findings.return_value = {"Findings": []}

        get_findings(days=14)

        filters = mock_client.get_findings.call_args[1]["Filters"]
        updated_at = filters["UpdatedAt"][0]
        assert updated_at == {"DateRange": {"Unit": "DAYS", "Value": 14}}
        assert "Start" not in updated_at

    @patch("aws_cost_analysis.findings.boto3")
    def test_returns_list_of_security_findings(self, mock_boto3: Mock) -> None:
        mock_client = Mock()
        mock_boto3.client.return_value = mock_client
        mock_client.get_findings.return_value = {"Findings": [SAMPLE_FINDING]}

        results = get_findings()

        assert len(results) == 1
        assert isinstance(results[0], SecurityFinding)
        assert results[0].severity == "HIGH"

    @patch("aws_cost_analysis.findings.boto3")
    def test_access_denied_raises_runtime_error(self, mock_boto3: Mock) -> None:
        mock_client = Mock()
        mock_boto3.client.return_value = mock_client
        mock_client.get_findings.side_effect = self._make_client_error(
            "AccessDeniedException"
        )

        with pytest.raises(RuntimeError, match="Access denied to Security Hub"):
            get_findings()

    @patch("aws_cost_analysis.findings.boto3")
    def test_other_client_error_propagates(self, mock_boto3: Mock) -> None:
        mock_client = Mock()
        mock_boto3.client.return_value = mock_client
        mock_client.get_findings.side_effect = self._make_client_error(
            "ThrottlingException"
        )

        with pytest.raises(ClientError):
            get_findings()

    @patch("aws_cost_analysis.findings.boto3")
    def test_custom_severity_and_status(self, mock_boto3: Mock) -> None:
        mock_client = Mock()
        mock_boto3.client.return_value = mock_client
        mock_client.get_findings.return_value = {"Findings": []}

        get_findings(severity=["CRITICAL"], status=["RESOLVED"], days=7)

        filters = mock_client.get_findings.call_args[1]["Filters"]
        severity_vals = [f["Value"] for f in filters["SeverityLabel"]]
        assert severity_vals == ["CRITICAL"]
        status_vals = [f["Value"] for f in filters["WorkflowStatus"]]
        assert status_vals == ["RESOLVED"]
