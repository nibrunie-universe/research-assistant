"""FastAPI backend for Research Assistant with SQLite + JSON annotation persistence.

Endpoints:
  - GET  /api/health
  - GET  /api/papers                        (list all stored papers from SQLite)
  - GET  /api/papers/{id}                   (load a stored paper & annotations)
  - POST /api/papers/upload                 (upload PDF; reuses cache unless force_reparse)
  - POST /api/papers/from-url               (fetch PDF from URL; reuses cache unless force_reparse)
  - POST /api/papers/sample                 (load built-in sample paper; reuses cache unless force_reparse)
  - POST /api/papers/{id}/reparse           (force re-parsing stored PDF & regenerating JSON/SQLite)
  - GET  /api/papers/{id}/annotations       (download stored annotations JSON)
  - POST /api/papers/{id}/annotations/import (import annotations JSON into storage & SQLite)
  - GET  /api/papers/{id}/pdf               (serve raw PDF bytes for frontend rendering)
  - GET  /api/papers/{id}/index             (alias for GET /api/papers/{id})
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .indexer import index_paper
from .pdf_parser import parse_pdf
from .sample_pdf import get_sample_pdf_bytes
from .storage import PaperStorage


APP_VERSION = "0.15.0"
MAX_PDF_BYTES = 50 * 1024 * 1024  # 50 MB limit
SAMPLE_SOURCE = "sample:adaptive-temperature-scaling"
FRONTEND_DIST_DIR = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"

storage = PaperStorage()


def _parse_and_store_paper(
    pdf_bytes: bytes,
    *,
    source: str,
    source_type: str,
    fallback_title: str,
    force_reparse: bool = False,
    preserve_title: str | None = None,
) -> dict[str, Any]:
    if not pdf_bytes or len(pdf_bytes) < 5:
        raise HTTPException(status_code=400, detail="Empty or invalid PDF file.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="PDF exceeds 50 MB size limit.")
    if b"%PDF-" not in pdf_bytes[:1024]:
        raise HTTPException(
            status_code=400,
            detail="The provided file or URL did not return a valid PDF document.",
        )

    content_hash = storage.compute_hash(pdf_bytes)
    if not force_reparse:
        cached = storage.get_by_hash(content_hash)
        if cached is not None:
            return cached

    try:
        parsed = parse_pdf(pdf_bytes, fallback_title=fallback_title)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse PDF: {exc}") from exc

    indexed = index_paper(parsed["full_text"], parsed["char_spans"])
    final_title = preserve_title if preserve_title else parsed["title"]

    return storage.save_paper(
        pdf_bytes=pdf_bytes,
        source=source,
        source_type=source_type,
        title=final_title,
        num_pages=parsed["num_pages"],
        pages=parsed["pages"],
        definitions=indexed["definitions"],
        equations=indexed["equations"],
        sections=indexed["sections"],
        references=indexed["references"],
        variable_count=indexed["variable_count"],
        function_count=indexed["function_count"],
        equation_count=indexed["equation_count"],
        reference_count=indexed["reference_count"],
        version=APP_VERSION,
    )


def normalize_paper_url(raw_url: str) -> str:
    """Normalize common scientific paper links (e.g. arXiv /abs/ -> /pdf/)."""
    url = raw_url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL cannot be empty.")
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Invalid URL format.")

    host = parsed.netloc.lower()
    path = parsed.path

    if "arxiv.org" in host:
        m = re.match(r"^/(?:abs|html)/([^/?#]+)", path)
        if m:
            paper_ref = m.group(1).removesuffix(".pdf")
            return f"https://arxiv.org/pdf/{paper_ref}.pdf"

    if "openreview.net" in host and path == "/forum" and parsed.query:
        return f"https://openreview.net/pdf?{parsed.query}"

    return url


app = FastAPI(title="Research Assistant API", version=APP_VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class UrlRequest(BaseModel):
    url: str
    force_reparse: bool = False


class RenamePaperRequest(BaseModel):
    title: str


class NotesUpdateRequest(BaseModel):
    notes: list[dict[str, Any]]


class ScrollPositionRequest(BaseModel):
    scroll_top: float
    scroll_left: float = 0.0
    scroll_ratio: float | None = None


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": APP_VERSION}


@app.get("/api/papers")
def list_papers() -> dict[str, Any]:
    return {"papers": storage.list_papers()}


@app.post("/api/papers/upload")
async def upload_paper(
    file: UploadFile = File(...),
    force_reparse: bool = Form(False),
) -> dict[str, Any]:
    filename = file.filename or "Uploaded Paper.pdf"
    pdf_bytes = await file.read()
    fallback_title = os.path.splitext(filename)[0] or "Uploaded Paper"
    return _parse_and_store_paper(
        pdf_bytes,
        source=f"upload:{filename}",
        source_type="upload",
        fallback_title=fallback_title,
        force_reparse=force_reparse,
    )


@app.post("/api/papers/from-url")
async def fetch_paper_from_url(req: UrlRequest) -> dict[str, Any]:
    target_url = normalize_paper_url(req.url)
    source = f"url:{target_url}"

    # Reuse stored annotations if this URL was already read and force_reparse is False
    if not req.force_reparse:
        cached = storage.get_by_source(source)
        if cached is not None:
            return cached

    headers = {
        "User-Agent": "ResearchAssistant/0.15.0 (Scientific PDF Reader)",
        "Accept": "application/pdf,*/*;q=0.8",
    }
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(30.0, connect=10.0),
        ) as client:
            resp = await client.get(target_url, headers=headers)
            resp.raise_for_status()
            pdf_bytes = resp.content
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Remote server returned HTTP {exc.response.status_code} for {target_url}",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not fetch URL: {exc}",
        ) from exc

    fallback_title = os.path.basename(urlparse(target_url).path) or "Remote Paper"
    fallback_title = os.path.splitext(fallback_title)[0] or "Remote Paper"
    return _parse_and_store_paper(
        pdf_bytes,
        source=source,
        source_type="url",
        fallback_title=fallback_title,
        force_reparse=req.force_reparse,
    )


@app.post("/api/papers/sample")
def load_sample_paper(force_reparse: bool = Query(False)) -> dict[str, Any]:
    if not force_reparse:
        cached = storage.get_by_source(SAMPLE_SOURCE)
        if cached is not None:
            return cached

    pdf_bytes = get_sample_pdf_bytes()
    return _parse_and_store_paper(
        pdf_bytes,
        source=SAMPLE_SOURCE,
        source_type="sample",
        fallback_title="Adaptive Temperature Scaling in Sparse Attention Transformers",
        force_reparse=force_reparse,
    )


@app.post("/api/papers/{paper_id}/reparse")
def reparse_paper(paper_id: str) -> dict[str, Any]:
    meta = storage.get_record_meta(paper_id)
    pdf_bytes = storage.get_pdf_bytes(paper_id)
    if not meta or pdf_bytes is None:
        raise HTTPException(status_code=404, detail="Stored paper not found.")

    return _parse_and_store_paper(
        pdf_bytes,
        source=meta["source"],
        source_type=meta["source_type"],
        fallback_title=meta["title"],
        force_reparse=True,
        preserve_title=meta["title"],
    )


@app.patch("/api/papers/{paper_id}")
def rename_paper(paper_id: str, req: RenamePaperRequest) -> dict[str, Any]:
    try:
        updated = storage.rename_paper(paper_id, req.title)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return updated


@app.get("/api/papers/{paper_id}/annotations")
def export_annotations(paper_id: str) -> Response:
    ann_str = storage.get_annotations_json_str(paper_id)
    if ann_str is None:
        raise HTTPException(status_code=404, detail="Annotations not found.")
    return Response(
        content=ann_str,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{paper_id}-annotations.json"'
        },
    )


@app.post("/api/papers/{paper_id}/annotations/import")
async def import_annotations(
    paper_id: str,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    raw = await file.read()
    try:
        imported = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON file: {exc}") from exc

    if not isinstance(imported, dict):
        raise HTTPException(status_code=400, detail="Annotations JSON must be an object.")

    try:
        updated = storage.import_annotations(paper_id, imported, version=APP_VERSION)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return updated


@app.get("/api/papers/{paper_id}/notes")
def get_paper_notes(paper_id: str) -> dict[str, Any]:
    notes_doc = storage.get_notes(paper_id)
    if notes_doc is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return notes_doc


@app.put("/api/papers/{paper_id}/notes")
def update_paper_notes(paper_id: str, req: NotesUpdateRequest) -> dict[str, Any]:
    updated = storage.save_notes(paper_id, req.notes)
    if updated is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return updated


@app.get("/api/papers/{paper_id}/notes/export")
def export_paper_notes(paper_id: str) -> Response:
    notes_doc = storage.get_notes(paper_id)
    if notes_doc is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    payload = json.dumps(notes_doc, ensure_ascii=False, indent=2)
    return Response(
        content=payload,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{paper_id}-notes.json"'
        },
    )


@app.post("/api/papers/{paper_id}/notes/import")
async def import_paper_notes(
    paper_id: str,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    raw = await file.read()
    try:
        imported = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON file: {exc}") from exc

    if isinstance(imported, dict) and isinstance(imported.get("notes"), list):
        notes_list = imported["notes"]
    elif isinstance(imported, list):
        notes_list = imported
    else:
        raise HTTPException(
            status_code=400,
            detail="Notes JSON must be an object with a 'notes' array (or a JSON array of notes).",
        )

    updated = storage.save_notes(paper_id, notes_list)
    if updated is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return updated


@app.put("/api/papers/{paper_id}/scroll")
def save_paper_scroll(paper_id: str, req: ScrollPositionRequest) -> dict[str, Any]:
    state = storage.save_reading_state(
        paper_id,
        scroll_top=req.scroll_top,
        scroll_left=req.scroll_left,
        scroll_ratio=req.scroll_ratio,
    )
    if state is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return state


@app.get("/api/papers/{paper_id}/pdf")
def get_paper_pdf(paper_id: str) -> Response:
    pdf_bytes = storage.get_pdf_bytes(paper_id)
    if pdf_bytes is None:
        raise HTTPException(status_code=404, detail="Paper PDF not found.")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.get("/api/papers/{paper_id}")
@app.get("/api/papers/{paper_id}/index")
def get_paper_index(paper_id: str) -> dict[str, Any]:
    payload = storage.get_by_id(paper_id, cached=True)
    if payload is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return payload


# Serve built static frontend bundle (frontend/dist/) directly from FastAPI
# so the entire application runs with a single Python command.
if (FRONTEND_DIST_DIR / "assets").is_dir():
    app.mount(
        "/assets",
        StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")),
        name="frontend-assets",
    )


@app.get("/", include_in_schema=False)
def serve_frontend_index() -> Response:
    index_file = FRONTEND_DIST_DIR / "index.html"
    if not index_file.is_file():
        raise HTTPException(
            status_code=503,
            detail="Frontend bundle not built yet. Run 'cd frontend && npm run build' first.",
        )
    return FileResponse(index_file)
