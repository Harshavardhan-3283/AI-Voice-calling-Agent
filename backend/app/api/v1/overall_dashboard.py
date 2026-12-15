from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_client_org_id
from app.models.models import CallSession, Organization, Project, ClientPaymentPeriod, User
from app.services.duration_utils import call_talk_seconds, format_duration_mmss
from app.services.project_service import scope_calls_to_projects
from app.services.team_service import allowed_project_ids, page_allowed_for_project

router = APIRouter()


def resolve_period_status(saved: Optional[str], periods_ago: int, bill: float = 0.0) -> str:
    """
    Strictly resolve billing period status across client and admin dashboards:
    - Current active period (periods_ago == 0): defaults to ONGOING.
    - Closed period with zero bill (bill <= 0): always PAID (No Dues).
    - Closed immediately prior period (periods_ago == 1, bill > 0): defaults to PENDING.
    - Closed older period (periods_ago >= 2, bill > 0): defaults to OVERDUE.
    Explicit overrides (PAID, PENDING, OVERDUE, or ONGOING on current period) are
    honored strictly within those lifecycle constraints.
    """
    saved_norm = (saved or "").strip().upper()
    if saved_norm == "DUE":
        saved_norm = "OVERDUE"

    if periods_ago == 0:
        if saved_norm in ("PAID", "PENDING", "OVERDUE") and (bill > 0 or saved_norm == "PAID"):
            return saved_norm
        return "ONGOING"

    if bill <= 0:
        return "PAID"

    if saved_norm in ("PAID", "PENDING", "OVERDUE"):
        return saved_norm

    return "PENDING" if periods_ago == 1 else "OVERDUE"


def _naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _call_time():
    """Same clock as the calls list: started_at, otherwise created_at."""
    return func.coalesce(CallSession.started_at, CallSession.created_at)


def _scope_calls(db: Session, query, org_id: str, active_project_id: str, allowed: Optional[List[str]]):
    if active_project_id != "ALL":
        return scope_calls_to_projects(query, db, org_id, project_id=active_project_id)
    if allowed is not None:
        return scope_calls_to_projects(query, db, org_id, project_ids=allowed)
    return query


def format_duration(seconds: int) -> str:
    return format_duration_mmss(seconds)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def account_usage_start(org: Optional[Organization], *, now: Optional[datetime] = None) -> datetime:
    """First calendar month for usage rows = subscription activation, else org created_at."""
    current = _as_utc(now) or datetime.now(timezone.utc)
    start = current
    if org is not None:
        activated = _as_utc(getattr(org, "subscription_activated_at", None))
        created = _as_utc(getattr(org, "created_at", None))
        start = activated or created or current
    return datetime(start.year, start.month, 1, 0, 0, 0, tzinfo=timezone.utc)


