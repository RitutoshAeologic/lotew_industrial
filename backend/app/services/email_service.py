"""
Role-tailored Invite & Password Reset Email Service (Gmail SMTP STARTTLS).
Formats distinct onboarding emails per RBAC role (admin, yard, operator, inspector, insurer)
and returns both delivery status and safe HTML preview for administrative transparency.
"""

from email.message import EmailMessage
import html
import logging
import smtplib
from typing import Any, Dict, Optional

from ..core.config import get_settings

logger = logging.getLogger("lotew.industrial.email_service")

ROLE_EMAIL_PROFILES: Dict[str, Dict[str, str]] = {
    "admin": {
        "title": "Lotew Platform Administrator",
        "scope_label": "Platform Governance (Internal Staff)",
        "accent": "#2563eb",
        "capabilities": (
            "Manage tenant directories, dataset profiles, custom CSV onboarding, "
            "action standards, platform staff, and insurer organizations."
        ),
    },
    "yard": {
        "title": "Fleet Manager / Asset Owner",
        "scope_label": "Tenant Fleet & Baseline Authority",
        "accent": "#0f766e",
        "capabilities": (
            "Onboard tenant machines & components, publish handover reference baselines, "
            "invite operators, and open scoped incident claims."
        ),
    },
    "operator": {
        "title": "Control Room Operator",
        "scope_label": "Live Telemetry & Action Authority",
        "accent": "#0369a1",
        "capabilities": (
            "Monitor live telemetry windows, run Lotew deterministic evaluations (ACT / WAIT / "
            "GET MORE EVIDENCE), inspect TTL timers, and record executed maintenance outcomes."
        ),
    },
    # Inspector role commented out until client requests it
    # "inspector": {
    #     "title": "Fleet Inspector (Independent QA Verifier)",
    #     "scope_label": "Independent Physical Corroboration & Sign-Off",
    #     "accent": "#7c3aed",
    #     "capabilities": (
    #         "Submit independent physical inspection findings with distinct provenance and issue "
    #         "authorized Stage-2 post-repair baseline sign-offs (BL-v2 verification)."
    #     ),
    # },
    "insurer": {
        "title": "Assigned Insurer Reviewer",
        "scope_label": "Read-Only Claim-Scoped Replay & Cryptographic Audit",
        "accent": "#b45309",
        "capabilities": (
            "Inspect assigned equipment claims, replay historical telemetry strictly within claim "
            "windows, verify SHA-256 hash chains, and download sealed audit record packs."
        ),
    },
}


def render_invite_email(
    *,
    full_name: str,
    email: str,
    role: str,
    tenant_id: str,
    invite_url: str,
    insurer_org_name: Optional[str] = None,
    expires_hours: int = 72,
) -> Dict[str, str]:
    """Generates clean, role-formatted HTML & plain-text invite email content."""
    meta = ROLE_EMAIL_PROFILES.get(role, ROLE_EMAIL_PROFILES["operator"])
    safe_name = html.escape(full_name)
    safe_role_title = html.escape(meta["title"])
    safe_scope = html.escape(meta["scope_label"])
    safe_tenant = html.escape(insurer_org_name or tenant_id)
    safe_url = html.escape(invite_url, quote=True)
    safe_cap = html.escape(meta["capabilities"])
    accent = meta["accent"]

    subject = f"[Lotew Industrial] Invitation: {meta['title']} ({insurer_org_name or tenant_id})"
    text_body = (
        f"Hello {full_name},\n\n"
        f"You have been invited to Lotew Industrial as: {meta['title']} ({role}).\n"
        f"Assigned Workspace / Organization: {insurer_org_name or tenant_id}\n"
        f"Access Scope: {meta['scope_label']}\n\n"
        f"Responsibilities:\n{meta['capabilities']}\n\n"
        f"Accept your invitation and set your password (expires in {expires_hours} hours):\n"
        f"{invite_url}\n\n"
        f"Account email: {email}\n"
        f"This workspace is strictly invite-only. If you were not expecting this email, ignore it."
    )

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<body style="margin:0;padding:24px;background:#f4f5f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#111827;">
  <div style="max-width:600px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;overflow:hidden;">
    <div style="padding:20px 24px;background:{accent};color:#ffffff;">
      <div style="font-size:11px;letter-spacing:0.08em;text-transform:uppercase;opacity:0.9;">Lotew Industrial Governance</div>
      <h1 style="margin:6px 0 0;font-size:20px;font-weight:600;">Workspace Invitation</h1>
    </div>
    <div style="padding:24px;">
      <p style="margin:0 0 14px;font-size:14px;line-height:1.5;">Hello <strong>{safe_name}</strong>,</p>
      <p style="margin:0 0 16px;font-size:14px;line-height:1.5;">
        An administrator has invited you to access <strong>Lotew Industrial</strong> on an invite-only basis.
      </p>
      <div style="background:#f9fafb;border:1px solid #e5e7eb;border-radius:8px;padding:14px 16px;margin-bottom:18px;">
        <div style="font-size:12px;color:#4b5563;margin-bottom:4px;">Assigned Role</div>
        <div style="font-size:15px;font-weight:600;color:#111827;margin-bottom:10px;">{safe_role_title}</div>
        <div style="font-size:12px;color:#4b5563;margin-bottom:4px;">Workspace / Organization</div>
        <div style="font-size:14px;font-weight:500;color:#111827;margin-bottom:10px;">{safe_tenant} &middot; {safe_scope}</div>
        <div style="font-size:12px;color:#4b5563;margin-bottom:4px;">Permitted Operations</div>
        <div style="font-size:13px;color:#374151;line-height:1.45;">{safe_cap}</div>
      </div>
      <div style="margin:22px 0;">
        <a href="{safe_url}" style="display:inline-block;background:{accent};color:#ffffff;text-decoration:none;font-weight:600;font-size:14px;padding:11px 20px;border-radius:7px;">
          Accept Invite &amp; Set Password
        </a>
      </div>
      <p style="margin:0 0 8px;font-size:12px;color:#6b7280;">
        Or open this direct invitation URL (valid for {expires_hours} hours):
      </p>
      <p style="margin:0;font-size:12px;word-break:break-all;color:#1d4ed8;">{safe_url}</p>
    </div>
    <div style="padding:14px 24px;background:#f9fafb;border-top:1px solid #e5e7eb;font-size:11px;color:#6b7280;">
      Invited account: {html.escape(email)} &middot; Deterministic Causal Authority &amp; Forensic Replay System
    </div>
  </div>
