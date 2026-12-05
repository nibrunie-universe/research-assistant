"""Automated tests for Paper Reader backend: PDF parser, variable indexer,
URL normalization, and FastAPI endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.indexer import index_variables, is_valid_variable
from app.main import app, normalize_paper_url
from app.pdf_parser import parse_pdf
from app.sample_pdf import get_sample_pdf_bytes


client = TestClient(app)


def test_sample_pdf_parsing_and_subscript_merging() -> None:
    pdf_bytes = get_sample_pdf_bytes()
    parsed = parse_pdf(pdf_bytes)

    assert parsed["num_pages"] == 2
    assert "Adaptive Temperature Scaling" in parsed["title"]
    assert len(parsed["all_tokens"]) > 400

    token_texts = {t.normalized for t in parsed["all_tokens"]}
    for expected_sub in ("d_k", "d_m", "W_Q", "W_K", "W_V", "L_ce", "θ_t"):
        assert expected_sub in token_texts, f"Expected merged subscript token {expected_sub}"


def test_sample_pdf_variable_indexing() -> None:
    pdf_bytes = get_sample_pdf_bytes()
    parsed = parse_pdf(pdf_bytes)
    defs = index_variables(parsed["full_text"], parsed["char_spans"])

    # Verify key variables from all pattern types were indexed
    assert "X" in defs and "embedding matrix" in defs["X"][0]["definition"]
    assert "θ" in defs and "parameter" in defs["θ"][0]["definition"]
    assert "η" in defs and "learning rate" in defs["η"][0]["definition"]
    assert "d_k" in defs and "dimension of the key vectors" in defs["d_k"][0]["definition"]
    assert "τ" in defs and "temperature" in defs["τ"][0]["definition"]
    assert "W_Q" in defs and "projection matrices" in defs["W_Q"][0]["definition"]
    assert "W_K" in defs and "projection matrices" in defs["W_K"][0]["definition"]
    assert "W_V" in defs and "projection matrices" in defs["W_V"][0]["definition"]
    assert "Q" in defs and "queries" in defs["Q"][0]["definition"]
    assert "K" in defs and "keys" in defs["K"][0]["definition"]
    assert "V" in defs and "values" in defs["V"][0]["definition"]
    assert "β" in defs and "Lipschitz" in defs["β"][0]["definition"]
    assert "σ" in defs and "variance" in defs["σ"][0]["definition"]

    # Non-variables / common English words must NOT be indexed
    for non_var in ("the", "where", "attention", "model", "paper", "and", "is", "for", "with"):
        assert non_var not in defs

    # Verify ordering: β is defined on Page 2, so its token_index is strictly after all Page 1 tokens
    page1_max_token = max(t["index"] for t in parsed["pages"][0]["tokens"])
    assert defs["β"][0]["page"] == 2
    assert defs["β"][0]["token_index"] > page1_max_token


def test_variable_validator_rejects_stopwords() -> None:
    assert is_valid_variable("θ")
    assert is_valid_variable("d_k")
    assert is_valid_variable("W_Q")
    assert is_valid_variable("x")
    assert not is_valid_variable("the")
    assert not is_valid_variable("where")
    assert not is_valid_variable("2026")
    assert not is_valid_variable("model")


def test_normalize_paper_url() -> None:
    assert (
        normalize_paper_url("https://arxiv.org/abs/1706.03762")
        == "https://arxiv.org/pdf/1706.03762.pdf"
    )
    assert (
        normalize_paper_url("https://arxiv.org/html/2401.00001v2")
        == "https://arxiv.org/pdf/2401.00001v2.pdf"
    )
    assert (
        normalize_paper_url("https://openreview.net/forum?id=abc123")
        == "https://openreview.net/pdf?id=abc123"
    )
    assert (
        normalize_paper_url("https://example.org/paper.pdf")
        == "https://example.org/paper.pdf"
    )


def test_api_sample_upload_and_pdf_streaming() -> None:
    # Health check
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok"}

    # Load sample paper
    r_sample = client.post("/api/papers/sample")
    assert r_sample.status_code == 200
    data = r_sample.json()
    assert data["num_pages"] == 2
    assert data["variable_count"] >= 20
    paper_id = data["paper_id"]

    # Fetch PDF bytes
    r_pdf = client.get(f"/api/papers/{paper_id}/pdf")
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"] == "application/pdf"
    assert r_pdf.content.startswith(b"%PDF-")

    # Upload a PDF file directly
    sample_bytes = get_sample_pdf_bytes()
    r_upload = client.post(
        "/api/papers/upload",
        files={"file": ("test-paper.pdf", sample_bytes, "application/pdf")},
    )
    assert r_upload.status_code == 200
    assert r_upload.json()["variable_count"] >= 20

    # Invalid file upload returns 400
    r_bad = client.post(
        "/api/papers/upload",
        files={"file": ("not-a-pdf.txt", b"hello world", "text/plain")},
    )
    assert r_bad.status_code == 400
