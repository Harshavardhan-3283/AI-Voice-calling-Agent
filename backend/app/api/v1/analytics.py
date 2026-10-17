from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import require_client_org_id
from app.schemas.schemas import DashboardMetricsOut, AIPerformanceOut
from app.services.analytics_service import calculate_dashboard_metrics, get_ai_performance_analytics

router = APIRouter()


@router.get("/overview", response_model=DashboardMetricsOut)
def get_dashboard_overview(
    date_range: str = Query("last_30_days", description="today, last_7_days, last_30_days, custom"),
    agent_id: str = Query("all"),
    organization_id: str = Query(None, description="Ignored — scoped from JWT"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """Client-scoped KPI overview. Organization always comes from the JWT."""
    return calculate_dashboard_metrics(db, org_id, date_range)


@router.get("/ai-performance", response_model=AIPerformanceOut)
def get_ai_performance(
    date_range: str = Query("last_30_days"),
    organization_id: str = Query(None, description="Ignored — scoped from JWT"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
):
    """Client-scoped AI performance analytics."""
    return get_ai_performance_analytics(db, org_id, date_range)
