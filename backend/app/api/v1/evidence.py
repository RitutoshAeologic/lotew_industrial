"""
Industrial Evidence Ingestion Endpoints.
Matches Flutter Web DioClient and ApiEndpoints with 100% precision.
"""

from datetime import datetime
from functools import lru_cache
import logging
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from ...models.canonical import EvidenceItem, IngestCycleRequest, IngestRangeRequest
from ...services.auth_service import AuthUser, get_current_user, require_roles
from ...services.evidence_service import EvidenceService
from ...services.supabase_store import get_supabase_workspace_client

logger = logging.getLogger("lotew.industrial.api.evidence")
router = APIRouter(
    prefix="/api/v1/industrial/evidence",
    tags=["Evidence Ingestion"],
    dependencies=[Depends(get_current_user)],
)


_FALLBACK_EVIDENCE_CLAIMS = [
    {"claim_id": "CLM-APUTRN01-2020-04", "tenant_id": "metro_porto", "asset_id": "APU-TRN-01", "assigned_insurer_id": "INS-METRO-01"},
    {"claim_id": "CLM-APUTRN01-2020-07", "tenant_id": "metro_porto", "asset_id": "APU-TRN-01", "assigned_insurer_id": "INS-IBERIA-02"},
    {"claim_id": "CLM-APUTRN01-2020-06", "tenant_id": "metro_porto", "asset_id": "APU-TRN-01", "assigned_insurer_id": "INS-EURO-03"},
]


def _insurer_can_access_claim_row(claim: dict, user: AuthUser) -> bool:
    if not user.insurer_org_id or claim.get("assigned_insurer_id") != user.insurer_org_id:
        return False
    reviewer = str(claim.get("assigned_reviewer_email") or "").strip().lower()
    if reviewer and reviewer != user.email.strip().lower():
        return False
    return True


def _assert_evidence_access(
    user: AuthUser,
    tenant_id: str,
    asset_id: Optional[str] = None,
) -> None:
    """Enforces tenant, operator-assignment, and fail-closed insurer-claim scoping across evidence endpoints."""
    if user.role == "admin":
        return
    if user.role == "insurer":
        sb = get_supabase_workspace_client()
        fetched = sb.fetch_claims() if sb.connected else None
        claims = _FALLBACK_EVIDENCE_CLAIMS if fetched is None else fetched
        assigned = [c for c in claims if _insurer_can_access_claim_row(c, user)]
        if not assigned:
            raise HTTPException(
                status_code=403,
                detail="Access denied: no claims assigned to your insurer account.",
            )
        allowed_tenants = {str(c.get("tenant_id") or "metro_porto") for c in assigned}
        if tenant_id not in allowed_tenants:
            raise HTTPException(
                status_code=403,
                detail=f"Access denied for tenant '{tenant_id}'.",
            )
        if asset_id and asset_id not in {c.get("asset_id") for c in assigned}:
            raise HTTPException(
                status_code=403,
                detail=f"Access denied: insurer not assigned to asset '{asset_id}'.",
            )
        return
    if user.tenant_id and tenant_id != user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail=f"Access denied for tenant '{tenant_id}'.",
        )
    if user.role == "operator" and asset_id:
        from .workspace import _assert_asset_access, get_workspace_store

        _assert_asset_access(user, asset_id, get_workspace_store())


@lru_cache()
def get_evidence_service() -> EvidenceService:
    return EvidenceService()


@router.post("/upload-pdf", response_model=EvidenceItem, summary="Upload PDF Documentary Evidence")
async def upload_pdf(
    file: UploadFile = File(..., description="PDF Maintenance inspection log or invoice"),
    tenant_id: str = Form(..., description="Multi-tenant identifier"),
    asset_id: str = Form(..., description="Asset identifier"),
    component_id: Optional[str] = Form(None, description="Optional target component (e.g. pump, cooler)"),
    incident_date: Optional[str] = Form(None, description="ISO-8601 incident timestamp"),
    proposed_action: Optional[str] = Form(None, description="Technician proposed maintenance action"),
    notes: Optional[str] = Form(None, description="Engineering commentary"),
    evidence_service: EvidenceService = Depends(get_evidence_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),  # "inspector" commented out until client requests it
):
    """
    Ingests PDF documentary evidence:
    - Computes cryptographic SHA-256
    - Extracts text & dates via pypdf
    - Tiered storage: stores binary in Object Storage (industrial-raw)
    - Records CanonicalObservation v1 in DB
    """
    _assert_evidence_access(current_user, tenant_id, asset_id)
    try:
        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        parsed_incident_date: Optional[datetime] = None
        if incident_date:
            try:
                parsed_incident_date = datetime.fromisoformat(incident_date.replace("Z", "+00:00"))
            except Exception:
                logger.warning(f"Failed to parse incident_date string '{incident_date}'.")

        item = evidence_service.ingest_pdf_document(
            file_bytes=file_bytes,
            file_name=file.filename or "uploaded_document.pdf",
            tenant_id=tenant_id,
            asset_id=asset_id,
            component_id=component_id,
            incident_date=parsed_incident_date,
            proposed_action=proposed_action,
            notes=notes,
        )
        return item
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error ingesting PDF: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to process PDF: {str(e)}")


