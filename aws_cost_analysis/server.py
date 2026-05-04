"""FastAPI server exposing AWS cost analysis endpoints."""
from __future__ import annotations

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from . import cost_alerts
from . import cost_analysis as ca
from . import findings as sec_findings

app = FastAPI(title="AWS Cost Analysis Server")


@app.get("/accounts")
async def accounts_endpoint(
    months: int = Query(2, ge=1),
    include_current: bool = Query(False),
) -> JSONResponse:
    """Cost breakdown across AWS accounts."""
    try:
        df, pivot = ca.analyze_account_costs(months, include_current=include_current)
        return JSONResponse(
            content={
                "raw": df.to_dict(orient="records"),
                "pivot": pivot.to_dict(orient="records"),
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/services")
async def services_endpoint(
    months: int = Query(2, ge=1),
    include_current: bool = Query(False),
) -> JSONResponse:
    """Cost breakdown across AWS services."""
    try:
        df, pivot = ca.analyze_service_costs(months, include_current=include_current)
        return JSONResponse(
            content={
                "raw": df.to_dict(orient="records"),
                "pivot": pivot.to_dict(orient="records"),
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/services/{service}/usage")
async def service_usage_endpoint(
    service: str,
    months: int = Query(2, ge=1),
    include_current: bool = Query(False),
) -> JSONResponse:
    """Detailed usage cost breakdown for a single service."""
    try:
        df, pivot = ca.analyze_service_usage(
            service, months, include_current=include_current
        )
        return JSONResponse(
            content={
                "raw": df.to_dict(orient="records"),
                "pivot": pivot.to_dict(orient="records"),
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/alerts")
async def alerts_endpoint(
    amount: float = Query(10.0, ge=0),
    percent: float = Query(10.0, ge=0),
) -> JSONResponse:
    """Significant cost changes for the most recent two-month window."""
    try:
        _, pivot = ca.analyze_service_costs(months=2)
        alerts = cost_alerts.analyze_cost_changes(
            pivot, threshold_amount=amount, threshold_percent=percent
        )
        return JSONResponse(
            content=[
                {
                    "service": a.service,
                    "prev_cost": a.prev_cost,
                    "curr_cost": a.curr_cost,
                    "change_amount": a.change_amount,
                    "change_percent": a.change_percent,
                    "is_increase": a.is_increase,
                    "formatted": cost_alerts.format_alert(a),
                }
                for a in alerts
            ]
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/findings")
async def findings_endpoint(
    severity: list[str] | None = Query(None),
    days: int = Query(30, ge=1),
    max_results: int = Query(100, ge=1, le=500),
) -> JSONResponse:
    """Security Hub findings filtered by severity / age / status."""
    try:
        results = sec_findings.get_findings(
            severity=severity, days=days, max_results=max_results
        )
        return JSONResponse(
            content=[
                {
                    "severity": f.severity,
                    "title": f.title,
                    "description": f.description,
                    "resource_type": f.resource_type,
                    "resource_id": f.resource_id,
                    "updated_at": f.updated_at.isoformat()
                    if hasattr(f.updated_at, "isoformat")
                    else str(f.updated_at),
                    "status": f.status,
                    "finding_id": f.finding_id,
                }
                for f in results
            ]
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


def start_server(host: str = "0.0.0.0", port: int = 8000) -> None:
    """Start the FastAPI server."""
    uvicorn.run("aws_cost_analysis.server:app", host=host, port=port, reload=True)


if __name__ == "__main__":
    start_server()
