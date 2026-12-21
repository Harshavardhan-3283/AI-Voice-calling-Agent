"""Outbound email service for client onboarding & sub-admin invitations.

Supports:
- Microsoft Office 365 / Outlook (smtp.office365.com:587 with STARTTLS)
- Standard SMTP (Port 587 STARTTLS or Port 465 SSL)
- Local outbox audit saving (backend/email_outbox/)
- Resend API fallback (if RESEND_API_KEY is configured)
"""
from __future__ import annotations

import html as html_lib
import logging
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

PLATFORM_NAME = "Go Calling"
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
    Renders professional plain-text and HTML onboarding emails for Go Calling.
    Uses light-surface-first inline styling so dark-mode email clients invert
    contrast cleanly without producing dark text on a dark header.
    """
    support_email = getattr(settings, "SUPPORT_EMAIL", "support@karncy.com")
    current_year = datetime.now().year
    platform_name = PLATFORM_NAME
    safe_org = (organization_name or "").strip() or "Your Workspace"
    safe_recipient = (recipient_name or "").strip() or "there"
    role_label = (role_name or "").strip() or ("Client Super Admin" if is_client_admin else "Sub-Admin")

    esc_platform = html_lib.escape(platform_name, quote=True)
    esc_recipient = html_lib.escape(safe_recipient, quote=True)
    esc_org = html_lib.escape(safe_org, quote=True)
    esc_email = html_lib.escape((to_email or "").strip(), quote=True)
    esc_password = html_lib.escape(password or "", quote=True)
    esc_login_url = html_lib.escape((login_url or "").strip(), quote=True)
    esc_role = html_lib.escape(role_label, quote=True)
    esc_support = html_lib.escape((support_email or "").strip(), quote=True)

    if is_client_admin:
        header_eyebrow = "Client Admin Account"
        header_title = f"Welcome to {platform_name}"
        header_subtitle = f"Your administrator workspace for {safe_org} is ready"
        intro_html = (
            f"Welcome to <strong>{esc_platform}</strong>. Your Client Super Admin account for "
            f"<strong>{esc_org}</strong> has been provisioned. Use the credentials below to "
            f"sign in and access your workspace."
        )
        plain_intro = (
            f"Welcome to {platform_name}. Your Client Super Admin account for {safe_org} "
            f"has been provisioned. Use the credentials below to sign in and access your workspace."
        )
    else:
        header_eyebrow = "Team Account Invitation"
        header_title = f"Welcome to {platform_name}"
        header_subtitle = f"You have been added to {safe_org}"
        intro_html = (
            f"Welcome to <strong>{esc_platform}</strong>. Your team account for workspace "
            f"<strong>{esc_org}</strong> has been created with the <strong>{esc_role}</strong> "
            f"role. Use the credentials below to sign in."
        )
        plain_intro = (
            f"Welcome to {platform_name}. Your team account for workspace {safe_org} "
            f"has been created with the {role_label} role. Use the credentials below to sign in."
        )

    esc_eyebrow = html_lib.escape(header_eyebrow, quote=True)
    esc_title = html_lib.escape(header_title, quote=True)
    esc_subtitle = html_lib.escape(header_subtitle, quote=True)

    # Plain text version
    text = f"""Hello {safe_recipient},

{plain_intro}

--------------------------------------------------
ACCOUNT CREDENTIALS
--------------------------------------------------
Platform     : {platform_name}
Workspace    : {safe_org}
Role         : {role_label}
Login Portal : {login_url}
Email (User) : {to_email}
Password     : {password}
--------------------------------------------------

SECURITY RECOMMENDATIONS:
1. Change your temporary password immediately after your first sign-in.
2. Never share your login credentials with anyone.
3. Use a strong, unique password for your account.

Sign in now: {login_url}

