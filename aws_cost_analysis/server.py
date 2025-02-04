from typing import List, Dict, Any
import uvicorn
from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse

from .cost_analysis import analyze_costs
from .billing import get_billing_info
from .cost_alerts import generate_cost_alerts
from .findings import generate_findings

app = FastAPI(title="AWS Cost Analysis Server")

@app.get("/analyze-costs")
async def analyze_costs_endpoint(
    accounts: List[str] = Query(None),
    start_date: str = Query(None),
    end_date: str = Query(None)
) -> JSONResponse:
    """Endpoint for cost analysis."""
    try:
        results = analyze_costs(accounts, start_date, end_date)
        return JSONResponse(content=results)
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.get("/billing-info")
async def billing_info_endpoint(
    period: str = Query(None)
) -> JSONResponse:
    """Endpoint for billing information."""
    try:
        results = get_billing_info(period)
        return JSONResponse(content=results)
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.get("/cost-alerts")
async def cost_alerts_endpoint(
    threshold: float = Query(None)
) -> JSONResponse:
    """Endpoint for generating cost alerts."""
    try:
        results = generate_cost_alerts(threshold)
        return JSONResponse(content=results)
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.get("/findings")
async def findings_endpoint(
    min_cost: float = Query(None),
    ignore_services: List[str] = Query(None)
) -> JSONResponse:
    """Endpoint for generating cost findings."""
    try:
        results = generate_findings(min_cost, ignore_services)
        return JSONResponse(content=results)
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

def start_server(host: str = "0.0.0.0", port: int = 8000):
    """Start the FastAPI server."""
    uvicorn.run(
        "aws_cost_analysis.server:app", 
        host=host, 
        port=port, 
        reload=True
    )

if __name__ == "__main__":
    start_server()