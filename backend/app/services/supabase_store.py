"""
Supabase Persistence Store for Lotew Industrial Workspace, Telemetry & Audit Events.
Syncs directly with Supabase schemas (`platform.*`, `industrial.*`) when configured,
and falls back safely to in-memory storage during offline unit tests.
"""

import copy
from datetime import datetime, timezone
import logging
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from uuid import NAMESPACE_URL, uuid4, uuid5

from ..core.config import get_settings

logger = logging.getLogger("lotew.industrial.supabase_store")


def _slug_id(prefix: str, text: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    return f"{prefix}_{clean[:28]}" if clean else f"{prefix}_{uuid4().hex[:6]}"


class SupabaseWorkspaceClient:
    """Thread-safe Supabase client wrapper with schema helpers and graceful offline fallback."""

    _MISSING = object()

    def __init__(self) -> None:
        self.settings = get_settings()
        self._client = None
        self._cache_lock = threading.Lock()
        self._key_locks_guard = threading.Lock()
        self._key_locks: Dict[str, threading.Lock] = {}
        self._read_cache: Dict[str, Tuple[float, Any]] = {}
        self._cache_ttl_seconds: float = 60.0
        url = self.settings.clean_supabase_url
        key = self.settings.active_supabase_key
        if url and key:
            try:
                from supabase import create_client

                self._client = create_client(url, key)
                logger.info("SupabaseWorkspaceClient connected to Supabase.")
            except Exception as exc:
                logger.warning(f"SupabaseWorkspaceClient offline fallback: {exc}")

    def _get_key_lock(self, key: str) -> threading.Lock:
        with self._key_locks_guard:
            lock = self._key_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._key_locks[key] = lock
            return lock

    def _cache_get(self, key: str, default: Any = None) -> Any:
        now = time.monotonic()
        with self._cache_lock:
            entry = self._read_cache.get(key)
            if not entry:
                return default
            expires_at, payload = entry
            if now >= expires_at:
                self._read_cache.pop(key, None)
                return default
            if payload is self._MISSING:
                return self._MISSING
            return copy.deepcopy(payload)

    def _cache_set(self, key: str, payload: Any, ttl_seconds: Optional[float] = None, cache_none: bool = False) -> Any:
        ttl = self._cache_ttl_seconds if ttl_seconds is None else ttl_seconds
        if payload is None:
            if cache_none:
                with self._cache_lock:
                    self._read_cache[key] = (time.monotonic() + ttl, self._MISSING)
            return None
        with self._cache_lock:
            self._read_cache[key] = (
                time.monotonic() + ttl,
                copy.deepcopy(payload),
            )
        return payload

    def _cached_call(
        self,
        key: str,
        loader: Any,
        ttl_seconds: Optional[float] = None,
        cache_none: bool = False,
    ) -> Any:
        cached = self._cache_get(key, default=None)
        if cached is self._MISSING:
            return None
        if cached is not None:
            return cached
        with self._get_key_lock(key):
            cached = self._cache_get(key, default=None)
            if cached is self._MISSING:
                return None
            if cached is not None:
                return cached
            result = loader()
            return self._cache_set(key, result, ttl_seconds=ttl_seconds, cache_none=cache_none)

    def invalidate_cache(self, *keys: str) -> None:
        with self._cache_lock:
            if not keys:
                self._read_cache.clear()
                return
            for key in keys:
                if key.endswith(":"):
                    for k in [k for k in self._read_cache if k.startswith(key)]:
                        self._read_cache.pop(k, None)
                else:
                    self._read_cache.pop(key, None)

    @property
    def connected(self) -> bool:
        return self._client is not None

    def _table(self, schema_name: str, table_name: str):
        if not self._client:
            raise RuntimeError("Supabase client unavailable")
        if schema_name == "public":
            return self._client.table(table_name)
        return self._client.schema(schema_name).table(table_name)

    # ── Tenants ───────────────────────────────────────────────────────────────

    def fetch_tenants(self) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None

        def _load() -> Optional[List[Dict[str, Any]]]:
            try:
                rows = self._table("platform", "tenants").select("*").order("created_at").execute().data or []
                out: List[Dict[str, Any]] = []
                for r in rows:
                    meta = r.get("metadata") or {}
                    out.append({
                        "id": r["tenant_id"],
                        "name": r["name"],
                        "industry": meta.get("industry") or r.get("domain") or "Equipment rental",
                        "access": meta.get("access") or ("Active" if r.get("status") == "ACTIVE" else r.get("status", "Active")),
                    })
                return out
            except Exception as exc:
                logger.warning(f"fetch_tenants failed: {exc}")
                return None

        return self._cached_call("tenants", _load)

    def insert_tenant(self, tenant_id: str, name: str, industry: str, access: str) -> bool:
        if not self._client:
            return False
        try:
            domain = re.sub(r"[^A-Z0-9]+", "_", industry.upper()).strip("_") or "GENERAL_INDUSTRIAL"
            status = "ACTIVE" if access == "Active" else access.upper().replace("-", "_").replace(" ", "_")
            self._table("platform", "tenants").upsert({
                "tenant_id": tenant_id,
                "name": name,
                "domain": domain[:64],
                "status": status[:32],
                "metadata": {"industry": industry, "access": access},
            }).execute()
            self.invalidate_cache("tenants", "insurers")
            return True
        except Exception as exc:
            logger.warning(f"insert_tenant failed: {exc}")
            return False

    def ensure_tenant(self, name_or_id: str, industry: str = "Equipment rental", access: str = "Active") -> str:
        """Resolves tenant_name or tenant_id to an existing tenant_id, creating it if missing."""
        tenants = self.fetch_tenants() or []
        for t in tenants:
            if t["id"] == name_or_id or t["name"].lower() == name_or_id.lower():
                return t["id"]
        new_id = _slug_id("ten", name_or_id)
        self.insert_tenant(new_id, name_or_id, industry, access)
        return new_id

    # ── Users & Roles ─────────────────────────────────────────────────────────

    def fetch_users(self) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None

        def _load() -> Optional[List[Dict[str, Any]]]:
            try:
                rows = (
                    self._table("platform", "users_roles")
                    .select("id,tenant_id,user_id,email,full_name,role,user_scope,insurer_org_id,status,last_login_at,permissions")
                    .order("created_at")
                    .execute()
                    .data
                    or []
                )
                out: List[Dict[str, Any]] = []
                for idx, r in enumerate(rows, start=1):
                    perms = r.get("permissions")
                    meta = perms if isinstance(perms, dict) else {}
                    role = str(r.get("role") or "operator")
                    scope_val = r.get("user_scope") or ("PLATFORM_INTERNAL" if role == "admin" else "TENANT_SCOPED")
                    email_val = r.get("email") or meta.get("email") or r["user_id"]
                    name_val = r.get("full_name") or meta.get("name") or str(email_val).split("@")[0]
                    out.append({
                        "id": int(meta.get("numeric_id") or idx),
                        "uuid": r["id"],
                        "name": name_val,
                        "email": email_val,
                        "role": role,
                        "tenant_id": r["tenant_id"],
                        "scope": meta.get("scope") or ("All Tenants" if scope_val == "PLATFORM_INTERNAL" else r["tenant_id"]),
                        "user_scope": scope_val,
                        "insurer_org_id": r.get("insurer_org_id") or meta.get("insurer_org_id"),
                        "status": str(r.get("status") or meta.get("status") or "ACTIVE"),
                        "active": meta.get("active") or "Supabase synced",
                        "last_login_at": r.get("last_login_at"),
                    })
                seen_emails = {str(u.get("email") or "").strip().lower() for u in out}
                try:
                    inv_rows = (
                        self._table("platform", "user_invites")
                        .select("invite_id,email,full_name,role,tenant_id,user_scope,insurer_org_id,status,created_at")
                        .eq("status", "PENDING")
                        .order("created_at", desc=True)
                        .execute()
                        .data
                        or []
                    )
                    next_id = max((int(u.get("id") or 0) for u in out), default=0) + 1
                    for inv in inv_rows:
                        inv_email = str(inv.get("email") or "").strip().lower()
                        if not inv_email or inv_email in seen_emails:
                            continue
                        seen_emails.add(inv_email)
                        inv_role = str(inv.get("role") or "yard")
                        inv_scope = str(inv.get("user_scope") or ("PLATFORM_INTERNAL" if inv_role == "admin" else "TENANT_SCOPED"))
                        inv_tid = str(inv.get("tenant_id") or "metro_porto")
                        out.append({
                            "id": next_id,
                            "uuid": inv.get("invite_id") or inv.get("id"),
                            "name": inv.get("full_name") or inv_email.split("@")[0],
                            "email": inv_email,
                            "role": inv_role,
                            "tenant_id": inv_tid,
                            "scope": "All Tenants" if inv_scope == "PLATFORM_INTERNAL" else inv_tid,
                            "user_scope": inv_scope,
                            "insurer_org_id": inv.get("insurer_org_id"),
                            "status": "PENDING",
                            "active": "Pending invite",
                            "last_login_at": None,
                        })
                        next_id += 1
                except Exception as inv_exc:
                    logger.warning(f"fetch_users pending invites merge failed: {inv_exc}")
                return out
            except Exception as exc:
                logger.warning(f"fetch_users failed: {exc}")
                return None

        return self._cached_call("users", _load)

    def upsert_user(
        self,
        numeric_id: int,
        name: str,
        email: str,
        role: str,
        scope: str,
        status: str = "Active",
        password_hash: Optional[str] = None,
        user_scope: Optional[str] = None,
        insurer_org_id: Optional[str] = None,
    ) -> bool:
        if not self._client:
            return False
        try:
            resolved_user_scope = user_scope or ("PLATFORM_INTERNAL" if role == "admin" else "TENANT_SCOPED")
            if scope.lower() == "all tenants":
                tenant_id = self.ensure_tenant(
                    "lotew_platform",
                    industry="Platform Governance",
                )
            elif insurer_org_id and role == "insurer":
                tenant_id = self.ensure_tenant(insurer_org_id, industry="Equipment Insurance")
            else:
                tenant_id = self.ensure_tenant(
                    scope,
                    industry="Equipment rental",
                )
            norm_email = email.strip().lower()
            payload: Dict[str, Any] = {
                "tenant_id": tenant_id,
                "user_id": norm_email,
                "email": norm_email,
                "full_name": name,
                "role": role,
                "user_scope": resolved_user_scope,
                "status": status.upper(),
                "insurer_org_id": insurer_org_id,
                "permissions": {
                    "numeric_id": numeric_id,
                    "name": name,
                    "email": norm_email,
                    "scope": scope,
                    "status": status,
                    "insurer_org_id": insurer_org_id,
                    "active": "Just now",
                },
            }
            if password_hash:
                payload["password_hash"] = password_hash
            existing = (
                self._table("platform", "users_roles")
                .select("id")
                .eq("user_id", norm_email)
                .limit(1)
                .execute()
                .data
            )
            if existing:
                self._table("platform", "users_roles").update(payload).eq("id", existing[0]["id"]).execute()
            else:
                self._table("platform", "users_roles").insert(payload).execute()
            self.invalidate_cache("users", f"user_auth:{norm_email}")
            return True
        except Exception as exc:
            logger.warning(f"upsert_user failed: {exc}")
            return False

    def delete_user_by_email(self, email: str) -> bool:
        if not self._client:
            return False
        norm_email = email.strip().lower()
        try:
            self._table("platform", "users_roles").delete().eq("user_id", norm_email).execute()
            try:
                self._table("platform", "user_invites").update({"status": "REVOKED"}).eq("email", norm_email).eq("status", "PENDING").execute()
            except Exception as inv_exc:
                logger.warning(f"revoke pending invites failed for {norm_email}: {inv_exc}")
            try:
                self._table("industrial", "operator_asset_assignments").delete().eq("operator_email", norm_email).execute()
            except Exception as assign_exc:
                logger.warning(f"cleanup operator assignments failed for {norm_email}: {assign_exc}")
            self.invalidate_cache("users", f"user_auth:{norm_email}", "operator_asset_assignments:", "assets")
            return True
        except Exception as exc:
            logger.warning(f"delete_user_by_email failed: {exc}")
            return False

    def remove_operator_assignments_by_email(self, email: str) -> bool:
        if not self._client:
            return False
        norm_email = email.strip().lower()
        try:
            self._table("industrial", "operator_asset_assignments").delete().eq("operator_email", norm_email).execute()
            self.invalidate_cache("operator_asset_assignments:", "assets")
            return True
        except Exception as exc:
            logger.warning(f"remove_operator_assignments_by_email failed: {exc}")
            return False

    def sync_pending_invite_for_email(
        self,
        email: str,
        *,
        role: str,
        tenant_id: str,
        user_scope: str,
        insurer_org_id: Optional[str],
    ) -> None:
        if not self._client:
            return
        norm_email = email.strip().lower()
        try:
            self._table("platform", "user_invites").update({
                "role": role,
                "tenant_id": tenant_id,
                "user_scope": user_scope,
                "insurer_org_id": insurer_org_id,
            }).eq("email", norm_email).eq("status", "PENDING").execute()
        except Exception as exc:
            logger.warning(f"sync_pending_invite_for_email failed for {norm_email}: {exc}")

    def revoke_pending_invites_by_email(self, email: str) -> None:
        if not self._client:
            return
        norm_email = email.strip().lower()
        try:
            self._table("platform", "user_invites").update({"status": "REVOKED"}).eq("email", norm_email).eq("status", "PENDING").execute()
        except Exception as exc:
            logger.warning(f"revoke_pending_invites_by_email failed for {norm_email}: {exc}")

    # ── Operator Asset Assignments ────────────────────────────────────────────

    def fetch_operator_asset_assignments(self, tenant_id: Optional[str] = None) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None
        cache_key = f"operator_asset_assignments:{tenant_id or 'all'}"

        def _load() -> Optional[List[Dict[str, Any]]]:
            try:
                q = self._table("industrial", "operator_asset_assignments").select("tenant_id, asset_id, operator_email, assigned_by, assigned_at")
                if tenant_id:
                    q = q.eq("tenant_id", tenant_id)
                return q.execute().data or []
            except Exception as exc:
                logger.warning(f"fetch_operator_asset_assignments failed: {exc}")
                return None

        return self._cached_call(cache_key, _load)

    def replace_asset_operator_assignments(
        self,
        tenant_id: str,
        asset_id: str,
        operator_emails: List[str],
        assigned_by: str,
    ) -> bool:
        if not self._client:
            return False
        try:
            self._table("industrial", "operator_asset_assignments").delete().eq("asset_id", asset_id).execute()
            normalized = sorted({e.strip().lower() for e in operator_emails if e and e.strip()})
            if normalized:
                rows = [
                    {
                        "tenant_id": tenant_id,
                        "asset_id": asset_id,
                        "operator_email": email,
                        "assigned_by": assigned_by.strip().lower(),
                    }
                    for email in normalized
                ]
                self._table("industrial", "operator_asset_assignments").insert(rows).execute()
            self.invalidate_cache("operator_asset_assignments:", "assets")
            return True
        except Exception as exc:
            logger.warning(f"replace_asset_operator_assignments failed: {exc}")
            return False

    # ── Assets & Components ───────────────────────────────────────────────────

    def fetch_assets(self) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None

        def _load() -> Optional[List[Dict[str, Any]]]:
            try:
                tenants = {t["id"]: t["name"] for t in (self.fetch_tenants() or [])}
                asset_rows = self._table("industrial", "assets").select("*").order("created_at", desc=True).execute().data or []
                comp_rows = self._table("industrial", "components").select("*").execute().data or []
                comps_by_asset: Dict[Tuple[str, str], List[str]] = {}
                for c in comp_rows:
                    comps_by_asset.setdefault((c["tenant_id"], c["asset_id"]), []).append(c["name"])
                out: List[Dict[str, Any]] = []
                for a in asset_rows:
                    meta = a.get("metadata") or {}
                    aid = a["asset_id"]
                    tid = a["tenant_id"]
                    status_raw = a.get("status") or "ACTIVE"
                    status = meta.get("display_status") or ("Active" if status_raw in ("ACTIVE", "OPERATIONAL") else status_raw.replace("_", " ").title())
                    out.append({
                        "asset_id": aid,
                        "asset_name": a.get("asset_name") or aid,
                        "tenant_id": tid,
                        "tenant": meta.get("tenant_display") or tenants.get(tid, tid),
                        "type": meta.get("display_type") or a.get("asset_type", "Rotary Screw Air Compressor (APU)"),
                        "profile_id": a.get("profile_id") or meta.get("profile_id") or ("uci_hydraulic_test_bench" if aid == "hydraulic_rig_01" else "metropt3_air_compressor"),
                        "operating_context": a.get("operating_context") or meta.get("operating_context") or "LOADED",
                        "components": comps_by_asset.get((tid, aid)) or meta.get("components") or ["Air Compressor", "Dryer Towers", "Oil Cooling Circuit"],
                        "status": status,
                        "last": meta.get("last") or str(a.get("created_at") or "Synced")[:19].replace("T", " "),
                    })
                return out
            except Exception as exc:
                logger.warning(f"fetch_assets failed: {exc}")
                return None

        return self._cached_call("assets", _load)

    def asset_id_exists(self, asset_id: str) -> bool:
        if not self._client:
            return False
        try:
            target = asset_id.strip().lower()
            rows = self._table("industrial", "assets").select("asset_id").execute().data or []
            return any(str(r.get("asset_id") or "").strip().lower() == target for r in rows)
        except Exception as exc:
            logger.warning(f"asset_id_exists failed: {exc}")
            return False

    def upsert_asset(
        self,
        asset_id: str,
        tenant_name: str,
        asset_type: str,
        components: List[str],
        status: str = "Active",
        profile_id: str = "metropt3_air_compressor",
        operating_context: str = "LOADED",
        asset_name: Optional[str] = None,
    ) -> bool:
        if not self._client:
            return False
        try:
            tenant_id = self.ensure_tenant(tenant_name)
            resolved_name = (asset_name or "").strip() or f"{asset_id} ({asset_type})"
            payload = {
                "asset_id": asset_id,
                "tenant_id": tenant_id,
                "asset_name": resolved_name,
                "asset_type": asset_type.upper().replace(" ", "_")[:64],
                "status": status.upper().replace(" ", "_")[:32],
                "profile_id": profile_id,
                "operating_context": operating_context,
                "metadata": {
                    "tenant_display": tenant_name,
                    "display_type": asset_type,
                    "display_status": status,
                    "profile_id": profile_id,
                    "operating_context": operating_context,
                    "components": components,
                    "last": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                },
            }
            try:
                self._table("industrial", "assets").upsert(payload).execute()
            except Exception:
                payload.pop("profile_id", None)
                payload.pop("operating_context", None)
                self._table("industrial", "assets").upsert(payload).execute()
            used_ids = set()
            for comp in components:
                base_cid = _slug_id("comp", comp)[:56]
                comp_id = base_cid
                if comp_id in used_ids:
                    comp_id = f"{base_cid[:50]}_{uuid4().hex[:5]}"
                used_ids.add(comp_id)
                self._table("industrial", "components").upsert({
                    "component_id": comp_id,
                    "asset_id": asset_id,
                    "tenant_id": tenant_id,
                    "name": comp,
                    "component_type": "CUSTOM_COMPONENT",
                }).execute()
            self.invalidate_cache("assets")
            return True
        except Exception as exc:
            logger.warning(f"upsert_asset failed: {exc}")
            return False

    def append_asset_components(
        self,
        tenant_id: str,
        asset_id: str,
        new_components: List[str],
        merged_components: List[str],
    ) -> bool:
        if not self._client:
            return False
        try:
            existing_rows = (
                self._table("industrial", "components")
                .select("component_id,name")
                .eq("tenant_id", tenant_id)
                .eq("asset_id", asset_id)
                .execute()
                .data
                or []
            )
            used_ids = {str(r.get("component_id") or "") for r in existing_rows}
            # Ensure pre-existing component names from asset metadata also live as rows if table had none yet
            existing_names_low = {str(r.get("name") or "").strip().lower() for r in existing_rows}
            for comp in merged_components:
                if comp.strip().lower() in existing_names_low:
                    continue
                base_cid = _slug_id("comp", comp)[:56]
                comp_id = base_cid
                while comp_id in used_ids:
                    comp_id = f"{base_cid[:50]}_{uuid4().hex[:5]}"
                used_ids.add(comp_id)
                existing_names_low.add(comp.strip().lower())
                self._table("industrial", "components").insert({
                    "component_id": comp_id,
                    "asset_id": asset_id,
                    "tenant_id": tenant_id,
                    "name": comp,
                    "component_type": "CUSTOM_COMPONENT",
                }).execute()

            asset_res = (
                self._table("industrial", "assets")
                .select("metadata")
                .eq("tenant_id", tenant_id)
                .eq("asset_id", asset_id)
                .limit(1)
                .execute()
                .data
                or []
            )
            meta = dict((asset_res[0].get("metadata") or {}) if asset_res else {})
            meta["components"] = merged_components
            meta["last"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            self._table("industrial", "assets").update({"metadata": meta}).eq("tenant_id", tenant_id).eq("asset_id", asset_id).execute()
            self.invalidate_cache("assets")
            return True
        except Exception as exc:
            logger.warning(f"append_asset_components failed: {exc}")
            return False

    # ── Baselines ─────────────────────────────────────────────────────────────

    def fetch_baseline(self, asset_id: str) -> Optional[Dict[str, Any]]:
        if not self._client:
            return None

        def _load() -> Optional[Dict[str, Any]]:
            try:
                rows = (
                    self._table("industrial", "baseline_versions")
                    .select("*")
                    .eq("asset_id", asset_id)
                    .order("created_at", desc=True)
                    .limit(1)
                    .execute()
                    .data
                ) or []
                if not rows:
                    return None
                r = rows[0]
                rep = r.get("representation") or {}
                raw_ch = rep.get("channels")
                channels: List[Dict[str, Any]] = []
                if isinstance(raw_ch, list):
                    channels = raw_ch
                elif isinstance(raw_ch, dict):
                    for ch_name, ch_info in raw_ch.items():
                        if not isinstance(ch_info, dict):
                            continue
                        band = ""
                        if "loaded_range" in ch_info:
                            lo, hi = ch_info["loaded_range"]
                            band = f"{lo}-{hi} {ch_info.get('unit', '')}".strip()
                        elif "max_safe" in ch_info:
                            band = f"<= {ch_info['max_safe']} {ch_info.get('unit', '')}".strip()
                        channels.append({
                            "channel": ch_name,
                            "value": ch_info.get("nominal", 0.0),
                            "unit": ch_info.get("unit", ""),
                            "band": band,
                        })
                if not channels:
                    channels = [
                        {"channel": "TP2", "value": 9.12, "unit": "bar", "band": "7.5-9.8 bar (LOADED)"},
                        {"channel": "TP3", "value": 9.05, "unit": "bar", "band": "7.5-10.5 bar (LOADED)"},
                        {"channel": "DV_pressure", "value": -0.02, "unit": "bar", "band": "<= 0.50 bar"},
                        {"channel": "Oil_temperature", "value": 56.2, "unit": "degC", "band": "<= 75.0 degC"},
                        {"channel": "Motor_current", "value": 6.02, "unit": "A", "band": "5.0-8.8 A (LOADED)"},
                    ]
                return {
                    "asset_id": asset_id,
                    "baseline_id": r.get("baseline_id") or f"BL-{asset_id}-v1",
                    "profile_id": rep.get("profile_id") or "metropt3_air_compressor",
                    "cycle": int(rep.get("cycle") or r.get("stable_cycles_observed") or 1),
                    "baseline_version": r.get("baseline_version") or "v1",
                    "validity_status": r.get("validity_status") or "VERIFIED",
                    "maturation_stage": r.get("maturity_status") or rep.get("maturation_stage") or "STAGE_2_VERIFIED",
                    "clean_active_windows": int(rep.get("clean_active_windows") or r.get("stable_cycles_observed") or 0),
                    "required_active_windows": int(rep.get("required_active_windows") or 6),
                    "independently_verified": bool(r.get("independently_verified")),
                    "signoff_actor": rep.get("signoff_actor"),
                    "signoff_at": rep.get("signoff_at"),
                    "note": rep.get("note") or r.get("baseline_origin") or "MetroPT-3 reference baseline.",
                    "channels": channels,
                }
            except Exception as exc:
                logger.warning(f"fetch_baseline failed: {exc}")
                return None

        return self._cached_call(f"baseline:{asset_id}", _load, cache_none=True)

    def upsert_baseline(self, tenant_id: str, asset_id: str, cycle: int, channels: List[Dict[str, Any]], note: str) -> Dict[str, Any]:
        version = f"BL-{re.sub(r'[^A-Z0-9]', '', asset_id.upper())}-c{cycle}"
        record = {
            "asset_id": asset_id,
            "cycle": cycle,
            "baseline_version": version,
            "validity_status": "UNVERIFIED_STABILITY",
            "note": note,
            "channels": channels,
        }
        if self._client:
            try:
                self._table("industrial", "baseline_versions").upsert({
                    "baseline_id": f"{version}-{uuid4().hex[:4].upper()}",
                    "tenant_id": tenant_id,
                    "asset_id": asset_id,
                    "baseline_origin": "HANDOVER_RECORDED",
                    "operating_regime": "HANDOVER_REFERENCE",
                    "baseline_version": version,
                    "maturity_status": "MATURING",
                    "validity_status": "UNVERIFIED_STABILITY",
                    "drift_status": "UNKNOWN",
                    "stable_cycles_observed": 1,
                    "independently_verified": False,
                    "representation": {"cycle": cycle, "note": note, "channels": channels},
                }).execute()
                self.invalidate_cache("baseline:")
            except Exception as exc:
                logger.warning(f"upsert_baseline failed: {exc}")
        return record

    # ── Live Telemetry Query from industrial.evidence_streams ─────────────────

    def fetch_real_telemetry(self, asset_id: str, episode: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Reads real TELEMETRY_CYCLE rows from Supabase industrial.evidence_streams dynamically for any dataset profile."""
        if not self._client:
            return None
        cache_key = f"real_telemetry:{asset_id}:{episode or 'default'}"

        def _load() -> Optional[Dict[str, Any]]:
            try:
                q = (
                    self._table("industrial", "evidence_streams")
                    .select("cycle_id,event_time,profile_id,operating_context,canonical_data")
                    .eq("evidence_type", "TELEMETRY_CYCLE")
                    .eq("asset_id", asset_id)
                )
                rows = q.order("cycle_id", desc=True).limit(24).execute().data or []
                if not rows:
                    return None
                first_cdata = rows[0].get("canonical_data") or {}
                first_profile = rows[0].get("profile_id") or first_cdata.get("profile_id") or "metropt3_air_compressor"
                if episode and first_profile == "metropt3_air_compressor":
                    ep_rows = [
                        r for r in rows
                        if ((r.get("canonical_data") or {}).get("source") or {}).get("episode_id") == episode
                        or ((r.get("canonical_data") or {}).get("metadata") or {}).get("episode_id") == episode
                    ]
                    if ep_rows:
                        rows = ep_rows[:12]
                    else:
                        return None
                else:
                    rows = rows[:12]
                rows = list(reversed(rows))

                from .dataset_profile_service import get_dataset_profile_service
                from .operating_context import classify_operating_context

                series: List[Dict[str, Any]] = []
                latest_channels: Dict[str, Any] = {}
                latest_cycle = 1
                latest_context = "LOADED"
                latest_timestamp = None
                wait_flags: List[str] = []
                resolved_episode = episode or "APR_18"
                profile_id = "metropt3_air_compressor"

                for row in rows:
                    cy = int(row.get("cycle_id") or 0)
                    cdata = row.get("canonical_data") or {}
                    profile_id = row.get("profile_id") or cdata.get("profile_id") or profile_id
                    resolved_episode = (
                        (cdata.get("source") or {}).get("episode_id")
                        or (cdata.get("metadata") or {}).get("episode_id")
                        or resolved_episode
                    )
                    meas = cdata.get("measurements") or {}
                    comps = meas.get("components") or {}
                    ctx_info = meas.get("operating_context") or {}
                    if isinstance(ctx_info, dict) and ctx_info.get("operating_context"):
                        latest_context = ctx_info["operating_context"]
                        wait_flags = list(ctx_info.get("wait_restrictions") or [])
                    elif row.get("operating_context") or cdata.get("operating_context"):
                        latest_context = row.get("operating_context") or cdata["operating_context"]

                    flat_vals: Dict[str, Optional[float]] = {}
                    for _comp_name, sensors in comps.items():
                        if not isinstance(sensors, dict):
                            continue
                        for ch_name, stats in sensors.items():
                            if isinstance(stats, dict):
                                val = stats.get("latest") if stats.get("latest") is not None else stats.get("median")
                                flat_vals[ch_name] = round(float(val), 3) if val is not None else None
                                latest_channels[ch_name] = {
                                    "value": flat_vals[ch_name],
                                    "unit": stats.get("unit", ""),
                                }
                    if not wait_flags and flat_vals:
                        wait_flags = classify_operating_context(flat_vals, profile_id=profile_id).wait_restrictions
                    latest_timestamp = row.get("event_time")
                    series.append({
                        "cycle": cy,
                        "timestamp": latest_timestamp,
                        "operating_context": latest_context,
                        "values": flat_vals,
                    })
                    latest_cycle = cy

                prof = get_dataset_profile_service().get_profile(profile_id) or get_dataset_profile_service().get_active_profile()
                nominal_map = {"TP2": 9.12, "TP3": 9.05, "Oil_temperature": 56.2, "Motor_current": 6.02, "DV_pressure": -0.02, "PS1": 155.0, "FS1": 19.2}
                out_channels = []
                for ch, info in latest_channels.items():
                    val = info["value"]
                    if val is None:
                        continue
                    nom = nominal_map.get(ch)
                    delta = round(((val - nom) / abs(nom)) * 100.0, 1) if nom else 0.0
                    out_channels.append({"channel": ch, "value": val, "unit": info["unit"], "delta_pct": delta})

                return {
                    "asset_id": asset_id,
                    "profile_id": prof.profile_id,
                    "episode_id": resolved_episode,
                    "operating_context": latest_context,
                    "wait_restrictions": wait_flags,
                    "cycle": latest_cycle,
                    "timestamp": latest_timestamp,
                    "provenance_group": "APU_PLC_GATEWAY",
                    "source_count": 1,
                    "source_backed_by": f"supabase:industrial.evidence_streams ({asset_id})",
                    "chart_channels": prof.chart_primary_channels,
                    "channels": out_channels,
                    "history_series": series,
                }
            except Exception as exc:
                logger.warning(f"fetch_real_telemetry failed: {exc}")
                return None

        return self._cached_call(cache_key, _load, ttl_seconds=30.0, cache_none=True)

    def count_evidence_streams(self) -> Optional[Dict[str, int]]:
        if not self._client:
            return None

        def _load() -> Optional[Dict[str, int]]:
            try:
                total = self._table("industrial", "evidence_streams").select("id", count="exact").limit(1).execute().count or 0
                return {"total": int(total)}
            except Exception as exc:
                logger.warning(f"count_evidence_streams failed: {exc}")
                return None

        return self._cached_call("evidence_counts", _load)

    # ── Claims ────────────────────────────────────────────────────────────────

    def fetch_claims(self) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None

        def _load() -> Optional[List[Dict[str, Any]]]:
            try:
                rows = self._table("industrial", "claims").select("*").order("created_at", desc=True).execute().data or []
                out = []
                for r in rows:
                    raw_ins_name = str(r.get("assigned_insurer_name") or "")
                    reviewer_email = r.get("assigned_reviewer_email")
                    clean_ins_name = raw_ins_name
                    if not reviewer_email and " · " in raw_ins_name:
                        parts = raw_ins_name.rsplit(" · ", 1)
                        if "@" in parts[1]:
                            clean_ins_name = parts[0].strip()
                            reviewer_email = parts[1].strip().lower()
                    out.append({
                        "claim_id": r["claim_id"],
                        "tenant_id": r.get("tenant_id"),
                        "asset_id": r["asset_id"],
                        "rental_party": r["rental_party"],
                        "component": r["component_name"],
                        "amount_demo_usd": float(r["amount_demo_usd"]),
                        "status": r["status"],
                        "incident_start_time": r.get("incident_start_time"),
                        "incident_end_time": r.get("incident_end_time"),
                        "lead_in_hours": int(r.get("lead_in_hours") or 24),
                        "assigned_insurer_id": r.get("assigned_insurer_id"),
                        "assigned_insurer_name": clean_ins_name or r.get("assigned_insurer_name"),
                        "assigned_reviewer_email": reviewer_email,
                        "baseline_id": r.get("baseline_id"),
                        "replay_scope": r.get("replay_scope") or "CLAIM_WINDOW_ONLY",
                    })
                return out
            except Exception as exc:
                logger.warning(f"fetch_claims failed: {exc}")
                return None

        return self._cached_call("claims", _load)

    def insert_claim(
        self,
        claim_id: str,
        tenant_id: str,
        asset_id: str,
        rental_party: str,
        component_name: str,
        amount_demo_usd: float,
        status: str,
        incident_start_time: Optional[str] = None,
        incident_end_time: Optional[str] = None,
        lead_in_hours: int = 24,
        assigned_insurer_id: Optional[str] = None,
        assigned_insurer_name: Optional[str] = None,
        assigned_reviewer_email: Optional[str] = None,
        baseline_id: Optional[str] = None,
        replay_scope: str = "CLAIM_WINDOW_ONLY",
    ) -> bool:
        if not self._client:
            return False
        try:
            clean_reviewer = assigned_reviewer_email.strip().lower() if assigned_reviewer_email and "@" in assigned_reviewer_email else None
            self._table("industrial", "claims").upsert({
                "claim_id": claim_id,
                "tenant_id": tenant_id,
                "asset_id": asset_id,
                "rental_party": rental_party,
                "component_name": component_name,
                "amount_demo_usd": amount_demo_usd,
                "status": status,
                "incident_start_time": incident_start_time,
                "incident_end_time": incident_end_time,
                "lead_in_hours": lead_in_hours,
                "assigned_insurer_id": assigned_insurer_id,
                "assigned_insurer_name": assigned_insurer_name or assigned_insurer_id,
                "assigned_reviewer_email": clean_reviewer,
                "baseline_id": baseline_id,
                "replay_scope": replay_scope,
            }).execute()
            self.invalidate_cache("claims")
            return True
        except Exception as exc:
            logger.warning(f"insert_claim failed: {exc}")
            return False

    # ── Action Standards ──────────────────────────────────────────────────────

    def fetch_action_standards(self) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None

        def _load() -> Optional[List[Dict[str, Any]]]:
            try:
                return self._table("industrial", "action_standards").select("*").execute().data or []
            except Exception as exc:
                logger.warning(f"fetch_action_standards failed: {exc}")
                return None

        return self._cached_call("action_standards", _load)

    def upsert_action_standard(self, item: Dict[str, Any]) -> bool:
        if not self._client:
            return False
        try:
            self._table("industrial", "action_standards").upsert(item).execute()
            self.invalidate_cache("action_standards")
            return True
        except Exception as exc:
            logger.warning(f"upsert_action_standard failed: {exc}")
            return False

    # ── Linked Events (Outcomes, Operator Decisions, Insurer Notes) ───────────

    def fetch_linked_events(self, record_id: Optional[str] = None) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None
        cache_key = f"linked_events:{record_id or 'all'}"

        def _load() -> Optional[List[Dict[str, Any]]]:
            try:
                q = self._table("industrial", "linked_events").select("*")
                if record_id:
                    q = q.eq("record_id", record_id)
                return q.order("recorded_at", desc=False).execute().data or []
            except Exception as exc:
                logger.warning(f"fetch_linked_events failed: {exc}")
                return None

        return self._cached_call(cache_key, _load, ttl_seconds=30.0)

    def insert_linked_event(self, event_id: str, record_id: str, event_type: str, detail: str, recorded_by: str) -> bool:
        if not self._client:
            return False
        try:
            self._table("industrial", "linked_events").upsert({
                "event_id": event_id,
                "record_id": record_id,
                "event_type": event_type,
                "detail": detail,
                "recorded_by": recorded_by,
            }).execute()
            self.invalidate_cache("linked_events:")
            return True
        except Exception as exc:
            logger.warning(f"insert_linked_event failed: {exc}")
            return False

    def insert_canonical_outcome(
        self,
        *,
        tenant_id: str,
        asset_id: str,
        component_id: str,
        cycle_id: Optional[int],
        observation_time: str,
        ground_truth_state: str,
        ground_truth_score: float,
        is_failure: bool,
        source: str,
        outcome_id: Optional[str] = None,
    ) -> bool:
        """Upsert confirmed post-incident outcome into isolated `outcomes.canonical_outcomes`."""
        if not self._client:
            return False
        try:
            resolved_id = outcome_id or str(
                uuid5(
                    NAMESPACE_URL,
                    f"{tenant_id}:{asset_id}:{observation_time}:{ground_truth_state}:{source}",
                )
            )
            self._table("outcomes", "canonical_outcomes").upsert({
                "id": resolved_id,
                "tenant_id": tenant_id[:64],
                "asset_id": asset_id[:128],
                "component_id": component_id[:128],
                "cycle_id": cycle_id,
                "observation_time": observation_time,
                "ground_truth_state": ground_truth_state[:64],
                "ground_truth_score": float(ground_truth_score),
                "is_failure": bool(is_failure),
                "source": source[:64],
            }).execute()
            return True
        except Exception as exc:
            logger.warning(f"insert_canonical_outcome failed: {exc}")
            return False

    def fetch_canonical_outcomes(
        self,
        tenant_id: Optional[str] = None,
        asset_id: Optional[str] = None,
    ) -> Optional[List[Dict[str, Any]]]:
        """Read-only fetch of quarantined post-incident outcomes (never read by AuthorityEngine)."""
        if not self._client:
            return None
        try:
            q = self._table("outcomes", "canonical_outcomes").select("*")
            if tenant_id:
                q = q.eq("tenant_id", tenant_id)
            if asset_id:
                q = q.eq("asset_id", asset_id)
            return q.order("observation_time", desc=False).execute().data or []
        except Exception as exc:
            logger.warning(f"fetch_canonical_outcomes failed: {exc}")
            return None

    def fetch_baseline_versions(self, asset_id: Optional[str] = None) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None
        try:
            q = self._table("industrial", "baseline_versions").select("*")
            if asset_id:
                q = q.eq("asset_id", asset_id)
            return q.order("created_at", desc=False).execute().data or []
        except Exception as exc:
            logger.warning(f"fetch_baseline_versions failed: {exc}")
            return None


    # ── Auth, Invites, Password Resets & Insurer Orgs ─────────────────────────

    def fetch_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        if not self._client:
            return None
        target = email.strip().lower()
        cache_key = f"user_auth:{target}"

        def _load() -> Optional[Dict[str, Any]]:
            try:
                cols = "id,user_id,email,full_name,role,tenant_id,user_scope,insurer_org_id,password_hash,status,last_login_at,permissions"
                rows = self._table("platform", "users_roles").select(cols).eq("user_id", target).limit(1).execute().data or []
                if not rows:
                    rows = self._table("platform", "users_roles").select(cols).eq("email", target).limit(1).execute().data or []
                if not rows:
                    return None
                r = rows[0]
                perms = r.get("permissions") if isinstance(r.get("permissions"), dict) else {}
                row_email = str(r.get("email") or perms.get("email") or r.get("user_id") or "").strip().lower()
                role = str(r.get("role") or "operator")
                return {
                    "id": str(r.get("id") or ""),
                    "user_id": r.get("user_id"),
                    "email": row_email,
                    "full_name": r.get("full_name") or perms.get("name") or row_email.split("@")[0],
                    "role": role,
                    "tenant_id": r.get("tenant_id"),
                    "user_scope": r.get("user_scope") or ("PLATFORM_INTERNAL" if role == "admin" else "TENANT_SCOPED"),
                    "insurer_org_id": r.get("insurer_org_id") or perms.get("insurer_org_id"),
                    "password_hash": r.get("password_hash"),
                    "status": str(r.get("status") or perms.get("status") or "ACTIVE").upper(),
                    "last_login_at": r.get("last_login_at"),
                }
            except Exception as exc:
                logger.warning(f"fetch_user_by_email failed: {exc}")
                return None

        return self._cached_call(cache_key, _load)

    def update_user_password(self, email: str, password_hash: str) -> bool:
        if not self._client:
            return False
        try:
            self._table("platform", "users_roles").update({
                "password_hash": password_hash,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }).eq("user_id", email.strip().lower()).execute()
            self.invalidate_cache("users", f"user_auth:{email.strip().lower()}")
            return True
        except Exception as exc:
            logger.warning(f"update_user_password failed: {exc}")
            return False

    def touch_user_login(self, email: str) -> None:
        if not self._client:
            return
        try:
            self._table("platform", "users_roles").update({
                "last_login_at": datetime.now(timezone.utc).isoformat(),
            }).eq("user_id", email.strip().lower()).execute()
            self.invalidate_cache("users", f"user_auth:{email.strip().lower()}")
        except Exception as exc:
            logger.warning(f"touch_user_login failed: {exc}")

    def create_invite(self, row: Dict[str, Any]) -> bool:
        if not self._client:
            return False
        try:
            norm_email = str(row.get("email") or "").strip().lower()
            if norm_email:
                try:
                    self._table("platform", "user_invites").update({"status": "REVOKED"}).eq("email", norm_email).eq("status", "PENDING").execute()
                except Exception as rev_exc:
                    logger.warning(f"revoke prior invites failed for {norm_email}: {rev_exc}")
            self._table("platform", "user_invites").insert(row).execute()
            self.invalidate_cache("users", f"user_auth:{norm_email}")
            return True
        except Exception as exc:
            logger.warning(f"create_invite failed: {exc}")
            return False

    def list_invites(self) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None
        try:
            return (
                self._table("platform", "user_invites")
                .select("*")
                .order("created_at", desc=True)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            logger.warning(f"list_invites failed: {exc}")
            return None

    def fetch_invite_by_token_hash(self, token_hash: str) -> Optional[Dict[str, Any]]:
        if not self._client:
            return None
        try:
            rows = (
                self._table("platform", "user_invites")
                .select("*")
                .eq("token_hash", token_hash)
                .limit(1)
                .execute()
                .data
                or []
            )
            return rows[0] if rows else None
        except Exception as exc:
            logger.warning(f"fetch_invite_by_token_hash failed: {exc}")
            return None

    def mark_invite_accepted(self, invite_id: str) -> bool:
        if not self._client:
            return False
        try:
            self._table("platform", "user_invites").update({
                "status": "ACCEPTED",
                "accepted_at": datetime.now(timezone.utc).isoformat(),
            }).eq("invite_id", invite_id).execute()
            return True
        except Exception as exc:
            logger.warning(f"mark_invite_accepted failed: {exc}")
            return False

    def create_password_reset(self, row: Dict[str, Any]) -> bool:
        if not self._client:
            return False
        try:
            self._table("platform", "password_resets").insert(row).execute()
            return True
        except Exception as exc:
            logger.warning(f"create_password_reset failed: {exc}")
            return False

    def fetch_reset_by_token_hash(self, token_hash: str) -> Optional[Dict[str, Any]]:
        if not self._client:
            return None
        try:
            rows = (
                self._table("platform", "password_resets")
                .select("*")
                .eq("token_hash", token_hash)
                .limit(1)
                .execute()
                .data
                or []
            )
            return rows[0] if rows else None
        except Exception as exc:
            logger.warning(f"fetch_reset_by_token_hash failed: {exc}")
            return None

    def mark_reset_used(self, reset_id: str) -> bool:
        if not self._client:
            return False
        try:
            self._table("platform", "password_resets").update({
                "status": "USED",
                "used_at": datetime.now(timezone.utc).isoformat(),
            }).eq("reset_id", reset_id).execute()
            return True
        except Exception as exc:
            logger.warning(f"mark_reset_used failed: {exc}")
            return False

    def fetch_insurers(self) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None

        def _load() -> Optional[List[Dict[str, Any]]]:
            try:
                rows = self._table("platform", "tenants").select("*").order("created_at").execute().data or []
                out: List[Dict[str, Any]] = []
                for r in rows:
                    meta = r.get("metadata") if isinstance(r.get("metadata"), dict) else {}
                    domain = str(r.get("domain") or "")
                    industry = str(meta.get("industry") or domain or "Equipment Insurance")
                    if str(r["tenant_id"]).startswith("INS-"):
                        out.append({
                            "insurer_org_id": r["tenant_id"],
                            "name": r["name"],
                            "industry": industry,
                            "status": r.get("status") or "ACTIVE",
                        })
                return out
            except Exception as exc:
                logger.warning(f"fetch_insurers failed: {exc}")
                return None

        return self._cached_call("insurers", _load)

    def upsert_insurer(self, insurer_org_id: str, name: str, industry: str = "Equipment Insurance", status: str = "ACTIVE") -> bool:
        if not self._client:
            return False
        try:
            domain = re.sub(r"[^A-Z0-9]+", "_", industry.upper()).strip("_") or "EQUIPMENT_INSURANCE"
            self._table("platform", "tenants").upsert(
                {
                    "tenant_id": insurer_org_id,
                    "name": name,
                    "domain": domain[:64],
                    "status": status.upper()[:32],
                    "metadata": {"industry": industry, "role": "insurer"},
                },
                on_conflict="tenant_id",
            ).execute()
            self.invalidate_cache("insurers", "tenants")
            return True
        except Exception as exc:
            logger.warning(f"upsert_insurer failed: {exc}")
            return False

    def fetch_evidence_streams_in_window(
        self,
        asset_id: str,
        start_iso: Optional[str] = None,
        end_iso: Optional[str] = None,
        limit: int = 500,
    ) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None
        cache_key = f"evidence_window:{asset_id}:{start_iso or ''}:{end_iso or ''}:{limit}"

        def _load() -> Optional[List[Dict[str, Any]]]:
            try:
                q = (
                    self._table("industrial", "evidence_streams")
                    .select("*")
                    .eq("asset_id", asset_id)
                    .order("event_time", desc=False)
                    .limit(limit)
                )
                if start_iso:
                    q = q.gte("event_time", start_iso)
                if end_iso:
                    q = q.lte("event_time", end_iso)
                return q.execute().data or []
            except Exception as exc:
                logger.warning(f"fetch_evidence_streams_in_window failed: {exc}")
                return None

        return self._cached_call(cache_key, _load, ttl_seconds=45.0)

    def insert_evidence_windows(self, rows: List[Dict[str, Any]]) -> bool:
        if not self._client or not rows:
            return False
        try:
            for start in range(0, len(rows), 250):
                self._table("industrial", "evidence_streams").insert(rows[start : start + 250]).execute()
            self.invalidate_cache("evidence_counts", "real_telemetry:", "evidence_window:")
            return True
        except Exception:
            ok = False
            for r in rows:
                try:
                    existing = (
                        self._table("industrial", "evidence_streams")
                        .select("id")
                        .eq("tenant_id", r["tenant_id"])
                        .eq("asset_id", r["asset_id"])
                        .eq("cycle_id", r["cycle_id"])
                        .limit(1)
                        .execute()
                        .data
                    )
                    if existing:
                        self._table("industrial", "evidence_streams").update(r).eq("id", existing[0]["id"]).execute()
                    else:
                        self._table("industrial", "evidence_streams").insert(r).execute()
                    ok = True
                except Exception as inner:
                    logger.warning(f"insert_evidence_windows row failed: {inner}")
            if ok:
                self.invalidate_cache("evidence_counts", "real_telemetry:", "evidence_window:")
            return ok

    def fetch_decisions(
        self,
        tenant_id: Optional[str] = None,
        asset_id: Optional[str] = None,
        limit: int = 250,
    ) -> Optional[List[Dict[str, Any]]]:
        if not self._client:
            return None
        try:
            q = (
                self._table("industrial", "decisions")
                .select("*")
                .order("created_at", desc=False)
                .limit(limit)
            )
            if tenant_id:
                q = q.eq("tenant_id", tenant_id)
            if asset_id:
                q = q.eq("asset_id", asset_id)
            return q.execute().data or []
        except Exception as exc:
            logger.warning(f"fetch_decisions failed: {exc}")
            return None

    def upsert_dataset_profile(self, profile_dict: Dict[str, Any]) -> bool:
        if not self._client:
            return False
        try:
            row = {
                "profile_id": profile_dict["profile_id"],
                "display_name": profile_dict["display_name"],
                "asset_class": profile_dict["asset_class"],
                "adapter_key": profile_dict.get("adapter_key") or "dynamic_csv",
                "schema_version": profile_dict.get("schema_version") or "canonical_observation.v1",
                "channels_json": profile_dict.get("channels_json") or [],
                "operating_modes_json": profile_dict.get("operating_modes_json") or ["LOADED", "UNLOADED", "OFFLINE"],
                "default_thresholds_json": profile_dict.get("default_thresholds_json") or {},
                "window_config_json": profile_dict.get("window_config_json") or {},
                "chart_primary_channels_json": profile_dict.get("chart_primary_channels_json") or [],
                "action_standard_ids_json": profile_dict.get("action_standard_ids_json") or ["STD-COMP-INSP-v1", "STD-COMP-CONT-v1"],
                "provisional_notes": profile_dict.get("provisional_notes") or "",
                "status": profile_dict.get("status") or "STANDBY",
                "is_active": bool(profile_dict.get("is_active", False)),
                "source_type": profile_dict.get("source_type") or "CUSTOM_CSV",
                "created_by": profile_dict.get("created_by"),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            self._table("platform", "dataset_profiles").upsert(
                row,
                on_conflict="profile_id",
            ).execute()
            return True
        except Exception as exc:
            logger.warning(f"upsert_dataset_profile failed: {exc}")
            return False

    def find_ingested_csv_by_hash(self, tenant_id: str, csv_sha256: str) -> Optional[Dict[str, Any]]:
        if not self._client or not csv_sha256:
            return None
        try:
            rows = (
                self._table("industrial", "evidence_streams")
                .select("asset_id,raw_file_name,canonical_data")
                .eq("tenant_id", tenant_id)
                .eq("evidence_type", "TELEMETRY_CYCLE")
                .execute()
                .data
                or []
            )
            for r in rows:
                cdata = r.get("canonical_data") or {}
                if cdata.get("raw_csv_sha256") == csv_sha256:
                    return {
                        "asset_id": r.get("asset_id"),
                        "raw_file_name": r.get("raw_file_name"),
                    }
            return None
        except Exception as exc:
            logger.warning(f"find_ingested_csv_by_hash failed: {exc}")
            return None


_sb_instance: Optional[SupabaseWorkspaceClient] = None


def get_supabase_workspace_client() -> SupabaseWorkspaceClient:
    global _sb_instance
    if _sb_instance is None:
        _sb_instance = SupabaseWorkspaceClient()
    return _sb_instance