Need help? Contact support at {support_email}
© {current_year} {platform_name}. All rights reserved.
"""

    # Clean, responsive, dark-mode-safe corporate HTML template
    html = f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta name="color-scheme" content="light dark" />
    <meta name="supported-color-schemes" content="light dark" />
    <title>{esc_title} - Account Credentials</title>
    <style>
      body {{
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
        background-color: #f4f4f5;
        margin: 0;
        padding: 28px 12px;
        color: #18181b;
      }}
      .container {{
        max-width: 580px;
        margin: 0 auto;
        background-color: #ffffff;
        border-radius: 14px;
        overflow: hidden;
        border: 1px solid #e4e4e7;
      }}
      .cta:hover {{
        background-color: #047857 !important;
      }}
    </style>
  </head>
  <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f4f4f5; margin: 0; padding: 28px 12px; color: #18181b;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width: 580px; margin: 0 auto; background-color: #ffffff; border-radius: 14px; border: 1px solid #e4e4e7; overflow: hidden;">
      <!-- Top Emerald Accent Bar -->
      <tr>
        <td style="height: 4px; background-color: #059669; font-size: 0; line-height: 0;">&nbsp;</td>
      </tr>

      <!-- Header (Light surface for clean rendering in both Light & Dark Mode) -->
      <tr>
        <td style="padding: 28px 28px 20px 28px; border-bottom: 1px solid #f4f4f5; background-color: #ffffff;">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
            <tr>
              <td style="font-size: 16px; font-weight: 700; letter-spacing: -0.02em; color: #09090b;">
                {esc_platform}
              </td>
              <td align="right">
                <span style="display: inline-block; padding: 3px 10px; border-radius: 9999px; background-color: #ecfdf5; border: 1px solid #a7f3d0; color: #065f46; font-size: 11px; font-weight: 600; letter-spacing: 0.02em;">
                  {esc_eyebrow}
                </span>
              </td>
            </tr>
          </table>
          <h1 style="margin: 18px 0 6px 0; font-size: 22px; font-weight: 700; letter-spacing: -0.02em; color: #09090b; line-height: 1.25;">
            {esc_title}
          </h1>
          <p style="margin: 0; font-size: 14px; color: #52525b; line-height: 1.5;">
            {esc_subtitle}
          </p>
        </td>
      </tr>

      <!-- Main Body -->
      <tr>
        <td style="padding: 24px 28px 28px 28px; background-color: #ffffff;">
          <p style="margin: 0 0 12px 0; font-size: 15px; color: #09090b; line-height: 1.5;">
            Hello <strong>{esc_recipient}</strong>,
          </p>
          <p style="margin: 0 0 22px 0; font-size: 14px; color: #3f3f46; line-height: 1.6;">
            {intro_html}
          </p>

          <!-- Credentials Card -->
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color: #fafafa; border: 1px solid #e4e4e7; border-radius: 10px;">
            <tr>
              <td style="padding: 14px 16px; border-bottom: 1px solid #e4e4e7;">
                <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #71717a; margin-bottom: 4px;">
                  Workspace &amp; Role
                </div>
                <div style="font-size: 14px; font-weight: 600; color: #09090b;">
                  {esc_org} &middot; <span style="color: #059669;">{esc_role}</span>
                </div>
              </td>
            </tr>
            <tr>
              <td style="padding: 14px 16px; border-bottom: 1px solid #e4e4e7;">
                <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #71717a; margin-bottom: 4px;">
                  Portal URL
                </div>
                <div style="font-size: 13px; font-weight: 600; word-break: break-all;">
                  <a href="{esc_login_url}" target="_blank" style="color: #059669; text-decoration: none;">{esc_login_url}</a>
                </div>
              </td>
            </tr>
            <tr>
              <td style="padding: 14px 16px; border-bottom: 1px solid #e4e4e7;">
                <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #71717a; margin-bottom: 4px;">
                  Email (Username)
                </div>
                <div style="font-size: 14px; font-weight: 600; color: #09090b; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; word-break: break-all;">
                  {esc_email}
                </div>
              </td>
            </tr>
            <tr>
              <td style="padding: 14px 16px;">
                <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #71717a; margin-bottom: 6px;">
                  Temporary Password
                </div>
                <div style="display: inline-block; background-color: #fffbeb; border: 1px solid #fde68a; border-radius: 6px; padding: 6px 12px; font-size: 15px; font-weight: 700; color: #92400e; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; letter-spacing: 0.02em; word-break: break-all;">
                  {esc_password}
                </div>
              </td>
            </tr>
          </table>

          <!-- Primary CTA -->
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin: 24px 0 22px 0;">
            <tr>
              <td align="center">
                <a class="cta" href="{esc_login_url}" target="_blank" style="display: inline-block; padding: 12px 28px; background-color: #059669; color: #ffffff; text-decoration: none; border-radius: 8px; font-weight: 600; font-size: 14px; letter-spacing: 0.01em;">
                  Sign in to {esc_platform}
                </a>
              </td>
            </tr>
          </table>

          <!-- Security Notice -->
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color: #f8fafc; border-left: 3px solid #059669; border-radius: 6px;">
            <tr>
              <td style="padding: 14px 16px; font-size: 12px; color: #334155; line-height: 1.55;">
                <div style="font-weight: 700; color: #0f172a; font-size: 12px; margin-bottom: 4px; text-transform: uppercase; letter-spacing: 0.04em;">
                  Security Recommendations
                </div>
                <ul style="margin: 4px 0 0 0; padding-left: 16px;">
                  <li>Change your temporary password immediately after your first sign-in.</li>
                  <li>Never share these credentials with anyone.</li>
                  <li>Use a strong, unique password for your account.</li>
                </ul>
              </td>
            </tr>
          </table>
        </td>
      </tr>

      <!-- Footer -->
      <tr>
        <td style="padding: 18px 28px 22px 28px; border-top: 1px solid #f4f4f5; background-color: #fafafa; text-align: center; font-size: 12px; color: #71717a;">
          <p style="margin: 0 0 6px 0;">
            Questions? Contact support at
            <a href="mailto:{esc_support}" style="color: #059669; text-decoration: none; font-weight: 600;">{esc_support}</a>
          </p>
          <p style="margin: 0; font-size: 11px; color: #a1a1aa;">
            &copy; {current_year} {esc_platform}. All rights reserved.
          </p>
        </td>
      </tr>
    </table>
  </body>
</html>"""

    return text, html


