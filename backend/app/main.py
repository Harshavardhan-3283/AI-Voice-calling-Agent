from contextlib import asynccontextmanager
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send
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
async def security_headers_and_rate_limit_middleware(request, call_next):
    """Apply H-01 browser security headers and M-04 global IP rate limits."""
    from app.services.rate_limiter import check_rate_limit

    path = request.url.path or "/"
    client_ip = (
        request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )

    # Global per-IP rate limit (exempt health/docs endpoints so probes never throttle)
    if not path.startswith("/health") and not os.getenv("PYTEST_CURRENT_TEST"):
        allowed, retry_after = check_rate_limit(
            "global_ip",
            client_ip,
            limit=max(1, int(getattr(settings, "GLOBAL_RATE_LIMIT_PER_MIN", 300))),
            window_seconds=60,
        )
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please slow down and try again."},
                headers={"Retry-After": str(retry_after)},
            )

    response = await call_next(request)

    # H-01: Standard browser security headers
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=()")
    response.headers.setdefault("X-XSS-Protection", "0")

    if path.startswith("/embed"):
        # Embedded forms on external client sites require iframe framing
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; frame-ancestors *; object-src 'none'; base-uri 'self'",
        )
    else:
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'",
        )

    is_https = (
        (getattr(settings, "APP_ENV", "development") or "development").lower() == "production"
        or (request.headers.get("x-forwarded-proto") or "").lower() == "https"
        or request.url.scheme == "https"
    )
    if is_https:
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )

    return response


@app.middleware("http")
async def public_lead_cors_middleware(request, call_next):
    """Allow external client websites to preflight and POST to /api/v1/public/leads without credentials."""
    if request.url.path.rstrip("/") == "/api/v1/public/leads":
        from fastapi.responses import Response

        origin = request.headers.get("origin")
        if request.method == "OPTIONS":
            headers = {
                "Access-Control-Allow-Origin": origin or "*",
                "Access-Control-Allow-Methods": "POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, Authorization, X-API-Key, X-Api-Key, Idempotency-Key, X-Idempotency-Key, X-Requested-With, Accept",
                "Vary": "Origin",
            }
            return Response(status_code=204, headers=headers)
        response = await call_next(request)
        if origin:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
        if "access-control-allow-credentials" in response.headers:
            del response.headers["access-control-allow-credentials"]
        return response
    return await call_next(request)


class _BodyTooLargeError(Exception):
    pass


class BodySizeLimitMiddleware:
    """Reject oversized HTTP request payloads before buffering into application memory."""

    def __init__(self, app_: ASGIApp) -> None:
        self.app = app_

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = (scope.get("path") or "").lower()
        default_cap = max(64 * 1024, int(getattr(settings, "MAX_REQUEST_BODY_BYTES", 2 * 1024 * 1024)))
        limit = max(default_cap, 10 * 1024 * 1024) if "bulk-import" in path else default_cap

        headers_dict = {k.lower(): v for k, v in scope.get("headers", [])}
        content_length_raw = headers_dict.get(b"content-length")
        if content_length_raw is not None:
            try:
                if int(content_length_raw.decode("ascii")) > limit:
                    resp = JSONResponse(
                        status_code=413,
                        content={"detail": f"Request payload exceeds maximum allowed size ({limit} bytes)."},
                    )
                    await resp(scope, receive, send)
                    return
            except ValueError:
                pass

        received_bytes = 0

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > limit:
                    raise _BodyTooLargeError()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLargeError:
            resp = JSONResponse(
                status_code=413,
                content={"detail": f"Request payload exceeds maximum allowed size ({limit} bytes)."},
            )
            await resp(scope, receive, send)


app.add_middleware(BodySizeLimitMiddleware)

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
