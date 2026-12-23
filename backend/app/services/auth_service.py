"""
Invite-Only Authentication, Password Hashing (scrypt), JWT Tokens, and 5-Role RBAC Service.
Supports Platform Admin, Fleet Manager (yard), Operator, Fleet Inspector (inspector),
and Assigned Insurer (insurer) with strict tenant/insurer/platform isolation.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
import secrets
import threading
from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from pydantic import BaseModel, Field

from ..core.config import get_settings
from .email_service import render_invite_email, render_password_reset_email, send_smtp_email
from .supabase_store import get_supabase_workspace_client

logger = logging.getLogger("lotew.industrial.auth_service")

VALID_ROLES = ("admin", "yard", "operator", "insurer")  # "inspector" commented out until client requests it
TENANT_INVITABLE_ROLES = ("operator",)  # Yard creates Fleet Operators only; Insurers are created by Admin
_bearer_scheme = HTTPBearer(auto_error=False)


class AuthUser(BaseModel):
    user_id: str
    email: str
    full_name: str
    role: str
    tenant_id: str
    user_scope: str = "TENANT_SCOPED"  # PLATFORM_INTERNAL | TENANT_SCOPED
    insurer_org_id: Optional[str] = None
    status: str = "ACTIVE"


def hash_password(password: str, salt: Optional[str] = None) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt_hex = salt or secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        200_000,
        dklen=32,
    ).hex()
    return f"pbkdf2_sha256${salt_hex}${derived}"


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    if not stored_hash or not password:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] not in {"pbkdf2_sha256", "scrypt"}:
        return False
    scheme, salt_hex, expected_hex = parts
    try:
        if scheme == "pbkdf2_sha256":
            candidate = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                bytes.fromhex(salt_hex),
                200_000,
                dklen=32,
            ).hex()
        else:
            candidate = hashlib.scrypt(
                password.encode("utf-8"),
                salt=bytes.fromhex(salt_hex),
                n=16384,
                r=8,
                p=1,
                dklen=32,
            ).hex()
    except Exception:
        return False
    return hmac.compare_digest(candidate, expected_hex)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def get_seed_user_rows() -> List[Dict[str, Any]]:
    """Initial deterministic accounts covering all 5 roles and 3 sample insurer organizations."""
    return [
        {
            "email": "admin@lotew.io",
            "full_name": "Elena Vance (Platform Admin)",
            "role": "admin",
            "tenant_id": "lotew_platform",
            "user_scope": "PLATFORM_INTERNAL",
            "insurer_org_id": None,
            "status": "ACTIVE",
            "default_password": "LotewAdmin!2026",
        },
        {
            "email": "yard@metro-porto.example.test",
            "full_name": "Carlos Mendes (Fleet Manager)",
            "role": "yard",
            "tenant_id": "metro_porto",
            "user_scope": "TENANT_SCOPED",
            "insurer_org_id": None,
            "status": "ACTIVE",
            "default_password": "LotewYard!2026",
        },
        {
            "email": "operator@metro-ops.example.test",
            "full_name": "Sofia Almeida (Control Room Operator)",
            "role": "operator",
            "tenant_id": "metro_porto",
            "user_scope": "TENANT_SCOPED",
            "insurer_org_id": None,
            "status": "ACTIVE",
            "default_password": "LotewOper!2026",
        },
        # Inspector role commented out until client requests it
        # {
        #     "email": "inspector@metro-porto.example.test",
        #     "full_name": "Henrique Silva (Fleet Inspector)",
        #     "role": "inspector",
        #     "tenant_id": "metro_porto",
        #     "user_scope": "TENANT_SCOPED",
        #     "insurer_org_id": None,
        #     "status": "ACTIVE",
        #     "default_password": "LotewInsp!2026",
        # },
        {
            "email": "claims@metro-insurer.example.test",
            "full_name": "Beatriz Costa (Transit Equipment Insurer)",
            "role": "insurer",
            "tenant_id": "INS-METRO-01",
            "user_scope": "TENANT_SCOPED",
            "insurer_org_id": "INS-METRO-01",
            "status": "ACTIVE",
            "default_password": "LotewIns1!2026",
        },
        {
            "email": "underwriting@iberian-rail.example.test",
            "full_name": "Mateus Ferreira (Iberian Rail Underwriters)",
            "role": "insurer",
            "tenant_id": "INS-IBERIA-02",
            "user_scope": "TENANT_SCOPED",
            "insurer_org_id": "INS-IBERIA-02",
            "status": "ACTIVE",
            "default_password": "LotewIns2!2026",
        },
        {
            "email": "audit@eurotransit-risk.example.test",
            "full_name": "Claire Moreau (EuroTransit Risk Assurance)",
            "role": "insurer",
            "tenant_id": "INS-EURO-03",
            "user_scope": "TENANT_SCOPED",
            "insurer_org_id": "INS-EURO-03",
            "status": "ACTIVE",
            "default_password": "LotewIns3!2026",
        },
    ]


class AuthService:
    """Thread-safe invite-only authentication & RBAC helper backed by Supabase + in-memory test mirror."""

    def __init__(self) -> None:
        self._users: Dict[str, Dict[str, Any]] = {}
        self._invites_by_hash: Dict[str, Dict[str, Any]] = {}
        self._resets_by_hash: Dict[str, Dict[str, Any]] = {}
        self._failed_attempts: Dict[str, List[float]] = {}
        self._reset_attempts: Dict[str, List[float]] = {}
        self._revoked_emails: set[str] = set()
        self._numeric_id_lock = threading.Lock()
        self._numeric_id_seq: int = 100
        settings = get_settings()
        if settings.ENVIRONMENT.lower() != "production" and settings.SEED_DEMO_DATA:
            for row in get_seed_user_rows():
                self._users[row["email"].lower()] = {
                    "id": str(uuid4()),
                    "user_id": row["email"].lower(),
                    "email": row["email"].lower(),
                    "full_name": row["full_name"],
                    "role": row["role"],
                    "tenant_id": row["tenant_id"],
                    "user_scope": row["user_scope"],
                    "insurer_org_id": row["insurer_org_id"],
                    "status": row["status"],
                    "password_hash": hash_password(row["default_password"]),
                }

    def revoke_pending_invites(self, email: str) -> None:
        norm = email.strip().lower()
        for inv in self._invites_by_hash.values():
            if str(inv.get("email", "")).strip().lower() == norm and str(inv.get("status")) == "PENDING":
                inv["status"] = "REVOKED"
        self._users.pop(norm, None)

    def revoke_user_sessions(self, email: str) -> None:
        norm = email.strip().lower()
        if norm:
            self._revoked_emails.add(norm)
            self._users.pop(norm, None)

    def _next_numeric_id(self, email: str) -> int:
        norm = email.strip().lower()
        sb = get_supabase_workspace_client()
        with self._numeric_id_lock:
            existing_id: Optional[int] = None
            max_id = self._numeric_id_seq
            if sb.connected:
                users = sb.fetch_users() or []
                for u in users:
                    uid = int(u.get("id") or 0)
                    if uid > max_id:
                        max_id = uid
                    if str(u.get("email") or "").strip().lower() == norm and uid > 0:
                        existing_id = uid
            if existing_id is not None:
                return existing_id
            max_id += 1
            self._numeric_id_seq = max_id
            return max_id

    def clear_rate_limits(self) -> None:
        self._failed_attempts.clear()
        self._reset_attempts.clear()

    def _check_rate_limit(self, bucket: Dict[str, List[float]], key: str, limit: int = 10, window_seconds: int = 300) -> None:
        now_ts = datetime.now(timezone.utc).timestamp()
        recent = [t for t in bucket.get(key, []) if now_ts - t <= window_seconds]
        bucket[key] = recent
        if len(recent) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts. Please wait a few minutes before retrying.",
            )

    def _record_attempt(self, bucket: Dict[str, List[float]], key: str) -> None:
        now_ts = datetime.now(timezone.utc).timestamp()
        bucket.setdefault(key, []).append(now_ts)

    def create_access_token(self, user: AuthUser) -> str:
        settings = get_settings()
        now = datetime.now(timezone.utc)
        exp = now + timedelta(hours=settings.JWT_EXPIRE_HOURS)
        payload = {
            "sub": user.email,
            "user_id": user.user_id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "tenant_id": user.tenant_id,
            "user_scope": user.user_scope,
            "insurer_org_id": user.insurer_org_id,
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
        return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

    def decode_access_token(self, token: str) -> AuthUser:
        settings = get_settings()
        try:
            payload = jwt.decode(
                token,
                settings.JWT_SECRET_KEY,
                algorithms=[settings.JWT_ALGORITHM],
            )
            return AuthUser(
                user_id=str(payload.get("user_id") or payload.get("sub")),
                email=str(payload["email"]),
                full_name=str(payload.get("full_name") or payload["email"]),
                role=str(payload["role"]),
                tenant_id=str(payload["tenant_id"]),
                user_scope=str(payload.get("user_scope") or "TENANT_SCOPED"),
                insurer_org_id=payload.get("insurer_org_id"),
                status="ACTIVE",
            )
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please sign in again.") from exc
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication credentials.") from exc

    def _find_user(self, email: str) -> Optional[Dict[str, Any]]:
        norm = email.strip().lower()
        sb = get_supabase_workspace_client()
        if sb.connected:
            db_user = sb.fetch_user_by_email(norm)
            if db_user:
                return db_user
        return self._users.get(norm)

    def authenticate(self, email: str, password: str) -> Dict[str, Any]:
        norm_key = email.strip().lower()
        self._check_rate_limit(self._failed_attempts, norm_key, limit=10, window_seconds=300)

        record = self._find_user(email)
        if not record or str(record.get("status", "ACTIVE")).upper() in {"DISABLED", "SUSPENDED", "REVOKED", "PENDING", "DEACTIVATED"}:
            self._record_attempt(self._failed_attempts, norm_key)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
        if not verify_password(password, record.get("password_hash")):
            self._record_attempt(self._failed_attempts, norm_key)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
        if str(record.get("role", "")).lower() not in VALID_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This user role is currently disabled.",
            )

        self._failed_attempts.pop(norm_key, None)

        sb = get_supabase_workspace_client()
        if sb.connected:
            sb.touch_user_login(record["email"])

        auth_user = AuthUser(
            user_id=str(record.get("user_id") or record["email"]),
            email=str(record["email"]),
            full_name=str(record.get("full_name") or record["email"]),
            role=str(record["role"]),
            tenant_id=str(record["tenant_id"]),
            user_scope=str(record.get("user_scope") or ("PLATFORM_INTERNAL" if record["role"] == "admin" else "TENANT_SCOPED")),
            insurer_org_id=record.get("insurer_org_id"),
            status="ACTIVE",
        )
        token = self.create_access_token(auth_user)
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": auth_user.model_dump(),
        }

    def list_invites(self, actor: AuthUser) -> List[Dict[str, Any]]:
        sb = get_supabase_workspace_client()
        rows: List[Dict[str, Any]]
        if sb.connected:
            rows = sb.list_invites() or list(self._invites_by_hash.values())
        else:
            rows = list(self._invites_by_hash.values())
        out: List[Dict[str, Any]] = []
        for r in rows:
            if actor.role != "admin":
                if r.get("tenant_id") != actor.tenant_id or r.get("role") not in TENANT_INVITABLE_ROLES:
                    continue
            out.append({
                "invite_id": r["invite_id"],
                "email": r["email"],
                "full_name": r["full_name"],
                "role": r["role"],
                "tenant_id": r["tenant_id"],
                "user_scope": r.get("user_scope", "TENANT_SCOPED"),
                "insurer_org_id": r.get("insurer_org_id"),
                "insurer_org_name": r.get("insurer_org_name"),
                "status": r["status"],
                "invited_by_email": r.get("invited_by_email"),
                "expires_at": r["expires_at"],
                "created_at": r.get("created_at"),
            })
        return out

    def create_invite(
        self,
        *,
        actor: AuthUser,
        email: str,
        full_name: str,
        role: str,
        tenant_id: Optional[str] = None,
        insurer_org_id: Optional[str] = None,
        insurer_org_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        norm_role = role.strip().lower()
        if norm_role not in VALID_ROLES:
            raise HTTPException(status_code=400, detail=f"Unsupported role '{role}'. Allowed: {', '.join(VALID_ROLES)}")

        if actor.role == "yard":
            if norm_role not in TENANT_INVITABLE_ROLES:
                raise HTTPException(
                    status_code=403,
                    detail="Fleet Managers may only invite Fleet Operators for their tenant.",
                )
            resolved_tenant_id = actor.tenant_id
            resolved_scope = "TENANT_SCOPED"
            if norm_role == "insurer":
                resolved_insurer_id = (insurer_org_id or "INS-METRO-01").strip()
                resolved_insurer_name = (insurer_org_name or resolved_insurer_id).strip()
            else:
                resolved_insurer_id = None
                resolved_insurer_name = None
        elif actor.role == "admin":
            if norm_role == "operator":
                raise HTTPException(
                    status_code=403,
                    detail="Platform Admins only invite Tenant Fleet Managers and Insurers; Operators are invited by their Tenant Fleet Manager.",
                )
            if norm_role == "admin":
                resolved_tenant_id = "lotew_platform"
                resolved_scope = "PLATFORM_INTERNAL"
                resolved_insurer_id = None
                resolved_insurer_name = None
            elif norm_role == "insurer":
                resolved_insurer_id = (
                    (insurer_org_id or tenant_id or "").strip()
                    or f"INS-{uuid4().hex[:8].upper()}"
                )
                resolved_tenant_id = resolved_insurer_id
                resolved_scope = "TENANT_SCOPED"
                resolved_insurer_name = (insurer_org_name or full_name or email or resolved_insurer_id).strip()
            else:
                resolved_tenant_id = (tenant_id or "metro_porto").strip()
                resolved_scope = "TENANT_SCOPED"
                resolved_insurer_id = None
                resolved_insurer_name = None
        else:
            raise HTTPException(status_code=403, detail="Only Platform Admins and Fleet Managers can issue invites.")

        norm_email = email.strip().lower()
        existing_user = self._find_user(norm_email)
        if existing_user:
            existing_status = str(existing_user.get("status") or "ACTIVE").upper()
            if existing_status != "PENDING":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"An account for '{norm_email}' already exists (status: {existing_status}). Manage it from User Management instead of sending a duplicate invite.",
                )
            existing_tenant = str(existing_user.get("tenant_id") or "")
            existing_role = str(existing_user.get("role") or "").lower()
            if (existing_tenant and existing_tenant != resolved_tenant_id) or (existing_role and existing_role != norm_role):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"A pending invitation for '{norm_email}' already belongs to another workspace or role.",
                )
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_token(raw_token)
        settings = get_settings()
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=settings.INVITE_EXPIRE_HOURS)
        invite_id = str(uuid4())

        sb = get_supabase_workspace_client()
        if sb.connected:
            sb.ensure_tenant(
                resolved_tenant_id,
                industry="Platform Governance" if resolved_scope == "PLATFORM_INTERNAL" else (
                    "Equipment Insurance" if norm_role == "insurer" else "Rail Pneumatic APU"
                ),
            )
            if norm_role == "insurer" and resolved_insurer_id:
                sb.upsert_insurer(resolved_insurer_id, resolved_insurer_name or resolved_insurer_id)

        invite_row = {
            "invite_id": invite_id,
            "token_hash": token_hash,
            "email": norm_email,
            "full_name": full_name.strip(),
            "role": norm_role,
            "tenant_id": resolved_tenant_id,
            "user_scope": resolved_scope,
            "insurer_org_id": resolved_insurer_id,
            "insurer_org_name": resolved_insurer_name,
            "invited_by_email": actor.email,
            "status": "PENDING",
            "expires_at": expires_at.isoformat(),
            "created_at": now.isoformat(),
        }
        self.revoke_pending_invites(norm_email)
        self._invites_by_hash[token_hash] = invite_row
        self._users[norm_email] = {
            "id": str(uuid4()),
            "user_id": norm_email,
            "email": norm_email,
            "full_name": full_name.strip(),
            "role": norm_role,
            "tenant_id": resolved_tenant_id,
            "user_scope": resolved_scope,
            "insurer_org_id": resolved_insurer_id,
            "status": "PENDING",
            "password_hash": None,
        }
        if sb.connected:
            sb.create_invite(invite_row)
            sb.upsert_user(
                numeric_id=self._next_numeric_id(norm_email),
                name=full_name.strip(),
                email=norm_email,
                role=norm_role,
                scope="All Tenants" if resolved_scope == "PLATFORM_INTERNAL" else resolved_tenant_id,
                status="PENDING",
                password_hash=None,
                user_scope=resolved_scope,
                insurer_org_id=resolved_insurer_id,
            )

        invite_url = f"{settings.APP_PUBLIC_URL.rstrip('/')}/accept-invite?token={raw_token}"
        rendered = render_invite_email(
            full_name=full_name.strip(),
            email=norm_email,
            role=norm_role,
            tenant_id=resolved_tenant_id,
            invite_url=invite_url,
            insurer_org_name=resolved_insurer_name,
            expires_hours=settings.INVITE_EXPIRE_HOURS,
        )
        delivery = send_smtp_email(
            to_email=norm_email,
            subject=rendered["subject"],
            text_body=rendered["text"],
            html_body=rendered["html"],
        )
        return {
            "invite_id": invite_id,
            "email": norm_email,
            "full_name": full_name.strip(),
            "role": norm_role,
            "tenant_id": resolved_tenant_id,
            "user_scope": resolved_scope,
            "insurer_org_id": resolved_insurer_id,
            "insurer_org_name": resolved_insurer_name,
            "invite_url": invite_url,
            "invite_token": raw_token,
            "email_subject": rendered["subject"],
            "email_preview_html": rendered["html"],
            "delivery_status": delivery["delivery_status"],
            "delivery_error": delivery["delivery_error"],
            "expires_at": expires_at.isoformat(),
        }

    def _lookup_invite(self, raw_token: str) -> Optional[Dict[str, Any]]:
        token_hash = _hash_token(raw_token.strip())
        sb = get_supabase_workspace_client()
        if sb.connected:
            row = sb.fetch_invite_by_token_hash(token_hash)
            if row:
                return row
        return self._invites_by_hash.get(token_hash)

    def preview_invite(self, raw_token: str) -> Dict[str, Any]:
        inv = self._lookup_invite(raw_token)
        if not inv:
            raise HTTPException(status_code=404, detail="Invitation token not found.")
        if str(inv.get("status")) != "PENDING":
            raise HTTPException(status_code=400, detail="This invitation has already been used or revoked.")
        exp_dt = datetime.fromisoformat(str(inv["expires_at"]).replace("Z", "+00:00"))
        if datetime.now(timezone.utc) > exp_dt:
            raise HTTPException(status_code=400, detail="This invitation has expired.")
        return {
            "valid": True,
            "email": inv["email"],
            "full_name": inv["full_name"],
            "role": inv["role"],
            "tenant_id": inv["tenant_id"],
            "user_scope": inv.get("user_scope", "TENANT_SCOPED"),
            "insurer_org_id": inv.get("insurer_org_id"),
            "insurer_org_name": inv.get("insurer_org_name"),
            "expires_at": inv["expires_at"],
        }

    def accept_invite(self, raw_token: str, password: str, full_name: Optional[str] = None) -> Dict[str, Any]:
        inv = self._lookup_invite(raw_token)
        if not inv:
            raise HTTPException(status_code=404, detail="Invitation token not found.")
        if str(inv.get("status")) != "PENDING":
            raise HTTPException(status_code=400, detail="This invitation has already been accepted or revoked.")
        exp_dt = datetime.fromisoformat(str(inv["expires_at"]).replace("Z", "+00:00"))
        if datetime.now(timezone.utc) > exp_dt:
            raise HTTPException(status_code=400, detail="This invitation has expired.")

        try:
            pwd_hash = hash_password(password)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        resolved_name = (full_name or inv["full_name"]).strip()
        norm_email = str(inv["email"]).strip().lower()
        user_record = {
            "id": str(uuid4()),
            "user_id": norm_email,
            "email": norm_email,
            "full_name": resolved_name,
            "role": inv["role"],
            "tenant_id": inv["tenant_id"],
            "user_scope": inv.get("user_scope") or ("PLATFORM_INTERNAL" if inv["role"] == "admin" else "TENANT_SCOPED"),
            "insurer_org_id": inv.get("insurer_org_id"),
            "status": "ACTIVE",
            "password_hash": pwd_hash,
        }
        self._revoked_emails.discard(norm_email)
        self._users[norm_email] = user_record

        inv["status"] = "ACCEPTED"
        token_hash = _hash_token(raw_token.strip())
        if token_hash in self._invites_by_hash:
            self._invites_by_hash[token_hash]["status"] = "ACCEPTED"

        sb = get_supabase_workspace_client()
        if sb.connected:
            sb.upsert_user(
                numeric_id=self._next_numeric_id(norm_email),
                name=resolved_name,
                email=norm_email,
                role=inv["role"],
                scope="All Tenants" if user_record["user_scope"] == "PLATFORM_INTERNAL" else inv["tenant_id"],
                status="ACTIVE",
                password_hash=pwd_hash,
                user_scope=user_record["user_scope"],
                insurer_org_id=inv.get("insurer_org_id"),
            )
            sb.mark_invite_accepted(str(inv["invite_id"]))

        auth_user = AuthUser(
            user_id=norm_email,
            email=norm_email,
            full_name=resolved_name,
            role=inv["role"],
            tenant_id=inv["tenant_id"],
            user_scope=user_record["user_scope"],
            insurer_org_id=inv.get("insurer_org_id"),
            status="ACTIVE",
        )
        token = self.create_access_token(auth_user)
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": auth_user.model_dump(),
        }

    def request_password_reset(self, email: str) -> Dict[str, Any]:
        norm_email = email.strip().lower()
        self._check_rate_limit(self._reset_attempts, norm_email, limit=5, window_seconds=300)
        self._record_attempt(self._reset_attempts, norm_email)
        user_rec = self._find_user(norm_email)
        if not user_rec or str(user_rec.get("status", "ACTIVE")).upper() in {
            "DISABLED",
            "SUSPENDED",
            "REVOKED",
            "DEACTIVATED",
            "PENDING",
        }:
            return {"sent": True, "delivery_status": "GENERIC_OK"}

        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_token(raw_token)
        settings = get_settings()
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=30)
        reset_row = {
            "reset_id": str(uuid4()),
            "token_hash": token_hash,
            "email": norm_email,
            "status": "PENDING",
            "expires_at": expires_at.isoformat(),
            "created_at": now.isoformat(),
        }
        self._resets_by_hash[token_hash] = reset_row
        sb = get_supabase_workspace_client()
        if sb.connected:
            sb.create_password_reset(reset_row)

        reset_url = f"{settings.APP_PUBLIC_URL.rstrip('/')}/reset-password?token={raw_token}"
        rendered = render_password_reset_email(
            full_name=str(user_rec.get("full_name") or norm_email),
            email=norm_email,
            reset_url=reset_url,
            expires_minutes=30,
        )
        delivery = send_smtp_email(
            to_email=norm_email,
            subject=rendered["subject"],
            text_body=rendered["text"],
            html_body=rendered["html"],
        )
        return {
            "sent": True,
            "delivery_status": delivery["delivery_status"],
            "reset_token_dev_only": raw_token if settings.ENVIRONMENT != "production" else None,
        }

    def confirm_password_reset(self, raw_token: str, new_password: str) -> Dict[str, Any]:
        token_hash = _hash_token(raw_token.strip())
        sb = get_supabase_workspace_client()
        reset_row = sb.fetch_reset_by_token_hash(token_hash) if sb.connected else None
        if not reset_row:
            reset_row = self._resets_by_hash.get(token_hash)
        if not reset_row or str(reset_row.get("status")) != "PENDING":
            raise HTTPException(status_code=400, detail="Invalid or already used password reset link.")
        exp_dt = datetime.fromisoformat(str(reset_row["expires_at"]).replace("Z", "+00:00"))
        if datetime.now(timezone.utc) > exp_dt:
            raise HTTPException(status_code=400, detail="Password reset link has expired.")

        try:
            pwd_hash = hash_password(new_password)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        norm_email = str(reset_row["email"]).strip().lower()
        user_rec = self._find_user(norm_email)
        if not user_rec or str(user_rec.get("status", "ACTIVE")).upper() in {
            "DISABLED",
            "SUSPENDED",
            "REVOKED",
            "DEACTIVATED",
            "PENDING",
        }:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is suspended, deactivated, or pending activation. Contact your administrator.",
            )
        if norm_email in self._users:
            self._users[norm_email]["password_hash"] = pwd_hash
        reset_row["status"] = "USED"
        if token_hash in self._resets_by_hash:
            self._resets_by_hash[token_hash]["status"] = "USED"

        if sb.connected:
            sb.update_user_password(norm_email, pwd_hash)
            sb.mark_reset_used(str(reset_row["reset_id"]))
        return {"reset": True, "email": norm_email}


_auth_service: Optional[AuthService] = None


def get_auth_service() -> AuthService:
    global _auth_service
    if _auth_service is None:
        _auth_service = AuthService()
    return _auth_service


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> AuthUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in with an invited account.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    svc = get_auth_service()
    decoded = svc.decode_access_token(credentials.credentials)
    norm_email = decoded.email.strip().lower()
    if norm_email in svc._revoked_emails:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account has been deleted or session revoked. Contact your administrator.",
        )
    rec = svc._find_user(decoded.email)
    if rec:
        rec_status = str(rec.get("status", "ACTIVE")).upper()
        if rec_status in {"DISABLED", "SUSPENDED", "REVOKED", "DEACTIVATED", "PENDING"}:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account is suspended, deactivated, or disabled. Contact your administrator.",
            )
        resolved_role = str(rec.get("role") or decoded.role).lower()
        return AuthUser(
            user_id=str(rec.get("user_id") or decoded.user_id),
            email=str(rec.get("email") or decoded.email),
            full_name=str(rec.get("full_name") or decoded.full_name),
            role=resolved_role,
            tenant_id=str(rec.get("tenant_id") or decoded.tenant_id),
            user_scope=str(rec.get("user_scope") or decoded.user_scope),
            insurer_org_id=rec.get("insurer_org_id") if resolved_role == "insurer" else None,
            status=rec_status,
        )
    return decoded


def require_roles(*allowed_roles: str) -> Callable[[AuthUser], AuthUser]:
    allowed = set(allowed_roles)

    def _checker(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not authorized for this action. Required: {', '.join(sorted(allowed))}",
            )
        return user

    return _checker
