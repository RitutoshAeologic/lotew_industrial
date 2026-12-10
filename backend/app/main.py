"""
Lotew Industrial Core Backend Application.
Standalone FastAPI service for multi-rate telemetry and documentary evidence ingestion.
Complies 100% with platform separation and zero-database-bloat rules.
"""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api.v1.auth import router as auth_router
from .api.v1.evidence import router as evidence_router
from .api.v1.replay import get_pipeline_service, router as replay_router
from .api.v1.workspace import router as workspace_router
from .core.config import get_settings
from .models.canonical import HealthResponse
from .services.dataset_profile_service import get_dataset_profile_service
from .services.ttl_sweeper import run_ttl_sweeper_loop

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("lotew.industrial.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if settings.ENVIRONMENT.lower() == "production" and "dev-jwt-secret" in settings.JWT_SECRET_KEY:
        raise RuntimeError(
            "Unsafe JWT_SECRET_KEY in production. Configure a strong JWT_SECRET_KEY environment variable."
        )
    metro_path = settings.get_metropt_data_path()
    has_metro = (metro_path / "episodes" / "apr_18.csv").exists() or (metro_path / "MetroPT3(AirCompressor).csv").exists()

    logger.info("=" * 70)
    logger.info("🚀 INITIALIZING LOTEW INDUSTRIAL CORE ENGINE (lotew-industrial)")
    logger.info(f"   • Service: {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info(f"   • Active Profile: {settings.ACTIVE_DATASET_PROFILE}")
    logger.info(f"   • MetroPT-3 Path: {metro_path.resolve()} ({'YES' if has_metro else 'MISSING'})")
    logger.info(f"   • Background TTL Sweeper: {'ENABLED' if settings.ENABLE_TTL_SWEEPER else 'DISABLED (Test/Idle Guardrail)'}")
    logger.info(f"   • Object Storage: Supabase '{settings.STORAGE_BUCKET}' with local fallback")
    logger.info("=" * 70)

    sweeper_task = None
    if settings.ENABLE_TTL_SWEEPER:
        pipeline = get_pipeline_service()
        sweeper_task = asyncio.create_task(run_ttl_sweeper_loop(pipeline, interval_seconds=30))

    yield

    if sweeper_task is not None:
        sweeper_task.cancel()
        try:
            await sweeper_task
        except asyncio.CancelledError:
            pass
    logger.info("Shutting down Lotew Industrial Core Engine.")


settings = get_settings()

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=settings.APP_DESCRIPTION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── Cross-Origin Resource Sharing (CORS) ──────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(auth_router)
app.include_router(evidence_router)
app.include_router(replay_router)
app.include_router(workspace_router)


# ── Health Endpoints ──────────────────────────────────────────────────────────
@app.get("/health", response_model=HealthResponse, tags=["Health"])
@app.get("/api/v1/industrial/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    active_profile = get_dataset_profile_service().get_active_profile()
    if active_profile.adapter_key == "metropt3":
        metro_path = settings.get_metropt_data_path()
        has_dataset = (metro_path / "episodes" / "apr_18.csv").exists() or (metro_path / "MetroPT3(AirCompressor).csv").exists()
        cycles_count = 300 if has_dataset else 0
    else:
        data_path = settings.get_hydraulic_data_path()
        has_dataset = (data_path / "PS1.txt").exists() if data_path else False
        cycles_count = 2205 if has_dataset else 0

    return HealthResponse(
        status="HEALTHY",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        dataset_available=has_dataset,
        cycles_count=cycles_count,
        storage_mode="SUPABASE_AND_LOCAL" if settings.SUPABASE_URL else "LOCAL_MIRROR",
        timestamp=datetime.now(timezone.utc),
    )


# ── Static Frontend Serving (React Vite dist preferred, Flutter fallback + SPA routing) ──
_frontend_root = Path(__file__).resolve().parent.parent.parent / "frontend"
_react_dist = _frontend_root / "dist"
_flutter_dist = _frontend_root / "build" / "web"
frontend_dist = _react_dist if (_react_dist.exists() and (_react_dist / "index.html").exists()) else _flutter_dist

if frontend_dist.exists() and (frontend_dist / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=str(frontend_dist / "assets")), name="frontend_assets") if (frontend_dist / "assets").exists() else None

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path == "health":
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Not found")
        candidate = frontend_dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(frontend_dist / "index.html"))

    logger.info(f"   • Frontend Distribution mounted with SPA fallback: {frontend_dist}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=True)

