"""AWS Security Hub findings analysis."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import boto3
from botocore.exceptions import ClientError

if TYPE_CHECKING:
    from boto3.session import Session


@dataclass
class SecurityFinding:
    """Represents a security finding from Security Hub."""

    severity: str
    title: str
    description: str
    resource_type: str
    resource_id: str
    updated_at: datetime
    status: str
    finding_id: str

    @classmethod
    def from_api(cls, finding: dict) -> SecurityFinding:
        resources = finding.get("Resources") or []
        first = resources[0] if resources else {}
        return cls(
            severity=finding["Severity"]["Label"],
            title=finding["Title"],
            description=finding["Description"],
            resource_type=first.get("Type", "UNKNOWN"),
            resource_id=first.get("Id", "UNKNOWN"),
            updated_at=finding["UpdatedAt"],
            status=finding["Workflow"]["Status"],
            finding_id=finding["Id"],
        )


def get_findings(
    severity: list[str] | None = None,
    days: int = 30,
    status: list[str] | None = None,
    max_results: int = 100,
    *,
    session: Session | None = None,
) -> list[SecurityFinding]:
    """Get findings from Security Hub matching the given filters."""
    severity = severity or ["CRITICAL", "HIGH"]
    status = status or ["NEW", "NOTIFIED"]
    client = (session or boto3).client("securityhub")

    try:
        response = client.get_findings(
            Filters={
                "SeverityLabel": [
                    {"Value": s, "Comparison": "EQUALS"} for s in severity
                ],
                "UpdatedAt": [
                    {
                        "Start": datetime.now(UTC).isoformat(),
                        "DateRange": {"Unit": "DAYS", "Value": days},
                    }
                ],
                "WorkflowStatus": [
                    {"Value": s, "Comparison": "EQUALS"} for s in status
                ],
            },
            MaxResults=max_results,
            SortCriteria=[{"Field": "SeverityLabel", "SortOrder": "desc"}],
        )
    except ClientError as e:
        if "AccessDeniedException" in str(e):
            raise RuntimeError(
                "Access denied to Security Hub. "
                "Ensure you have securityhub:GetFindings permission."
            ) from e
        raise

    return [SecurityFinding.from_api(f) for f in response["Findings"]]


def format_finding(finding: SecurityFinding, verbose: bool = False) -> str:
    """Format a finding for human display."""
    base = (
        f"{finding.severity}: {finding.title}\n"
        f"Resource: {finding.resource_type} ({finding.resource_id})\n"
        f"Status: {finding.status}\n"
        f"Updated: {finding.updated_at.strftime('%Y-%m-%d %H:%M:%S')}"
    )
    if verbose:
        base += f"\nDescription: {finding.description}\n"
        base += f"Finding ID: {finding.finding_id}\n"
    return base