def _send_via_resend(*, to_email: str, subject: str, text: str, html: str) -> Tuple[bool, str]:
    """Fallback outbound delivery via Resend HTTP API."""
    api_key = settings.RESEND_API_KEY
    from_addr = settings.SMTP_FROM or settings.RESEND_FROM or f"{PLATFORM_NAME} <onboarding@resend.dev>"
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
    # Office 365 requires the From email address to match the authenticated mailbox
    raw_from = (settings.SMTP_FROM or settings.SMTP_USER or "").strip()
    if not raw_from:
        return False, "SMTP sender (SMTP_FROM or SMTP_USER) is not configured"
    from_addr = raw_from if ("<" in raw_from and ">" in raw_from) else formataddr((PLATFORM_NAME, raw_from))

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
    portal_url = login_url or settings.FRONTEND_CLIENT_URL or "http://localhost:3002/login"
    subject = f"Welcome to {PLATFORM_NAME} — Your Client Admin Credentials"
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
    portal_url = login_url or settings.FRONTEND_CLIENT_URL or "http://localhost:3002/login"
    subject = f"Welcome to {PLATFORM_NAME} — Your {organization_name} Account Credentials"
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
        organization_name=PLATFORM_NAME,
        role_name="System Admin",
        temp_password="DemoPass123!@",
        login_url=settings.FRONTEND_CLIENT_URL,
    )


def send_password_reset_email(
    *,
    to_email: str,
    recipient_name: str,
    reset_url: str,
    expires_minutes: int = 15,
) -> Tuple[bool, str]:
    """Send a time-bound, single-use self-service password reset email."""
    import html as html_lib

    safe_name = html_lib.escape((recipient_name or "there").strip())
    safe_url = html_lib.escape(reset_url)
    subject = f"{PLATFORM_NAME} — Password Reset Request"
    text = (
        f"Hello {recipient_name or 'there'},\n\n"
        f"We received a request to reset your {PLATFORM_NAME} password.\n"
        f"Reset link (expires in {expires_minutes} minutes, single use):\n{reset_url}\n\n"
        "If you did not request this change, you can ignore this email.\n"
    )
    html = (
        f"<div style='font-family:Arial,sans-serif;max-width:560px;margin:0 auto;color:#111'>"
        f"<h2 style='margin-bottom:8px'>{PLATFORM_NAME} Password Reset</h2>"
        f"<p>Hello {safe_name},</p>"
        f"<p>We received a request to reset your password. This link expires in <strong>{expires_minutes} minutes</strong> and can be used once:</p>"
        f"<p style='margin:20px 0'><a href='{safe_url}' style='background:#18181b;color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none;font-weight:600'>Reset Password</a></p>"
        f"<p style='font-size:12px;color:#52525b'>If you did not request this change, no further action is needed.</p>"
        f"</div>"
    )
    return _dispatch_email(to_email=to_email, subject=subject, text=text, html=html)
