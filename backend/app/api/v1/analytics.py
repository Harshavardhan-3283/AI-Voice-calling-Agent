from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user, require_client_org_id
from app.models.models import User
from app.services.team_service import allowed_when_unscoped, page_allowed_for_project
from app.schemas.schemas import DashboardMetricsOut, AIPerformanceOut
from app.services.analytics_service import calculate_dashboard_metrics, get_ai_performance_analytics
from app.services.project_service import validate_project_id

router = APIRouter()


def _pid(db: Session, org_id: str, project_id: Optional[str]) -> Optional[str]:
    try:
        return validate_project_id(db, org_id, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found for this client")


@router.get("/overview", response_model=DashboardMetricsOut)
def get_dashboard_overview(
    date_range: str = Query("last_30_days", description="today, last_7_days, last_30_days, monthly, custom"),
    agent_id: str = Query("all"),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    language: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None, description="Project filter; ALL/empty = all projects"),
    organization_id: str = Query(None, description="Ignored — scoped from JWT"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """Client-scoped KPI overview. Organization always comes from the JWT."""
    pid = _pid(db, org_id, project_id)
    if not any(page_allowed_for_project(db, current_user, p, pid) for p in ("analytics", "dashboard", "overall-dashboard")):
        raise HTTPException(status_code=403, detail="You do not have permission to view analytics.")
    return calculate_dashboard_metrics(
        db, org_id, date_range,
        project_id=pid,
        project_ids=allowed_when_unscoped(db, current_user, pid),
        date_from=date_from,
        date_to=date_to,
        language=language,
    )


@router.get("/ai-performance", response_model=AIPerformanceOut)
def get_ai_performance(
    date_range: str = Query("last_30_days"),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    language: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None, description="Project filter; ALL/empty = all projects"),
    organization_id: str = Query(None, description="Ignored — scoped from JWT"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
):
    """Client-scoped AI performance analytics."""
    pid = _pid(db, org_id, project_id)
    if not any(page_allowed_for_project(db, current_user, p, pid) for p in ("analytics", "dashboard", "overall-dashboard")):
        raise HTTPException(status_code=403, detail="You do not have permission to view AI performance analytics.")
    return get_ai_performance_analytics(
        db, org_id, date_range,
        project_id=pid,
        project_ids=allowed_when_unscoped(db, current_user, pid),
        date_from=date_from,
        date_to=date_to,
        language=language,
    )
