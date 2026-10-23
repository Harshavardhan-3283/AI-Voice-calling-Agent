"""Outbound email service for client onboarding & sub-admin invitations.

Supports:
- Microsoft Office 365 / Outlook (smtp.office365.com:587 with STARTTLS)
- Standard SMTP (Port 587 STARTTLS or Port 465 SSL)
- Local outbox audit saving (backend/email_outbox/)
- Resend API fallback (if RESEND_API_KEY is configured)
"""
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
    """Return True if host and either user or from address are set."""
    return bool(settings.SMTP_HOST and (settings.SMTP_FROM or settings.SMTP_USER))


def resend_configured() -> bool:
    return bool(getattr(settings, "RESEND_API_KEY", "") or "")


def email_configured() -> bool:
    return smtp_configured() or resend_configured()


def get_email_status() -> Dict[str, Any]:
    """Admin-facing status for system configuration."""
    mode = "none"
    if smtp_configured():
        mode = "smtp"
    elif resend_configured():
        mode = "resend"

    return {
        "configured": email_configured(),
        "mode": mode,
        "smtp_host": settings.SMTP_HOST or None,
        "smtp_port": settings.SMTP_PORT if settings.SMTP_HOST else None,
        "smtp_from": (settings.SMTP_FROM or settings.SMTP_USER) or None,
        "support_email": getattr(settings, "SUPPORT_EMAIL", "support@karncy.com"),
        "resend_enabled": resend_configured(),
        "frontend_client_url": settings.FRONTEND_CLIENT_URL,
        "hint": (
            "Onboarding & sub-admin credential emails will be sent automatically via SMTP."
            if smtp_configured()
            else (
                "Email will be sent via Resend."
                if resend_configured()
                else (
                    "Email is not configured. Set SMTP_HOST (e.g. smtp.office365.com), "
                    "SMTP_USER, and SMTP_PASSWORD in backend/.env. Credentials are saved "
                    "locally under backend/email_outbox/."
                )
            )
        ),
    }


def _write_outbox(*, to_email: str, subject: str, text: str, html: Optional[str] = None) -> Path:
    """Always persist outbound email to disk for local audit, debugging and fallbacks."""
    _OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe = to_email.replace("@", "_at_").replace(".", "_")

    txt_path = _OUTBOX_DIR / f"{stamp}_{safe}.txt"
    txt_path.write_text(f"To: {to_email}\nSubject: {subject}\n\n{text}", encoding="utf-8")

    if html:
        html_path = _OUTBOX_DIR / f"{stamp}_{safe}.html"
        html_path.write_text(html, encoding="utf-8")

    return txt_path


