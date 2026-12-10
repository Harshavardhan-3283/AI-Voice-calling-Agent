"""Client-scoped analytics computed from CallSession / Appointment records only."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.models import Appointment, CallSession
from app.services.duration_utils import call_talk_seconds
from app.services.project_service import scope_calls_to_projects
from app.schemas.schemas import (
    AIPerformanceOut,
    AIPerformanceTimeSeriesPoint,
    DashboardMetricsOut,
)


def _shift_month(year: int, month: int, delta_months: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta_months
    return total // 12, (total % 12) + 1


def _range_bounds(
    date_range: str,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> tuple[datetime, Optional[datetime]]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if date_from:
        try:
            start = datetime.strptime(date_from[:10], "%Y-%m-%d").replace(tzinfo=None)
            end = (
                datetime.strptime(date_to[:10], "%Y-%m-%d").replace(tzinfo=None) + timedelta(days=1)
                if date_to
                else now
            )
            return start, end
        except ValueError:
            pass
    key = (date_range or "last_30_days").lower()
    if key in ("today",):
        return now.replace(hour=0, minute=0, second=0, microsecond=0), None
    if key in ("last_7_days", "7d"):
        return now - timedelta(days=7), None
    if key in ("monthly", "this_month"):
        # 6-month window for monthly bar aggregation
        y, m = _shift_month(now.year, now.month, -5)
        return datetime(y, m, 1, 0, 0, 0), None
    if key in ("last_30_days", "30d", "custom"):
        return now - timedelta(days=30), None
    return now - timedelta(days=30), None


def _range_start(date_range: str) -> Optional[datetime]:
    return _range_bounds(date_range)[0]


def _call_ts_expr():
    return func.coalesce(CallSession.started_at, CallSession.created_at)


def _naive_ts(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _outcome_bucket(outcome: Optional[str], status: Optional[str]) -> str:
    o = (outcome or "").upper()
    s = (status or "").upper()
    blob = f"{o} {s}"
    if "APPOINTMENT" in blob or "BOOKED" in blob:
        return "appointments_booked"
    if "NOT_INTERESTED" in blob or "NOT INTERESTED" in blob:
        return "not_interested"
    if "CALLBACK" in blob:
        return "callbacks_scheduled"
    if "NO_ANSWER" in blob or "NOT_ANSWERED" in blob or "MISSED" in blob:
        return "no_answer"
    if "BUSY" in blob:
        return "busy"
    if "FAIL" in blob or "ERROR" in blob:
        return "failed"
    if "QUALIFIED" in blob or "INTERESTED" in blob:
        return "qualified"
    return "answered"


def _limit_projects(query, column, project_id: Optional[str], project_ids: Optional[List[str]]):
    if project_id:
        return query.filter(column == project_id)
    if project_ids is not None:
        return query.filter(column.in_(project_ids or ["__no_project_access__"]))
    return query


def calculate_dashboard_metrics(
    db: Session,
    org_id: str,
    date_range: str = "last_30_days",
    project_id: Optional[str] = None,
    project_ids: Optional[List[str]] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    language: Optional[str] = None,
) -> DashboardMetricsOut:
    start, end = _range_bounds(date_range, date_from=date_from, date_to=date_to)
    call_ts = _call_ts_expr()
    q = db.query(CallSession).filter(CallSession.organization_id == org_id)
    q = scope_calls_to_projects(q, db, org_id, project_id, project_ids)
    if start is not None:
        q = q.filter(call_ts >= start)
    if end is not None:
        q = q.filter(call_ts < end)
    if language and language.upper() != "ALL":
        q = q.filter(CallSession.language.ilike(f"%{language.strip()}%"))
    calls = q.all()

    total_calls = len(calls)
    buckets = {
        "answered": 0,
        "no_answer": 0,
        "failed": 0,
        "busy": 0,
        "appointments_booked": 0,
        "qualified": 0,
        "callbacks_scheduled": 0,
        "not_interested": 0,
    }
    total_secs = 0
    ai_secs = 0
    cust_secs = 0

    for c in calls:
        total_secs += call_talk_seconds(c)
        ai_secs += int(getattr(c, "ai_speaking_seconds", None) or 0)
        cust_secs += int(getattr(c, "customer_speaking_seconds", None) or 0)
        b = _outcome_bucket(c.outcome, c.status)
        if b == "appointments_booked":
            buckets["appointments_booked"] += 1
            buckets["answered"] += 1
        elif b == "qualified":
            buckets["qualified"] += 1
            buckets["answered"] += 1
        elif b == "callbacks_scheduled":
            buckets["callbacks_scheduled"] += 1
            buckets["answered"] += 1
        elif b == "not_interested":
            buckets["not_interested"] += 1
            buckets["answered"] += 1
        elif b == "no_answer":
            buckets["no_answer"] += 1
        elif b == "busy":
            buckets["busy"] += 1
        elif b == "failed":
            buckets["failed"] += 1
        else:
            buckets["answered"] += 1

    # Prefer active non-cancelled appointment table count when available (same org + period)
    apt_q = db.query(func.count(Appointment.id)).filter(
        Appointment.organization_id == org_id,
        func.coalesce(Appointment.status, "UPCOMING") != "CANCELLED",
    )
    apt_q = _limit_projects(apt_q, Appointment.project_id, project_id, project_ids)
    if start is not None:
        apt_q = apt_q.filter(Appointment.created_at >= start)
    if end is not None:
        apt_q = apt_q.filter(Appointment.created_at < end)
    appointments_booked = int(apt_q.scalar() or 0)
    if appointments_booked == 0:
        appointments_booked = buckets["appointments_booked"]

    answered_calls = buckets["answered"]
    ai_handled_calls = answered_calls
    avg_dur = int(total_secs / total_calls) if total_calls else 0
    resolution = round((ai_handled_calls / total_calls) * 100, 1) if total_calls else 0.0
    booking_rate = round((appointments_booked / total_calls) * 100, 1) if total_calls else 0.0

    return DashboardMetricsOut(
        total_calls=total_calls,
        answered_calls=answered_calls,
        no_answer_calls=buckets["no_answer"],
        failed_calls=buckets["failed"],
        busy_calls=buckets["busy"],
        ai_handled_calls=ai_handled_calls,
        ai_resolution_rate=resolution,
        average_call_duration_seconds=avg_dur,
        total_conversation_minutes=int(total_secs / 60),
        ai_speaking_minutes=int(ai_secs / 60),
        customer_speaking_minutes=int(cust_secs / 60),
        qualified_leads=buckets["qualified"],
        appointments_booked=appointments_booked,
        callbacks_scheduled=buckets["callbacks_scheduled"],
        not_interested=buckets["not_interested"],
        appointment_booking_rate=booking_rate,
    )


def get_ai_performance_analytics(
    db: Session,
    org_id: str,
    date_range: str = "last_30_days",
    project_id: Optional[str] = None,
    project_ids: Optional[List[str]] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    language: Optional[str] = None,
) -> AIPerformanceOut:
    overview = calculate_dashboard_metrics(
        db,
        org_id,
        date_range,
        project_id=project_id,
        project_ids=project_ids,
        date_from=date_from,
        date_to=date_to,
        language=language,
    )

    status_distribution = {
        "ai_handled": overview.ai_handled_calls,
        "no_answer": overview.no_answer_calls,
        "busy": overview.busy_calls,
        "failed": overview.failed_calls,
        "appointments": overview.appointments_booked,
    }

    start, explicit_end = _range_bounds(date_range, date_from=date_from, date_to=date_to)
    end = explicit_end or datetime.now(timezone.utc).replace(tzinfo=None)
    call_ts = _call_ts_expr()
    calls_q = db.query(CallSession).filter(
        CallSession.organization_id == org_id,
        call_ts >= start,
        call_ts <= end,
    )
    calls_q = scope_calls_to_projects(calls_q, db, org_id, project_id, project_ids)
    if language and language.upper() != "ALL":
        calls_q = calls_q.filter(CallSession.language.ilike(f"%{language.strip()}%"))
    calls = calls_q.all()

    is_monthly = (date_range or "").lower() in ("monthly", "this_month")
    buckets: Dict[str, Dict[str, Any]] = {}
    if is_monthly:
        for delta in range(-5, 1):
            y, m = _shift_month(end.year, end.month, delta)
            key = datetime(y, m, 1).strftime("%b %Y")
            buckets[key] = {"total": 0, "handled": 0, "fail": 0, "apt": 0, "secs": 0}
    else:
        cursor = start.date()
        end_day = end.date()
        while cursor <= end_day:
            key = cursor.strftime("%b %d")
            buckets[key] = {"total": 0, "handled": 0, "fail": 0, "apt": 0, "secs": 0}
            cursor += timedelta(days=1)

    for c in calls:
        raw_dt = _naive_ts(c.started_at or c.created_at)
        if not raw_dt:
            continue
        key = raw_dt.strftime("%b %Y") if is_monthly else raw_dt.strftime("%b %d")
        if key not in buckets:
            buckets[key] = {"total": 0, "handled": 0, "fail": 0, "apt": 0, "secs": 0}
        buckets[key]["total"] += 1
        buckets[key]["secs"] += call_talk_seconds(c)
        b = _outcome_bucket(c.outcome, c.status)
        if b in ("no_answer", "failed", "busy"):
            buckets[key]["fail"] += 1
        else:
            buckets[key]["handled"] += 1
        if b == "appointments_booked":
            buckets[key]["apt"] += 1

    time_series: List[AIPerformanceTimeSeriesPoint] = []
    for key, vals in buckets.items():
        total = vals["total"]
        avg = int(vals["secs"] / total) if total else 0
        time_series.append(
            AIPerformanceTimeSeriesPoint(
                date=key,
                total_calls=total,
                ai_handled=vals["handled"],
                failed_unanswered=vals["fail"],
                appointments=vals["apt"],
                conversation_minutes=round(vals["secs"] / 60.0, 1),
                average_duration_seconds=avg,
            )
        )

    total = overview.total_calls or 0

    def pct(n: int) -> str:
        return f"{round((n / total) * 100, 1)}%" if total else "0%"

    funnel_metrics = [
        {"stage": "AI Call Initiated", "count": total, "rate": "100%" if total else "0%"},
        {"stage": "Call Answered", "count": overview.answered_calls, "rate": pct(overview.answered_calls)},
        {"stage": "AI Handled & Resolved", "count": overview.ai_handled_calls, "rate": pct(overview.ai_handled_calls)},
        {"stage": "Appointment Booked", "count": overview.appointments_booked, "rate": pct(overview.appointments_booked)},
    ]

    return AIPerformanceOut(
        overview=overview,
        status_distribution=status_distribution,
        time_series=time_series,
        funnel_metrics=funnel_metrics,
    )
