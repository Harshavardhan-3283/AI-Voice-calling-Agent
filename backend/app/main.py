import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.core.config import settings
from app.core.database import Base, engine
from app.api.v1 import (
    analytics, calls, leads, agent,
    settings as settings_routes, storage,
    applications, company, auth,
    follow_up, projects, team, overall_dashboard,
    api_keys, public_leads, voice_events,
)
from app.api import websocket

def _cors_origins() -> list:
    raw = (settings.CORS_ORIGINS or "").strip()
    origins = [o.strip() for o in raw.split(",") if o.strip()]
    for extra in (settings.FRONTEND_CLIENT_URL, settings.FRONTEND_ADMIN_URL):
        if extra and extra not in origins:
            origins.append(extra)
    # Always allow local Vite portals (any common port)
    for o in (
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
        "http://localhost:5000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
        "http://127.0.0.1:3002",
        "http://127.0.0.1:5000",
    ):
        if o not in origins:
            origins.append(o)
    return origins


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema only — never seed/purge or delete client data on start or reload.
    from app.core.schema_migrate import ensure_all_schema
    from app.services.admin_bootstrap import ensure_admin_passwords
    from app.services.call_queue_service import start_call_queue_worker, stop_call_queue_worker
    import app.models  # noqa: F401 — register all SQLAlchemy models for create_all
    from app.core.config import check_startup_settings

    check_startup_settings()  # APP_ENV=production refuses unsafe secrets
    Base.metadata.create_all(bind=engine)
    ensure_all_schema()
    ensure_admin_passwords()
    if settings.CALL_QUEUE_WORKER_ENABLED:
        start_call_queue_worker()
    yield
    stop_call_queue_worker()

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Enterprise SaaS CRM Portal for Telugu AI Voice Calling Agent & Conversation Intelligence Platform",
    lifespan=lifespan
)

# CORS — explicit origins + localhost regex so Vite --host / alternate ports still work
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization", "Content-Type", "X-API-Key", "X-Api-Key",
        "X-Telephony-Signature", "Idempotency-Key", "X-Idempotency-Key",
        "X-Voice-Event-Id", "X-Voice-Timestamp", "X-Voice-Signature",
        "X-Requested-With", "Accept",
    ],
)


@app.middleware("http")
async def public_lead_cors_middleware(request, call_next):
    """Allow external client websites to preflight and POST to /api/v1/public/leads; per-key origin checks still run."""
    if request.url.path.rstrip("/") == "/api/v1/public/leads":
        from fastapi.responses import Response

        origin = request.headers.get("origin")
        if request.method == "OPTIONS":
            headers = {
                "Access-Control-Allow-Origin": origin or "*",
                "Access-Control-Allow-Methods": "POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, Authorization, X-API-Key, X-Api-Key, Idempotency-Key, X-Idempotency-Key, X-Requested-With, Accept",
                "Access-Control-Allow-Credentials": "true",
                "Vary": "Origin",
            }
            return Response(status_code=204, headers=headers)
        response = await call_next(request)
        if origin:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Vary"] = "Origin"
        return response
    return await call_next(request)

# API Routers (Phase 1 scope only)
app.include_router(auth.router, prefix="/api/v1/auth", tags=["Auth"])
app.include_router(company.router, prefix="/api/v1/company", tags=["Company Admin"])
app.include_router(api_keys.router, prefix="/api/v1", tags=["API Keys"])
app.include_router(public_leads.router, prefix="/api/v1", tags=["Public Lead Intake"])
app.include_router(voice_events.router, prefix="/api/v1", tags=["Voice Platform Integration"])
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["Analytics"])
app.include_router(overall_dashboard.router, prefix="/api/v1/analytics", tags=["Overall Dashboard"])
app.include_router(calls.router, prefix="/api/v1/calls", tags=["Calls"])
app.include_router(applications.router, prefix="/api/v1/applications", tags=["Applications"])
app.include_router(leads.router, prefix="/api/v1/leads", tags=["Leads"])
app.include_router(agent.router, prefix="/api/v1/agent", tags=["Agent"])
app.include_router(settings_routes.router, prefix="/api/v1/settings", tags=["Settings"])
app.include_router(projects.router, prefix="/api/v1/projects", tags=["Projects"])
app.include_router(team.router, prefix="/api/v1/team", tags=["Client Team"])
app.include_router(follow_up.router, prefix="/api/v1/follow-up", tags=["Post-Call Follow-up"])
# Signed recording URLs from the calls API are served here. A forged token is rejected with 403.
app.include_router(storage.router, prefix="/api/v1/storage", tags=["Storage"])

# WebSocket router
app.include_router(websocket.router, tags=["WebSocket"])

# Static embed scripts
_embed_dir = os.path.join(os.path.dirname(__file__), "static", "embed")
if os.path.exists(_embed_dir):
    app.mount("/embed", StaticFiles(directory=_embed_dir), name="embed")

@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "Voice AI CRM Portal", "version": settings.VERSION}


@app.get("/health/database")
def health_database():
    """Sanitized DB identity for ops (no credentials, no customer data)."""
    from app.core.database import sanitized_database_identity

    identity = sanitized_database_identity()
    ok = identity.get("probe_error") is None
    return {
        "status": "ok" if ok else "error",
        "database": identity,
    }