@router.post("/upload-csv", response_model=EvidenceItem, summary="Upload Multi-Sensor CSV Telemetry")
async def upload_csv(
    file: UploadFile = File(..., description="Continuous industrial CSV telemetry log"),
    tenant_id: str = Form(..., description="Multi-tenant identifier"),
    asset_id: str = Form(..., description="Asset identifier"),
    component_id: Optional[str] = Form(None, description="Optional target component"),
    evidence_service: EvidenceService = Depends(get_evidence_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),  # "inspector" commented out until client requests it
):
    """
    Ingests continuous multi-sensor CSV telemetry:
    - High-performance Polars extraction
    - ZSTD Parquet tiered storage
    - Median / MAD / Min / Max statistical canonicalization
    """
    _assert_evidence_access(current_user, tenant_id, asset_id)
    try:
        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Uploaded CSV file is empty.")

        item = evidence_service.ingest_csv_telemetry(
            file_bytes=file_bytes,
            file_name=file.filename or "telemetry.csv",
            tenant_id=tenant_id,
            asset_id=asset_id,
            component_id=component_id,
        )
        return item
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error ingesting CSV: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to process CSV: {str(e)}")


@router.post(
    "/submit-observation",
    summary="Submit Operator Field Observation, Reading, Photo, Document, Service Record, or Incident Report",
)
async def submit_operator_observation(
    tenant_id: Optional[str] = Form(None),
    asset_id: str = Form(...),
    submission_type: str = Form("OBSERVATION"),
    notes: str = Form(""),
    component_id: Optional[str] = Form(None),
    reading_channel: Optional[str] = Form(None),
    reading_value: Optional[float] = Form(None),
    reading_unit: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    evidence_service: EvidenceService = Depends(get_evidence_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),
):
    """Routes operator/yard field submissions through Quality Gate validation for assigned assets."""
    resolved_tenant = (tenant_id or "").strip() or current_user.tenant_id or "metro_porto"
    _assert_evidence_access(current_user, resolved_tenant, asset_id)
    file_bytes: Optional[bytes] = None
    file_name: Optional[str] = None
    if file is not None:
        file_bytes = await file.read()
        file_name = file.filename
    try:
        return evidence_service.submit_validated_observation(
            tenant_id=resolved_tenant,
            asset_id=asset_id,
            submitted_by=current_user.email,
            submission_type=submission_type,
            notes=notes,
            component_id=component_id,
            reading_channel=reading_channel,
            reading_value=reading_value,
            reading_unit=reading_unit,
            file_bytes=file_bytes,
            file_name=file_name,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve)) from ve
    except Exception as e:
        logger.error(f"Error validating operator submission: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Submission validation failed: {str(e)}")


