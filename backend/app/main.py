"""FastAPI backend for Paper Reader.

Endpoints:
  - GET  /api/health
  - POST /api/papers/upload      (upload a local PDF file)
  - POST /api/papers/from-url    (fetch a PDF from a URL, with arXiv normalization)
  - POST /api/papers/sample      (load built-in multi-page sample scientific paper)
  - GET  /api/papers/{id}/pdf    (serve raw PDF bytes for frontend rendering)
  - GET  /api/papers/{id}/index  (serve parsed tokens and variable definitions)
"""

from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from .indexer import index_paper
from .pdf_parser import parse_pdf
from .sample_pdf import get_sample_pdf_bytes


APP_VERSION = "0.3.0"
MAX_PDF_BYTES = 50 * 1024 * 1024  # 50 MB limit
MAX_STORED_PAPERS = 20


@dataclass
class StoredPaper:
    paper_id: str
    pdf_bytes: bytes
    index_payload: dict[str, Any]


# In-memory store (LRU-style bounded by MAX_STORED_PAPERS)
_PAPERS: dict[str, StoredPaper] = {}
_PAPER_ORDER: list[str] = []


def _store_paper(pdf_bytes: bytes, fallback_title: str) -> dict[str, Any]:
    if not pdf_bytes or len(pdf_bytes) < 5:
        raise HTTPException(status_code=400, detail="Empty or invalid PDF file.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="PDF exceeds 50 MB size limit.")
    # Verify PDF header (allow small leading whitespace/BOM)
    if b"%PDF-" not in pdf_bytes[:1024]:
        raise HTTPException(
            status_code=400,
            detail="The provided file or URL did not return a valid PDF document.",
        )

    try:
        parsed = parse_pdf(pdf_bytes, fallback_title=fallback_title)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse PDF: {exc}") from exc

    indexed = index_paper(parsed["full_text"], parsed["char_spans"])

    paper_id = uuid.uuid4().hex[:12]
    payload = {
        "paper_id": paper_id,
        "version": APP_VERSION,
        "title": parsed["title"],
        "num_pages": parsed["num_pages"],
        "pages": parsed["pages"],
        "definitions": indexed["definitions"],
        "equations": indexed["equations"],
        "variable_count": indexed["variable_count"],
        "function_count": indexed["function_count"],
        "equation_count": indexed["equation_count"],
        "pdf_url": f"/api/papers/{paper_id}/pdf",
    }

    _PAPERS[paper_id] = StoredPaper(
        paper_id=paper_id,
        pdf_bytes=pdf_bytes,
        index_payload=payload,
    )
    _PAPER_ORDER.append(paper_id)
    while len(_PAPER_ORDER) > MAX_STORED_PAPERS:
        oldest = _PAPER_ORDER.pop(0)
        _PAPERS.pop(oldest, None)

    return payload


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

    # arXiv: https://arxiv.org/abs/1706.03762 -> https://arxiv.org/pdf/1706.03762.pdf
    if "arxiv.org" in host:
        m = re.match(r"^/(?:abs|html)/([^/?#]+)", path)
        if m:
            paper_ref = m.group(1).removesuffix(".pdf")
            return f"https://arxiv.org/pdf/{paper_ref}.pdf"

    # OpenReview: https://openreview.net/forum?id=XYZ -> https://openreview.net/pdf?id=XYZ
    if "openreview.net" in host and path == "/forum" and parsed.query:
        return f"https://openreview.net/pdf?{parsed.query}"

    return url


app = FastAPI(title="Paper Reader API", version=APP_VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class UrlRequest(BaseModel):
    url: str


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": APP_VERSION}


@app.post("/api/papers/upload")
async def upload_paper(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = file.filename or "Uploaded Paper.pdf"
    pdf_bytes = await file.read()
    fallback_title = os.path.splitext(filename)[0] or "Uploaded Paper"
    return _store_paper(pdf_bytes, fallback_title=fallback_title)


@app.post("/api/papers/from-url")
async def fetch_paper_from_url(req: UrlRequest) -> dict[str, Any]:
    target_url = normalize_paper_url(req.url)
    headers = {
        "User-Agent": "PaperReader/1.0 (Scientific PDF Reader)",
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
    return _store_paper(pdf_bytes, fallback_title=fallback_title)


@app.post("/api/papers/sample")
def load_sample_paper() -> dict[str, Any]:
    pdf_bytes = get_sample_pdf_bytes()
    return _store_paper(
        pdf_bytes,
        fallback_title="Adaptive Temperature Scaling in Sparse Attention Transformers",
    )


@app.get("/api/papers/{paper_id}/pdf")
def get_paper_pdf(paper_id: str) -> Response:
    paper = _PAPERS.get(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return Response(
        content=paper.pdf_bytes,
        media_type="application/pdf",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.get("/api/papers/{paper_id}/index")
def get_paper_index(paper_id: str) -> dict[str, Any]:
    paper = _PAPERS.get(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return paper.index_payload
