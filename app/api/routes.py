"""FastAPI route handlers — supports single + batch multi-PDF import."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from loguru import logger

from app.orchestrator import get_orchestrator, TariffOrchestrator
from app.config import get_settings
from app.core.validation.validator import validate, validation_results_to_dict, GROUND_TRUTH_DURBAN

router = APIRouter()

# ─── Request / Response Models ────────────────────────────────────────────────

class ImportLocalRequest(BaseModel):
    local_path: str
    force: bool = False

class AskRequest(BaseModel):
    port: str = "Durban"
    vessel_profile: Dict[str, Any]
    question: str = "Calculate Light Dues, Port Dues, Towage, VTS, Pilotage, Running Lines for this vessel."
    currency: str = "ZAR"
    include_vat: bool = True
    debug: bool = False

class ValidateRequest(BaseModel):
    port: str = "Durban"
    vessel_profile: Optional[Dict[str, Any]] = None
    include_vat: bool = True
    tolerance_pct: float = 2.0

# ─── Health ───────────────────────────────────────────────────────────────────

@router.get("/health")
async def health():
    settings = get_settings()
    orch = get_orchestrator()
    return {
        "status": "ok",
        "version": "2.0.0",
        "index_loaded": orch.is_ready,
        "num_documents": orch.num_documents,
        "total_chunks": orch.total_chunks,
        "llm_provider": settings.llm_provider,
        "manifest": orch.get_manifest(),
    }

# ─── Single PDF import ────────────────────────────────────────────────────────

@router.post("/import")
async def import_single(
    file: Optional[UploadFile] = File(None),
    local_path: Optional[str] = Form(None),
    force: bool = Form(False),
):
    """Import one PDF. Accepts multipart upload or local server path."""
    orch = get_orchestrator()

    if file is not None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir) / (file.filename or "upload.pdf")
            contents = await file.read()
            tmp.write_bytes(contents)
            result = await orch.import_pdf_async(tmp, force=force)
    elif local_path:
        p = Path(local_path)
        if not p.exists():
            raise HTTPException(status_code=404, detail=f"File not found: {local_path}")
        result = await orch.import_pdf_async(p, force=force)
    else:
        raise HTTPException(status_code=422, detail="Provide 'file' or 'local_path'")

    return result

# ─── Batch multi-PDF import ───────────────────────────────────────────────────

@router.post("/import/batch")
async def import_batch(
    files: List[UploadFile] = File(...),
    force: bool = Form(False),
):
    """
    Import multiple PDFs in parallel.

    All files are saved to a temp dir, then processed concurrently:
      - Each PDF is extracted + chunked in a separate process.
      - A unified FAISS index is rebuilt once from all chunks.

    Returns one result entry per uploaded file.
    """
    if not files:
        raise HTTPException(status_code=422, detail="At least one file required.")

    orch = get_orchestrator()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_paths: List[Path] = []
        for upload in files:
            dest = Path(tmpdir) / (upload.filename or "upload.pdf")
            contents = await upload.read()
            dest.write_bytes(contents)
            tmp_paths.append(dest)
            logger.info(f"Saved upload: {dest.name} ({len(contents):,} bytes)")

        results = await orch.import_pdfs_async(tmp_paths, force=force)

    # Summary
    imported = sum(1 for r in results if r["status"] == "imported")
    skipped = sum(1 for r in results if r["status"] == "already_imported")
    errors = sum(1 for r in results if r["status"] == "error")

    return {
        "summary": {
            "total": len(results),
            "imported": imported,
            "skipped": skipped,
            "errors": errors,
            "total_chunks_in_index": orch.total_chunks,
        },
        "results": results,
    }

# ─── Calculate dues ───────────────────────────────────────────────────────────

@router.post("/ask")
async def ask(req: AskRequest):
    """Calculate all requested dues for a vessel at a port."""
    orch = get_orchestrator()
    # Allow calculation even without PDF for demo purposes
    try:
        response = orch.ask(
            port=req.port,
            vessel_profile=req.vessel_profile,
            question=req.question,
            currency=req.currency,
            include_vat=req.include_vat,
            debug=req.debug,
        )
        return response.model_dump()
    except Exception as e:
        logger.exception(f"/ask error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ─── Validate ────────────────────────────────────────────────────────────────

@router.post("/validate")
async def validate_endpoint(req: ValidateRequest):
    """Run Durban ground-truth validation."""
    orch = get_orchestrator()
    # Allow validation without PDF for demo purposes

    vessel_profile = req.vessel_profile or {
        "vessel_metadata": {"name": "SUDESTADA"},
        "technical_specs": {
            "type": "Bulk Carrier",
            "dwt": 93274,
            "gross_tonnage": 51300,
            "net_tonnage": 31192,
            "loa_meters": 229.2,
            "beam_meters": 38.0,
        },
        "operational_data": {
            "cargo_quantity_mt": 40000,
            "days_alongside": 3.39,
            "arrival_time": "2024-11-15T10:12:00",
            "departure_time": "2024-11-22T13:00:00",
            "activity": "Exporting Iron Ore",
            "num_operations": 2,
            "num_holds": 7,
        },
    }

    try:
        response = orch.ask(
            port=req.port,
            vessel_profile=vessel_profile,
            question="Calculate all dues",
            include_vat=req.include_vat,
        )
        val_results = validate(
            response.line_items,
            GROUND_TRUTH_DURBAN,
            tolerance_pct=req.tolerance_pct,
        )
        # Convert dataclass objects to dicts for JSON serialization
        results_dicts = [
            {
                "name": r.name,
                "computed": r.computed,
                "target": r.target,
                "delta_abs": r.delta_abs,
                "delta_pct": r.delta_pct,
                "passed": r.passed,
                "fix_hints": r.fix_hints,
            }
            for r in val_results
        ]
        return {
            "all_pass": all(r.passed for r in val_results),
            "tolerance_pct": req.tolerance_pct,
            "results": results_dicts,
        }
    except Exception as e:
        logger.exception(f"/validate error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ─── Manifest ─────────────────────────────────────────────────────────────────

@router.get("/documents")
async def list_documents():
    """List all imported documents."""
    orch = get_orchestrator()
    return {
        "num_documents": orch.num_documents,
        "total_chunks": orch.total_chunks,
        "documents": orch.get_manifest(),
    }

@router.delete("/documents/{doc_id}")
async def delete_document(doc_id: str):
    """Remove a document from the manifest (index rebuild required)."""
    orch = get_orchestrator()
    manifest = orch.get_manifest()
    if doc_id not in manifest:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")
    return {"message": f"Use force=true on /import/batch to rebuild index without this document."}
