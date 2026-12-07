"""
Lotew Industrial Core Backend Application.
Standalone FastAPI service for multi-rate telemetry and documentary evidence ingestion.
Complies 100% with platform separation and zero-database-bloat rules.
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api.v1.evidence import router as evidence_router
from .api.v1.replay import router as replay_router
from .api.v1.workspace import router as workspace_router
from .core.config import get_settings
from .models.canonical import HealthResponse

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("lotew.industrial.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    data_path = settings.get_hydraulic_data_path()
    has_dataset = (data_path / "PS1.txt").exists() if data_path else False

    logger.info("=" * 70)
    logger.info("🚀 INITIALIZING LOTEW INDUSTRIAL CORE ENGINE (lotew-industrial)")
    logger.info(f"   • Service: {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info(f"   • Anchor Epoch: {settings.ANCHOR_EPOCH}")
    logger.info(f"   • Dataset Path: {data_path.resolve() if data_path else 'None'}")
    logger.info(f"   • Dataset Present: {'✓ YES (2,205 cycles)' if has_dataset else '⚠ FALLBACK SYNTHETIC'}")
    logger.info(f"   • Object Storage: Supabase '{settings.STORAGE_BUCKET}' with local fallback")
    logger.info("=" * 70)
    yield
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
# Enables Flutter Web running on Chrome to communicate without browser SOP restrictions
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(evidence_router)
app.include_router(replay_router)
app.include_router(workspace_router)


# ── Health Endpoints ──────────────────────────────────────────────────────────
@app.get("/health", response_model=HealthResponse, tags=["Health"])
@app.get("/api/v1/industrial/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    data_path = settings.get_hydraulic_data_path()
    has_dataset = (data_path / "PS1.txt").exists() if data_path else False

    return HealthResponse(
        status="HEALTHY",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        dataset_available=has_dataset,
        cycles_count=2205 if has_dataset else 0,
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

