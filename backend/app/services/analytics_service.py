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


def _range_start(date_range: str) -> Optional[datetime]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    key = (date_range or "last_30_days").lower()
    if key in ("today",):
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if key in ("last_7_days", "7d"):
        return now - timedelta(days=7)
    if key in ("monthly", "this_month"):
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if key in ("last_30_days", "30d", "custom"):
        return now - timedelta(days=30)
    return now - timedelta(days=30)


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
) -> DashboardMetricsOut:
    start = _range_start(date_range)
    q = db.query(CallSession).filter(CallSession.organization_id == org_id)
    q = scope_calls_to_projects(q, db, org_id, project_id, project_ids)
    if start is not None:
        q = q.filter(CallSession.started_at >= start)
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

    # Prefer appointment table count when available (same org + period)
    apt_q = db.query(func.count(Appointment.id)).filter(Appointment.organization_id == org_id)
    apt_q = _limit_projects(apt_q, Appointment.project_id, project_id, project_ids)
    if start is not None:
        apt_q = apt_q.filter(Appointment.created_at >= start)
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
) -> AIPerformanceOut:
    overview = calculate_dashboard_metrics(
        db, org_id, date_range, project_id=project_id, project_ids=project_ids
    )

    status_distribution = {
        "ai_handled": overview.ai_handled_calls,
        "no_answer": overview.no_answer_calls,
        "busy": overview.busy_calls,
        "failed": overview.failed_calls,
        "appointments": overview.appointments_booked,
    }

    start = _range_start(date_range) or (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=14))
    end = datetime.now(timezone.utc).replace(tzinfo=None)
    calls_q = db.query(CallSession).filter(
        CallSession.organization_id == org_id,
        CallSession.started_at >= start,
        CallSession.started_at <= end,
    )
    calls_q = scope_calls_to_projects(calls_q, db, org_id, project_id, project_ids)
    calls = calls_q.all()

    # Bucket by calendar day
    by_day: Dict[str, Dict[str, Any]] = {}
    cursor = start.date()
    end_day = end.date()
    while cursor <= end_day:
        key = cursor.strftime("%b %d")
        by_day[key] = {
            "total": 0,
            "handled": 0,
            "fail": 0,
            "apt": 0,
            "secs": 0,
        }
        cursor += timedelta(days=1)

    for c in calls:
        if not c.started_at:
            continue
        key = c.started_at.strftime("%b %d")
        if key not in by_day:
            by_day[key] = {"total": 0, "handled": 0, "fail": 0, "apt": 0, "secs": 0}
        by_day[key]["total"] += 1
        by_day[key]["secs"] += call_talk_seconds(c)
        b = _outcome_bucket(c.outcome, c.status)
        if b in ("no_answer", "failed", "busy"):
            by_day[key]["fail"] += 1
        else:
            by_day[key]["handled"] += 1
        if b == "appointments_booked":
            by_day[key]["apt"] += 1

    time_series: List[AIPerformanceTimeSeriesPoint] = []
    for key, vals in by_day.items():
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