def _build_email_bodies(
    *,
    recipient_name: str,
    to_email: str,
    password: str,
    login_url: str,
    organization_name: str,
    role_name: Optional[str] = None,
    is_client_admin: bool = False,
) -> Tuple[str, str]:
    """
    Renders professional plain text and HTML emails modeled directly on the
    Office 365 credential template (sendUserLoginTemp).
    """
    support_email = getattr(settings, "SUPPORT_EMAIL", "support@karncy.com")
    current_year = datetime.now().year
    project_name = settings.PROJECT_NAME

    # Intro phrasing based on user context
    if is_client_admin:
        account_type = "Client Super Admin"
        intro_text = (
            f"Welcome to <strong>{organization_name}</strong>! Your client portal administrator account "
            f"has been set up on the {project_name}. Use the credentials below to access your workspace:"
        )
        plain_intro = (
            f"Welcome to {organization_name}! Your client portal administrator account has been set up "
            f"on the {project_name}. Use the credentials below to access your workspace:"
        )
    else:
        role_label = role_name or "Sub-Admin"
        account_type = f"Sub-Admin ({role_label})"
        intro_text = (
            f"Welcome to <strong>{organization_name}</strong>! Your team account has been created with the "
            f"<strong>{role_label}</strong> role. Use the credentials below to access your workspace:"
        )
        plain_intro = (
            f"Welcome to {organization_name}! Your team account has been created with the {role_label} role. "
            f"Use the credentials below to access your workspace:"
        )

    # Plain text version
    text = f"""Hello {recipient_name},

{plain_intro}

--------------------------------------------------
LOGIN CREDENTIALS
--------------------------------------------------
Login Portal : {login_url}
Email (User) : {to_email}
Password     : {password}
Workspace    : {organization_name}
Role         : {role_name or ('Super Admin' if is_client_admin else 'Sub-Admin')}
--------------------------------------------------

IMPORTANT SECURITY NOTICE:
1. Change your password immediately after logging in.
2. Never share your credentials with anyone.
3. Use a strong, unique password for your account.
4. Save this email for future reference.

Sign in now: {login_url}

Questions? Email our support team at {support_email}
© {current_year} {project_name}. All rights reserved.
"""

    # HTML template with modern styling matching CRM theme
    html = f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Login Credentials</title>
    <style>
      body {{
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
        background-color: #f4f4f5;
        margin: 0;
        padding: 24px 12px;
        color: #18181b;
      }}
      .container {{
        max-width: 600px;
        margin: 0 auto;
        background: #ffffff;
        border-radius: 14px;
        overflow: hidden;
        border: 1px solid #e4e4e7;
        box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.05), 0 8px 10px -6px rgba(0, 0, 0, 0.01);
      }}
      .header {{
        background: linear-gradient(135deg, #09090b 0%, #18181b 60%, #27272a 100%);
        color: #ffffff;
        padding: 30px 28px;
        text-align: center;
      }}
      .header-title {{
        font-size: 22px;
        font-weight: 700;
        margin: 0;
        letter-spacing: -0.02em;
      }}
      .header-subtitle {{
        font-size: 13px;
        margin: 8px 0 0 0;
        color: #a1a1aa;
      }}
      .content {{
        padding: 28px 28px 32px;
        line-height: 1.6;
      }}
      .greeting {{
        font-size: 15px;
        margin-bottom: 14px;
        color: #09090b;
      }}
      .card {{
        background: #fafafa;
        border: 1px solid #e4e4e7;
        border-radius: 10px;
        padding: 14px 16px;
        margin: 10px 0;
      }}
      .card-label {{
        font-size: 10px;
        color: #71717a;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        margin-bottom: 5px;
        font-weight: 700;
      }}
      .card-value {{
        font-size: 14px;
        font-weight: 600;
        color: #09090b;
        word-break: break-all;
        font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
        background: #ffffff;
        padding: 8px 12px;
        border-radius: 6px;
        border: 1px solid #e4e4e7;
      }}
      .card-value.password {{
        background: #fffbeb;
        color: #92400e;
        border-color: #fde68a;
        font-size: 15px;
      }}
      .card-value.link {{
        color: #059669;
        font-family: inherit;
        font-size: 13px;
      }}
      .card-value.link a {{
        color: #059669;
        text-decoration: none;
        font-weight: 600;
      }}
      .card-value.link a:hover {{
        text-decoration: underline;
      }}
      .cta {{
        display: inline-block;
        margin-top: 18px;
        padding: 12px 28px;
        background: #09090b;
        color: #ffffff !important;
        text-decoration: none;
        border-radius: 8px;
        font-weight: 600;
        font-size: 13px;
        text-align: center;
      }}
      .info-section {{
        background: #f0fdf4;
        border-left: 4px solid #059669;
        padding: 14px 16px;
        margin-top: 22px;
        border-radius: 6px;
        font-size: 12px;
        color: #14532d;
      }}
      .info-section strong {{
        display: block;
        margin-bottom: 6px;
        color: #064e3b;
        font-size: 13px;
      }}
      .footer {{
        padding: 20px 28px 24px;
        font-size: 12px;
        color: #71717a;
        border-top: 1px solid #f4f4f5;
        background: #fafafa;
        text-align: center;
      }}
      .footer-link {{
        color: #059669;
        text-decoration: none;
      }}
      .badge {{
        display: inline-block;
        font-size: 11px;
        font-weight: 600;
        padding: 2px 8px;
        border-radius: 9999px;
        background: #f4f4f5;
        color: #3f3f46;
        border: 1px solid #e4e4e7;
      }}
    </style>
  </head>
  <body>
    <div class="container">
      <div class="header">
        <h1 class="header-title">🔐 Ready to Get Started!</h1>
        <p class="header-subtitle">Your login credentials are here</p>
      </div>

      <div class="content">
        <p class="greeting">Hi <strong>{recipient_name}</strong>,</p>

        <p style="font-size: 13px; color: #3f3f46; margin-top: 0;">
          {intro_text}
        </p>

        <div class="card">
          <div class="card-label">Login Link</div>
          <div class="card-value link">
            <a href="{login_url}" target="_blank">{login_url}</a>
          </div>
        </div>

        <div class="card">
          <div class="card-label">Email (Username)</div>
          <div class="card-value">{to_email}</div>
        </div>

        <div class="card">
          <div class="card-label">Temporary Password</div>
          <div class="card-value password">{password}</div>
        </div>

        <div class="card">
          <div class="card-label">Assigned Role & Workspace</div>
          <div class="card-value" style="font-family: inherit; font-size: 13px;">
            <span class="badge">{account_type}</span> &nbsp;·&nbsp; {organization_name}
          </div>
        </div>

        <div style="text-align: center; margin-top: 24px; margin-bottom: 8px;">
          <a class="cta" href="{login_url}" target="_blank">📱 Login to Your Account</a>
        </div>

        <div class="info-section">
          <strong>Important Security Notice:</strong>
          <ul style="margin: 4px 0 0 0; padding-left: 18px; line-height: 1.5;">
            <li>Change your password immediately after logging in.</li>
            <li>Never share your credentials with anyone.</li>
            <li>Use a strong, unique password for your account.</li>
            <li>Save this email for future reference.</li>
          </ul>
        </div>

        <p style="margin-top: 20px; font-size: 12px; color: #71717a;">
          If you have any questions or need assistance, please reach out to our support team.
        </p>
      </div>

      <div class="footer">
        <p style="margin: 0 0 6px 0;">
          Questions? Email us at 
          <a href="mailto:{support_email}" class="footer-link">{support_email}</a>
        </p>
        <p style="margin: 0; font-size: 11px; color: #a1a1aa;">
          &copy; {current_year} {project_name}. All rights reserved.
        </p>
      </div>
    </div>
  </body>
</html>"""

    return text, html


def _send_via_resend(*, to_email: str, subject: str, text: str, html: str) -> Tuple[bool, str]:
    """Fallback outbound delivery via Resend HTTP API."""
    api_key = settings.RESEND_API_KEY
    from_addr = settings.SMTP_FROM or settings.RESEND_FROM or "Agent CRM <onboarding@resend.dev>"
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
    """
    Standard SMTP delivery (e.g. Microsoft Office 365 on smtp.office365.com:587).
    Works with STARTTLS (Port 587) or SSL (Port 465).
    """
    # Office 365 requires the From header to match the authenticated user mailbox
    from_addr = settings.SMTP_FROM or settings.SMTP_USER
    if not from_addr:
        return False, "SMTP sender (SMTP_FROM or SMTP_USER) is not configured"

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_email
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")

    host = (settings.SMTP_HOST or "").strip()
    port = int(settings.SMTP_PORT or 587)
    use_ssl = port == 465 or not settings.SMTP_USE_TLS

    # Clean password if quotes were included in .env
    smtp_pass = settings.SMTP_PASSWORD or ""
    if smtp_pass.startswith(("'", '"')) and smtp_pass.endswith(("'", '"')):
        smtp_pass = smtp_pass[1:-1]

    try:
        if use_ssl and port == 465:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(host, port, timeout=25, context=context) as server:
                if settings.SMTP_USER and smtp_pass:
                    server.login(settings.SMTP_USER, smtp_pass)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=25) as server:
                server.ehlo()
                if settings.SMTP_USE_TLS:
                    context = ssl.create_default_context()
                    server.starttls(context=context)
                    server.ehlo()
                if settings.SMTP_USER and smtp_pass:
                    server.login(settings.SMTP_USER, smtp_pass)
                server.send_message(msg)

        logger.info("[email] SMTP sent to %s via %s:%s", to_email, host, port)
        return True, f"Email sent via SMTP ({host})"
    except Exception as exc:
        logger.exception("[email] SMTP failed to %s", to_email)
        return False, f"SMTP failed: {exc}"


def _dispatch_email(*, to_email: str, subject: str, text: str, html: str) -> Tuple[bool, str]:
    """Handles outbox write and transports with SMTP preference and Resend fallback."""
    outbox = _write_outbox(to_email=to_email, subject=subject, text=text, html=html)

    if not email_configured():
        logger.warning(
            "[email] Email is not configured. Saved outbox: %s | Recipient: %s",
            outbox.name,
            to_email,
        )
        return False, (
            f"Email provider not configured. Credentials saved locally in outbox ({outbox.name}). "
            "Configure SMTP_HOST (e.g. smtp.office365.com), SMTP_USER, and SMTP_PASSWORD in backend/.env."
        )

    # Prefer SMTP (e.g. Office 365) if configured
    if smtp_configured():
        ok, detail = _send_via_smtp(to_email=to_email, subject=subject, text=text, html=html)
        if ok:
            return True, detail
        logger.warning("[email] SMTP dispatch failed (%s); checking Resend fallback...", detail)
        if resend_configured():
            r_ok, r_detail = _send_via_resend(to_email=to_email, subject=subject, text=text, html=html)
            if r_ok:
                return True, f"{r_detail} (SMTP failed: {detail})"
        return False, f"{detail} (saved {outbox.name})"

    if resend_configured():
        ok, detail = _send_via_resend(to_email=to_email, subject=subject, text=text, html=html)
        if ok:
            return True, detail
        return False, f"{detail} (saved {outbox.name})"

    return False, f"Email send failed (saved {outbox.name})"


def send_client_onboarding_email(
    *,
    to_email: str,
    client_name: str,
    business_name: str,
    one_time_password: str,
    login_url: Optional[str] = None,
) -> Tuple[bool, str]:
    """
    Send onboarding credentials when a Client organization is onboarded by Admin.
    """
    portal_url = login_url or settings.FRONTEND_CLIENT_URL or "http://localhost:3000/login"
    subject = f"🔐 Your {business_name} Portal Login Credentials"
    text, html = _build_email_bodies(
        recipient_name=client_name,
        to_email=to_email,
        password=one_time_password,
        login_url=portal_url,
        organization_name=business_name,
        is_client_admin=True,
    )
    return _dispatch_email(to_email=to_email, subject=subject, text=text, html=html)


def send_user_onboarding_email(
    *,
    to_email: str,
    user_name: str,
    organization_name: str,
    role_name: str,
    temp_password: str,
    login_url: Optional[str] = None,
) -> Tuple[bool, str]:
    """
    Send onboarding credentials when a Client Super Admin creates a Sub-Admin user in the portal.
    """
    portal_url = login_url or settings.FRONTEND_CLIENT_URL or "http://localhost:3000/login"
    subject = f"🔐 Your {organization_name} Sub-Admin Login Credentials"
    text, html = _build_email_bodies(
        recipient_name=user_name,
        to_email=to_email,
        password=temp_password,
        login_url=portal_url,
        organization_name=organization_name,
        role_name=role_name,
        is_client_admin=False,
    )
    return _dispatch_email(to_email=to_email, subject=subject, text=text, html=html)


def send_test_email(to_email: str) -> Tuple[bool, str]:
    """Send a test connectivity email."""
    return send_user_onboarding_email(
        to_email=to_email.strip(),
        user_name="Administrator",
        organization_name=settings.PROJECT_NAME,
        role_name="System Admin",
        temp_password="DemoPass123!@",
        login_url=settings.FRONTEND_CLIENT_URL,
    )
