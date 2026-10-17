"""Outbound email for client onboarding credentials (SMTP and/or Resend API)."""
from __future__ import annotations

import logging
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_OUTBOX_DIR = Path(__file__).resolve().parent.parent.parent / "email_outbox"


def smtp_configured() -> bool:
    return bool(settings.SMTP_HOST and (settings.SMTP_FROM or settings.SMTP_USER))


def resend_configured() -> bool:
    return bool(getattr(settings, "RESEND_API_KEY", "") or "")


def email_configured() -> bool:
    return smtp_configured() or resend_configured()


def get_email_status() -> Dict[str, Any]:
    """Admin-facing status for Master Creations."""
    mode = "none"
    if resend_configured():
        mode = "resend"
    elif smtp_configured():
        mode = "smtp"
    return {
        "configured": email_configured(),
        "mode": mode,
        "smtp_host": settings.SMTP_HOST or None,
        "smtp_port": settings.SMTP_PORT if settings.SMTP_HOST else None,
        "smtp_from": (settings.SMTP_FROM or settings.SMTP_USER) or None,
        "resend_enabled": resend_configured(),
        "frontend_client_url": settings.FRONTEND_CLIENT_URL,
        "hint": (
            "Onboarding emails will be sent automatically."
            if email_configured()
            else (
                "Email is not configured. Set RESEND_API_KEY or SMTP_* in backend/.env "
                "and restart the backend. Until then, credentials are shown on success "
                "and saved under backend/email_outbox/."
            )
        ),
    }


def _write_outbox(*, to_email: str, subject: str, body: str) -> Path:
    _OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe = to_email.replace("@", "_at_").replace(".", "_")
    path = _OUTBOX_DIR / f"{stamp}_{safe}.txt"
    path.write_text(f"To: {to_email}\nSubject: {subject}\n\n{body}", encoding="utf-8")
    return path


def _build_bodies(
    *,
    client_name: str,
    business_name: str,
    to_email: str,
    one_time_password: str,
    portal_url: str,
) -> Tuple[str, str]:
    text = f"""Hello {client_name},

Your client portal account has been created for {business_name}.

Login email: {to_email}
One-time password: {one_time_password}

Portal: {portal_url}

For security, you must change this password immediately after your first login.
Do not share this one-time password with anyone.

— Kar Nipuna AI Voice CRM
"""
    html = f"""<!DOCTYPE html>
<html>
<body style="font-family:Arial,sans-serif;color:#18181b;line-height:1.5;">
  <p>Hello {client_name},</p>
  <p>Your client portal account has been created for <strong>{business_name}</strong>.</p>
  <table style="border-collapse:collapse;margin:16px 0;">
    <tr><td style="padding:6px 12px;color:#71717a;">Login email</td>
        <td style="padding:6px 12px;font-family:monospace;font-weight:bold;">{to_email}</td></tr>
    <tr><td style="padding:6px 12px;color:#71717a;">One-time password</td>
        <td style="padding:6px 12px;font-family:monospace;font-weight:bold;background:#fffbeb;">{one_time_password}</td></tr>
  </table>
  <p><a href="{portal_url}" style="display:inline-block;background:#18181b;color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;">Open Client Portal</a></p>
  <p style="font-size:12px;color:#71717a;">You must change this password after first login.</p>
  <p style="font-size:12px;color:#a1a1aa;">— Kar Nipuna AI Voice CRM</p>
</body>
</html>"""
    return text, html


def _send_via_resend(*, to_email: str, subject: str, text: str, html: str) -> Tuple[bool, str]:
    api_key = settings.RESEND_API_KEY
    from_addr = settings.SMTP_FROM or settings.RESEND_FROM or "Kar Nipuna CRM <onboarding@resend.dev>"
    try:
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "VoiceAgentCRM/1.0",
            },
            json={
                "from": from_addr,
                "to": [to_email],
                "subject": subject,
                "text": text,
                "html": html,
            },
            timeout=25.0,
        )
        if resp.status_code >= 400:
            detail = resp.text
            try:
                detail = resp.json().get("message") or detail
            except Exception:
                pass
            logger.error("[email] Resend failed %s: %s", resp.status_code, detail)
            return False, f"Resend error: {detail}"
        logger.info("[email] Resend accepted message to %s", to_email)
        return True, "Email sent via Resend"
    except Exception as exc:
        logger.exception("[email] Resend request failed")
        return False, f"Resend request failed: {exc}"


def _send_via_smtp(*, to_email: str, subject: str, text: str, html: str) -> Tuple[bool, str]:
    from_addr = settings.SMTP_FROM or settings.SMTP_USER
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_email
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")

    host = settings.SMTP_HOST
    port = int(settings.SMTP_PORT or 587)
    use_ssl = port == 465 or not settings.SMTP_USE_TLS

    try:
        if use_ssl and port == 465:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(host, port, timeout=25, context=context) as server:
                if settings.SMTP_USER and settings.SMTP_PASSWORD:
                    server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=25) as server:
                server.ehlo()
                if settings.SMTP_USE_TLS:
                    context = ssl.create_default_context()
                    server.starttls(context=context)
                    server.ehlo()
                if settings.SMTP_USER and settings.SMTP_PASSWORD:
                    server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.send_message(msg)
        logger.info("[email] SMTP sent to %s via %s:%s", to_email, host, port)
        return True, f"Email sent via SMTP ({host})"
    except Exception as exc:
        logger.exception("[email] SMTP failed to %s", to_email)
        return False, f"SMTP failed: {exc}"


def send_client_onboarding_email(
    *,
    to_email: str,
    client_name: str,
    business_name: str,
    one_time_password: str,
    login_url: Optional[str] = None,
) -> Tuple[bool, str]:
    """
    Send onboarding credentials.
    Prefer Resend API if RESEND_API_KEY is set, else SMTP.
    Always writes a local outbox copy for audit / fallback.
    """
    portal_url = login_url or settings.FRONTEND_CLIENT_URL
    subject = f"Your {business_name} Voice AI CRM portal access"
    text, html = _build_bodies(
        client_name=client_name,
        business_name=business_name,
        to_email=to_email,
        one_time_password=one_time_password,
        portal_url=portal_url,
    )

    outbox = _write_outbox(to_email=to_email, subject=subject, body=text)

    if not email_configured():
        logger.warning(
            "[email] No RESEND_API_KEY / SMTP configured. Outbox: %s | OTP for %s: %s",
            outbox,
            to_email,
            one_time_password,
        )
        return False, (
            "Email provider not configured. Set RESEND_API_KEY or SMTP_HOST/SMTP_USER/"
            f"SMTP_PASSWORD in backend/.env and restart. Outbox: {outbox.name}"
        )

    if resend_configured():
        ok, detail = _send_via_resend(to_email=to_email, subject=subject, text=text, html=html)
        if ok:
            return True, detail
        # fall through to SMTP if also configured
        if not smtp_configured():
            return False, f"{detail} (saved {outbox.name})"

    if smtp_configured():
        ok, detail = _send_via_smtp(to_email=to_email, subject=subject, text=text, html=html)
        if ok:
            return True, detail
        return False, f"{detail} (saved {outbox.name})"

    return False, f"Email send failed (saved {outbox.name})"


def send_test_email(to_email: str) -> Tuple[bool, str]:
    """Send a short connectivity test message."""
    return send_client_onboarding_email(
        to_email=to_email.strip(),
        client_name="Admin",
        business_name=settings.PROJECT_NAME,
        one_time_password="(test-only-not-a-login)",
        login_url=settings.FRONTEND_CLIENT_URL,
    )