def iter_months_desc(end: datetime, start_floor: datetime) -> List[Tuple[datetime, datetime, str, str]]:
    """Months from end down to start_floor (inclusive), newest first. No skipped months."""
    rows: List[Tuple[datetime, datetime, str, str]] = []
    y, m = end.year, end.month
    floor = datetime(start_floor.year, start_floor.month, 1, tzinfo=timezone.utc)
    while True:
        m_start = datetime(y, m, 1, 0, 0, 0, tzinfo=timezone.utc)
        if m_start < floor:
            break
        if m == 12:
            m_end = datetime(y + 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        else:
            m_end = datetime(y, m + 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        rows.append(
            (
                m_start,
                m_end,
                m_start.strftime("%Y-%m"),
                m_start.strftime("%B %Y"),
            )
        )
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return rows


@router.get("/overall-dashboard")
def get_overall_dashboard(
    project_id: Optional[str] = Query("ALL", description="ALL or specific project ID"),
    status: Optional[str] = Query("ALL", description="ALL, PAID, PENDING, or DUE/OVERDUE"),
    view_mode: Optional[str] = Query("monthly", description="monthly or yearly"),
    db: Session = Depends(get_db),
    org_id: str = Depends(require_client_org_id),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """
    Client Portal Overall Dashboard:
    - Overall projects statistics (calculated from CallSession records)
    - Project filter (default: ALL projects)
    - Status filter (default: ALL)
    - Monthly breakdown: Month | All calls | Number | Instant | Duration | Bill | Status | Payment
    - Yearly breakdown: Year | All calls | Number | Instant | Duration | Bill | Status | Payment | Action
    """
    org = db.query(Organization).filter(Organization.id == org_id).first()
    rate = float(org.rate_per_minute or 4.50) if org else 4.50

    # 1. Fetch all projects for this organization for the project filter dropdown
    allowed = allowed_project_ids(db, current_user)
    projects_q = db.query(Project).filter(Project.organization_id == org_id)
    if allowed is not None:
        projects_q = projects_q.filter(Project.id.in_(allowed or ["__no_project_access__"]))
    projects_db = projects_q.order_by(Project.name.asc()).all()
    projects_list = [{"id": "ALL", "name": "All Projects", "is_default": False, "color": "#059669"}]
    valid_pids = set()
    for p in projects_db:
        valid_pids.add(p.id)
        projects_list.append({
            "id": p.id,
            "name": p.name,
            "is_default": bool(p.is_default),
            "color": p.color or "#059669",
            "avatar": p.avatar or "",
            "code": p.code or "",
        })

    active_project_id = project_id if (project_id and project_id in valid_pids) else "ALL"
    if project_id and project_id not in ("ALL", "", None) and project_id not in valid_pids and allowed is not None:
        raise HTTPException(status_code=403, detail="You do not have access to this project.")
    scoped_pid = None if active_project_id == "ALL" else active_project_id
    if not page_allowed_for_project(db, current_user, "overall-dashboard", scoped_pid):
        raise HTTPException(status_code=403, detail="You do not have access to Overall Dashboard.")

    # 2. Base CallSession query scoped to organization and optional project
    call_q = _scope_calls(
        db,
        db.query(CallSession).filter(CallSession.organization_id == org_id),
        org_id,
        active_project_id,
        allowed,
    )

    all_calls_list = call_q.all()

    # 3. Overall KPI Calculations
    total_calls_count = len(all_calls_list)
    number_calls_count = 0
    instant_calls_count = 0
    total_duration_sec = 0

    for c in all_calls_list:
        dur = call_talk_seconds(c)
        total_duration_sec += dur
        source = (c.call_source or "").upper()
        if source == "NUMBER_CALL" or (c.direction or "").upper() == "INBOUND":
            number_calls_count += 1
        else:
            instant_calls_count += 1

    total_calling_minutes = round(total_duration_sec / 60.0, 1)
    # Total Bill = Minutes * Rate + 18% GST
    usage_charge = round(total_calling_minutes * rate, 2)
    tax_amount = round(usage_charge * 0.18, 2)
    total_bill_amount = round(usage_charge + tax_amount, 2)

    # 4. Fetch ClientPaymentPeriod records for this organization
    payment_periods = (
        db.query(ClientPaymentPeriod)
        .filter(ClientPaymentPeriod.organization_id == org_id)
        .all()
    )
    period_status_map = {f"{p.period_mode}:{p.period_key}": (p.status or "PENDING").upper() for p in payment_periods}

    # 5. Monthly records from subscription / account start month → current (not a fake 12 months)
    now = datetime.now(timezone.utc)
    usage_start = account_usage_start(org, now=now)
    monthly_rows: List[Dict[str, Any]] = []
    all_monthly_rows: List[Dict[str, Any]] = []
    month_windows = iter_months_desc(now, usage_start)

    for i, (m_start, m_end, m_key, period_label) in enumerate(month_windows):
        m_calls_q = db.query(CallSession).filter(
            CallSession.organization_id == org_id,
            _call_time() >= _naive_utc(m_start),
            _call_time() < _naive_utc(m_end),
        )
        m_calls_q = _scope_calls(db, m_calls_q, org_id, active_project_id, allowed)

        m_calls = m_calls_q.all()
        m_total_calls = len(m_calls)
        m_number = 0
        m_instant = 0
        m_sec = 0

        for c in m_calls:
            dur = call_talk_seconds(c)
            m_sec += dur
            source = (c.call_source or "").upper()
            if source == "NUMBER_CALL" or (c.direction or "").upper() == "INBOUND":
                m_number += 1
            else:
                m_instant += 1

        m_mins = round(m_sec / 60.0, 1)
        m_usage = round(m_mins * rate, 2)
        m_bill = round(m_usage + round(m_usage * 0.18, 2), 2)

        st = resolve_period_status(period_status_map.get(f"monthly:{m_key}"), i, m_bill)

        if st == "ONGOING":
            payment_text = "Ongoing Cycle"
        elif st == "PAID":
            payment_text = "No Dues" if m_bill <= 0 else "Paid (Bank Transfer)"
        elif st == "OVERDUE":
            payment_text = "Overdue"
        else:
            payment_text = "Pending Settlement"

        row_obj = {
            "period": period_label,
            "period_key": m_key,
            "all_calls": m_total_calls,
            "number_calls": m_number,
            "instant_calls": m_instant,
            "duration_seconds": m_sec,
            "duration": format_duration(m_sec),
            "bill": m_bill,
            "status": st,
            "payment": payment_text,
        }
        all_monthly_rows.append(row_obj)

        status_filter = (status or "ALL").upper()
        if status_filter != "ALL":
            if status_filter == "PENDING" and st != "PENDING":
                continue
            elif status_filter in ("DUE", "OVERDUE") and st != "OVERDUE":
                continue
            elif status_filter == "PAID" and st != "PAID":
                continue
            elif status_filter == "ONGOING" and st != "ONGOING":
                continue

        monthly_rows.append(row_obj)

    # 6. Yearly records from account start year → current only
    yearly_rows: List[Dict[str, Any]] = []
    current_year = now.year
    start_year = usage_start.year

    for year in range(current_year, start_year - 1, -1):
        y_start = datetime(year, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        y_end = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        y_key = str(year)

        y_calls_q = db.query(CallSession).filter(
            CallSession.organization_id == org_id,
            _call_time() >= _naive_utc(y_start),
            _call_time() < _naive_utc(y_end),
        )
        y_calls_q = _scope_calls(db, y_calls_q, org_id, active_project_id, allowed)

        y_calls = y_calls_q.all()
        y_total_calls = len(y_calls)
        y_number = 0
        y_instant = 0
        y_sec = 0

        for c in y_calls:
            dur = call_talk_seconds(c)
            y_sec += dur
            source = (c.call_source or "").upper()
            if source == "NUMBER_CALL" or (c.direction or "").upper() == "INBOUND":
                y_number += 1
            else:
                y_instant += 1

        y_mins = round(y_sec / 60.0, 1)
        y_usage = round(y_mins * rate, 2)
        y_bill = round(y_usage + round(y_usage * 0.18, 2), 2)

        st = resolve_period_status(period_status_map.get(f"yearly:{y_key}"), current_year - year, y_bill)

        if st == "ONGOING":
            payment_text = "Ongoing Cycle"
        elif st == "PAID":
            payment_text = "No Dues" if y_bill <= 0 else "Settled (Annual)"
        elif st == "OVERDUE":
            payment_text = "Overdue"
        else:
            payment_text = "Pending Settlement"

        status_filter = (status or "ALL").upper()
        if status_filter != "ALL":
            if status_filter == "PENDING" and st != "PENDING":
                continue
            elif status_filter in ("DUE", "OVERDUE") and st != "OVERDUE":
                continue
            elif status_filter == "PAID" and st != "PAID":
                continue
            elif status_filter == "ONGOING" and st != "ONGOING":
                continue

        yearly_rows.append({
            "year": y_key,
            "period_key": y_key,
            "all_calls": y_total_calls,
            "number_calls": y_number,
            "instant_calls": y_instant,
            "duration_seconds": y_sec,
            "duration": format_duration(y_sec),
            "bill": y_bill,
            "status": st,
            "payment": payment_text,
            "action": "View Details",
        })

    # Calculate paid vs pending totals from ALL monthly records (before status filter)
    total_paid_inr = sum(r["bill"] for r in all_monthly_rows if r["status"] == "PAID")
    total_pending_inr = sum(r["bill"] for r in all_monthly_rows if r["status"] in ("PENDING", "DUE", "OVERDUE"))

    selected_project_obj = next((p for p in projects_list if p["id"] == active_project_id), None)

    return {
        "organization_id": org_id,
        "organization_name": org.name if org else "",
        "account_started_at": usage_start.isoformat(),
        "records_from_period": usage_start.strftime("%B %Y"),
        "selected_project_id": active_project_id,
        "selected_project_name": selected_project_obj["name"] if selected_project_obj else "All Projects",
        "selected_status": status or "ALL",
        "view_mode": view_mode or "monthly",
        "applied_rate_per_minute": rate,
        "projects": projects_list,
        "statistics": {
            "all_calls": total_calls_count,
            "number_calls": number_calls_count,
            "instant_calls": instant_calls_count,
            "total_duration_seconds": total_duration_sec,
            "total_duration": format_duration(total_duration_sec),
            "total_bill": total_bill_amount,
            "total_paid": round(total_paid_inr, 2),
            "total_pending": round(total_pending_inr, 2),
        },
        "monthly_records": monthly_rows,
        "yearly_records": yearly_rows,
    }