@router.post("/ingest-cycle", response_model=EvidenceItem, summary="Ingest Profile-Specific Telemetry Window or Cycle")
def ingest_cycle(
    request: IngestCycleRequest,
    evidence_service: EvidenceService = Depends(get_evidence_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),  # "inspector" commented out until client requests it
):
    """
    Processes a single MetroPT-3 5-minute compressor window or Hydraulic 60s cycle.
    - Polars Parquet ZSTD compression
    - Operating context classification & SHA-256 fingerprinting
    - Idempotency deduplication
    """
    _assert_evidence_access(current_user, request.tenant_id, request.asset_id)
    try:
        item = evidence_service.ingest_telemetry_cycle(
            cycle_id=request.cycle_id,
            tenant_id=request.tenant_id,
            asset_id=request.asset_id,
            profile_id=request.profile_id,
            episode_id=request.episode_id,
            simulate_packet_loss_pct=request.simulate_packet_loss_pct,
            simulate_distortion=request.simulate_distortion,
        )
        return item
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error ingesting cycle {request.cycle_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Cycle ingestion failed: {str(e)}")


@router.post("/ingest-range", response_model=List[EvidenceItem], summary="Ingest Range of Telemetry Windows or Cycles")
def ingest_range(
    request: IngestRangeRequest,
    evidence_service: EvidenceService = Depends(get_evidence_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),  # "inspector" commented out until client requests it
):
    """
    High-throughput progressive ingestion for a sequence of windows/cycles.
    """
    _assert_evidence_access(current_user, request.tenant_id, request.asset_id)
    try:
        items = evidence_service.ingest_telemetry_range(
            start_cycle=request.start_cycle,
            end_cycle=request.end_cycle,
            tenant_id=request.tenant_id,
            asset_id=request.asset_id,
            profile_id=request.profile_id,
            episode_id=request.episode_id,
        )
        return items
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error ingesting cycles {request.start_cycle}..{request.end_cycle}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Cycle range ingestion failed: {str(e)}")


@router.post("/upload-rig-zip", summary="Upload Raw 17-Sensor ZIP Package")
async def upload_rig_zip(
    file: UploadFile = File(..., description="ZIP archive containing raw .txt sensor files"),
    tenant_id: str = Form(..., description="Multi-tenant identifier"),
    asset_id: str = Form(..., description="Asset identifier"),
    evidence_service: EvidenceService = Depends(get_evidence_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),  # "inspector" commented out until client requests it
):
    """
    Receives and mounts raw 17-sensor TXT files from a ZIP archive:
    - Extracts PS1.txt, FS1.txt, TS1.txt, etc.
    - Saves raw ZIP to Supabase Object Storage
    - Mounts files to test rig volume for immediate cycle streaming
    """
    _assert_evidence_access(current_user, tenant_id, asset_id)
    try:
        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Uploaded ZIP archive is empty.")

        res = evidence_service.import_rig_zip_archive(
            file_bytes=file_bytes,
            file_name=file.filename or "hydraulic_rig_data.zip",
            tenant_id=tenant_id,
            asset_id=asset_id,
        )
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error importing ZIP dataset: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to extract ZIP archive: {str(e)}")


@router.get("/timeline", response_model=List[EvidenceItem], summary="Get Interleaved Machine Timeline")
def get_timeline(
    tenant_id: str = Query(default="metro_porto", description="Tenant ID"),
    asset_id: str = Query(default="APU-TRN-01", description="Asset ID"),
    evidence_service: EvidenceService = Depends(get_evidence_service),
    current_user: AuthUser = Depends(get_current_user),
):
    """
    Retrieves chronological stream interleaving telemetry cycles and PDF inspection reports.
    """
    _assert_evidence_access(current_user, tenant_id, asset_id)
    try:
        return evidence_service.get_timeline(tenant_id=tenant_id, asset_id=asset_id)
    except Exception as e:
        logger.error(f"Failed fetching timeline: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed fetching timeline: {str(e)}")


@router.delete("/clear-telemetry", summary="Clear All Ingested Telemetry Data")
def clear_telemetry(
    tenant_id: str = Query(default="metro_porto", description="Tenant ID"),
    asset_id: str = Query(default="APU-TRN-01", description="Asset ID"),
    evidence_service: EvidenceService = Depends(get_evidence_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard")),
):
    """
    Deletes all telemetry cycle evidence records from Supabase database
    and completely empties the local in-memory store.
    """
    _assert_evidence_access(current_user, tenant_id, asset_id)
    try:
        return evidence_service.clear_telemetry(tenant_id=tenant_id, asset_id=asset_id)
    except Exception as e:
        logger.error(f"Failed deleting telemetry: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed deleting telemetry: {str(e)}")


@router.get("/{evidence_id}", response_model=EvidenceItem, summary="Get Single Evidence Item")
def get_evidence(
    evidence_id: str,
    evidence_service: EvidenceService = Depends(get_evidence_service),
    current_user: AuthUser = Depends(get_current_user),
):
    """Retrieves specific evidence record by UUID."""
    item = evidence_service.get_evidence_by_id(evidence_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Evidence with ID '{evidence_id}' not found.")
    _assert_evidence_access(current_user, item.tenant_id, item.asset_id)
    return item