</body>
</html>"""
    return {"subject": subject, "text": text_body, "html": html_body}


def render_password_reset_email(*, full_name: str, email: str, reset_url: str, expires_minutes: int = 30) -> Dict[str, str]:
    safe_name = html.escape(full_name)
    safe_url = html.escape(reset_url, quote=True)
    subject = "[Lotew Industrial] Password Reset Request"
    text_body = (
        f"Hello {full_name},\n\n"
        f"A password reset was requested for your Lotew Industrial account ({email}).\n"
        f"Use this link within {expires_minutes} minutes to choose a new password:\n{reset_url}\n\n"
        f"If you did not request a reset, you can safely ignore this message."
    )
    html_body = f"""<!DOCTYPE html>
<html lang="en">
<body style="margin:0;padding:24px;background:#f4f5f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#111827;">
  <div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;padding:24px;">
    <h2 style="margin:0 0 12px;font-size:18px;">Password Reset Request</h2>
    <p style="margin:0 0 14px;font-size:14px;">Hello <strong>{safe_name}</strong>,</p>
    <p style="margin:0 0 18px;font-size:14px;line-height:1.5;">
      Click below to set a new password for <strong>{html.escape(email)}</strong>. This link expires in {expires_minutes} minutes.
    </p>
    <a href="{safe_url}" style="display:inline-block;background:#111827;color:#ffffff;text-decoration:none;font-weight:600;font-size:14px;padding:10px 18px;border-radius:7px;">
      Reset Password
    </a>
    <p style="margin:16px 0 0;font-size:12px;word-break:break-all;color:#1d4ed8;">{safe_url}</p>
  </div>
</body>
</html>"""
    return {"subject": subject, "text": text_body, "html": html_body}


def send_smtp_email(*, to_email: str, subject: str, text_body: str, html_body: str) -> Dict[str, Any]:
    """
    Dispatches an email using configured Gmail SMTP STARTTLS credentials.
    Returns structured delivery metadata without crashing callers when offline/sandboxed.
    """
    settings = get_settings()
    if not settings.SMTP_ENABLED or not settings.SMTP_USERNAME or not settings.SMTP_PASSWORD:
        return {
            "delivery_status": "SKIPPED_NOT_CONFIGURED",
            "delivery_error": "SMTP credentials not configured",
        }

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL or settings.SMTP_USERNAME}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=12) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return {"delivery_status": "SENT", "delivery_error": None}
    except Exception as exc:
        logger.warning("SMTP dispatch to %s failed: %s", to_email, exc)
        return {
            "delivery_status": "FAILED",
            "delivery_error": str(exc),
        }
