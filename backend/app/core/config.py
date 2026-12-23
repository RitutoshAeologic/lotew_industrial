"""
Application Configuration for Lotew Industrial Backend.
Includes the canonical Anchor Epoch, storage settings, and tenancy definitions.
"""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


_ROOT_ENV = str(Path(__file__).resolve().parents[3] / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_ROOT_ENV, ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application Metadata ───────────────────────────────────────────────────
    APP_NAME: str = "Lotew Industrial Core Engine"
    APP_VERSION: str = "1.0.0"
    APP_DESCRIPTION: str = "Standalone high-integrity industrial telemetry and documentary evidence ingestion service."
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # ── Server ────────────────────────────────────────────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    API_V1_PREFIX: str = "/api/v1/industrial"

    # ── CORS ──────────────────────────────────────────────────────────────────
    CORS_ORIGINS: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173,http://localhost:8000",
        validation_alias="CORS_ORIGINS",
    )

    @property
    def cors_origins_list(self) -> List[str]:
        origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip() and origin.strip() != "*"]
        return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]

    # ── Non-Negotiable Time Architecture (Anchor Epoch) ───────────────────────
    # Synchronizes discrete 60-second operational cycles with real-world maintenance logs
    ANCHOR_EPOCH: str = "2024-01-01T00:00:00.000Z"
    CYCLE_DURATION_SECONDS: int = 60
    TOTAL_AVAILABLE_CYCLES: int = 2205

    # ── Storage Tiering (Supabase & Local Parquet Fallback) ────────────────────
    STORAGE_BUCKET: str = "industrial-raw"
    LOCAL_STORAGE_DIR: str = "storage/industrial-raw"
    SUPABASE_URL: str = Field(default="", validation_alias="SUPABASE_URL")
    SUPABASE_KEY: str = Field(default="", validation_alias="SUPABASE_KEY")
    SUPABASE_SERVICE_ROLE_KEY: str = Field(default="", validation_alias="SUPABASE_SERVICE_ROLE_KEY")
    SUPABASE_ANON_KEY: str = Field(default="", validation_alias="SUPABASE_ANON_KEY")
    SUPABASE_SECRET_KEY: str = Field(default="", validation_alias="SUPABASE_SECRET_KEY")
    DATABASE_URL: str = Field(default="", validation_alias="DATABASE_URL")

    @property
    def clean_supabase_url(self) -> str:
        """Strip trailing /rest/v1 or /rest/v1/ to produce clean project base URL."""
        url = self.SUPABASE_URL.strip().rstrip("/")
        if url.endswith("/rest/v1"):
            url = url[:-8]
        return url

    @property
    def active_supabase_key(self) -> str:
        """Prefer Service Role Key for server-side persistence, fallback to SUPABASE_KEY."""
        return self.SUPABASE_SERVICE_ROLE_KEY or self.SUPABASE_KEY or self.SUPABASE_ANON_KEY

    # ── Dataset & Engine Controls ─────────────────────────────────────────────
    ACTIVE_DATASET_PROFILE: str = Field(
        default="metropt3_air_compressor",
        validation_alias="ACTIVE_DATASET_PROFILE",
    )
    ENABLE_TTL_SWEEPER: bool = Field(
        default=False,
        validation_alias="ENABLE_TTL_SWEEPER",
    )
    ENABLE_SANDBOX_CONTROLS: bool = Field(
        default=False,
        validation_alias="ENABLE_SANDBOX_CONTROLS",
    )
    METROPT_DATA_DIR: str = Field(
        default="",
        validation_alias="METROPT_DATA_DIR",
    )
    SEED_DEMO_DATA: bool = Field(
        default=True,
        validation_alias="SEED_DEMO_DATA",
    )

    # ── Invite-Only JWT Authentication & Role Access ───────────────────────────
    JWT_SECRET_KEY: str = Field(
        default="lotew-industrial-dev-jwt-secret-rotate-in-prod-8492a71f3b",
        validation_alias="JWT_SECRET_KEY",
    )
    JWT_ALGORITHM: str = Field(default="HS256", validation_alias="JWT_ALGORITHM")
    JWT_EXPIRE_HOURS: int = Field(default=12, validation_alias="JWT_EXPIRE_HOURS")
    INVITE_EXPIRE_HOURS: int = Field(default=72, validation_alias="INVITE_EXPIRE_HOURS")
    APP_PUBLIC_URL: str = Field(default="http://localhost:5173", validation_alias="APP_PUBLIC_URL")

    # ── Gmail / SMTP Invite & Reset Mail Delivery ──────────────────────────────
    SMTP_ENABLED: bool = Field(default=True, validation_alias="SMTP_ENABLED")
    SMTP_HOST: str = Field(default="smtp.gmail.com", validation_alias="SMTP_HOST")
    SMTP_PORT: int = Field(default=587, validation_alias="SMTP_PORT")
    SMTP_USERNAME: str = Field(default="", validation_alias="SMTP_USERNAME")
    SMTP_PASSWORD: str = Field(default="", validation_alias="SMTP_PASSWORD")
    SMTP_FROM_NAME: str = Field(default="Lotew Industrial Governance", validation_alias="SMTP_FROM_NAME")
    SMTP_FROM_EMAIL: str = Field(default="", validation_alias="SMTP_FROM_EMAIL")

    # ── Dataset Location ──────────────────────────────────────────────────────
    # Searches relative to project root or workspace
    HYDRAULIC_DATA_DIR: str = Field(
        default="",
        validation_alias="HYDRAULIC_DATA_DIR"
    )

    def get_metropt_data_path(self) -> Path:
        """Resolve the path to the UCI MetroPT-3 dataset directory."""
        if self.METROPT_DATA_DIR:
            p = Path(self.METROPT_DATA_DIR)
            if p.exists():
                return p
        backend_root = Path(__file__).resolve().parent.parent.parent
        local_metro = backend_root / "data" / "metropt"
        return local_metro

    def get_hydraulic_data_path(self) -> Path:
        """Resolve the path to the 17 UCI hydraulic sensor files."""
        if self.HYDRAULIC_DATA_DIR:
            p = Path(self.HYDRAULIC_DATA_DIR)
            if p.exists():
                return p

        # Priority 1: Local industrial rig mounted data directory
        backend_root = Path(__file__).resolve().parent.parent.parent
        local_hydraulic = backend_root / "data" / "hydraulic"
        if local_hydraulic.exists() and (local_hydraulic / "PS1.txt").exists():
            return local_hydraulic

        # Priority 2: Fallback candidates
        candidates = [
            Path("/Users/ritutosh/StudioProjects/lotew_backend/data/hydraulic"),
            Path.cwd() / "data" / "hydraulic",
            Path(__file__).resolve().parents[4] / "data" / "hydraulic",
            Path(__file__).resolve().parents[3] / "data" / "hydraulic",
        ]
        for candidate in candidates:
            if candidate.exists() and (candidate / "PS1.txt").exists():
                return candidate

        return local_hydraulic


@lru_cache()
def get_settings() -> Settings:
    return Settings()

