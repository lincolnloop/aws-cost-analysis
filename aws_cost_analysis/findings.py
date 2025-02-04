"""AWS Security Hub findings analysis."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional

import boto3
from botocore.exceptions import ClientError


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
        """Create from Security Hub API response."""
        return cls(
            severity=finding["Severity"]["Label"],
            title=finding["Title"],
            description=finding["Description"],
            resource_type=finding["Resources"][0]["Type"] if finding["Resources"] else "UNKNOWN",
            resource_id=finding["Resources"][0]["Id"] if finding["Resources"] else "UNKNOWN",
            updated_at=finding["UpdatedAt"],
            status=finding["Workflow"]["Status"],
            finding_id=finding["Id"],
        )


def get_findings(
    severity: List[str] = ["CRITICAL", "HIGH"],
    days: int = 30,
    status: List[str] = ["NEW", "NOTIFIED"],
    max_results: int = 100,
) -> List[SecurityFinding]:
    """Get findings from Security Hub.
    
    Args:
        severity: List of severity levels to include
        days: Number of days of history
        status: List of workflow statuses to include
        max_results: Maximum findings to return
        
    Returns:
        List of findings matching criteria
    """
    client = boto3.client("securityhub")
    
    try:
        response = client.get_findings(
            Filters={
                "SeverityLabel": [{"Value": s, "Comparison": "EQUALS"} for s in severity],
                "UpdatedAt": [
                    {
                        "Start": datetime.now(timezone.utc).isoformat(),
                        "DateRange": {"Unit": "DAYS", "Value": days},
                    }
                ],
                "WorkflowStatus": [{"Value": s, "Comparison": "EQUALS"} for s in status],
            },
            MaxResults=max_results,
            SortCriteria=[{"Field": "SeverityLabel", "SortOrder": "desc"}],
        )
    except ClientError as e:
        if "AccessDeniedException" in str(e):
            raise RuntimeError(
                "Access denied to Security Hub. Ensure you have securityhub:GetFindings permission."
            ) from e
        raise
        
    return [
        SecurityFinding.from_api(finding)
        for finding in response["Findings"]
    ]


def format_finding(finding: SecurityFinding, verbose: bool = False) -> str:
    """Format a finding for display.
    
    Args:
        finding: Finding to format
        verbose: Whether to include full details
        
    Returns:
        Formatted finding string
    """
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