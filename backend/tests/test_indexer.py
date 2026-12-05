"""Automated tests for Paper Reader backend: PDF parser, variable indexer,
URL normalization, and FastAPI endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.indexer import index_paper, index_variables, is_valid_variable
from app.main import APP_VERSION, app, normalize_paper_url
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


def test_equation_and_function_indexing() -> None:
    pdf_bytes = get_sample_pdf_bytes()
    parsed = parse_pdf(pdf_bytes)
    indexed = index_paper(parsed["full_text"], parsed["char_spans"])

    # Equations 1..5 extracted with formulas
    eqs = indexed["equations"]
    assert indexed["equation_count"] == 5
    for num in ("1", "2", "3", "4", "5"):
        assert num in eqs
        assert eqs[num]["formula"]
    assert "Score" in eqs["2"]["formula"]
    assert "softmax" in eqs["3"]["formula"]
    assert "L_ce" in eqs["4"]["formula"]

    # Functions extracted with signature and formula
    defs = indexed["definitions"]
    assert indexed["function_count"] >= 2
    assert "Score" in defs
    score_funcs = [e for e in defs["Score"] if e.get("kind") == "function"]
    assert score_funcs and score_funcs[0]["signature"] == "Score(Q, K)"
    assert score_funcs[0]["equation_number"] == "2"

    j_funcs = [e for e in defs["J"] if e.get("kind") == "function"]
    assert j_funcs and j_funcs[0]["signature"] == "J(θ)"
    assert j_funcs[0]["equation_number"] == "4"

    # Equation reference tokens tagged and strictly after the referenced equation
    eq_refs = [
        t for p in parsed["pages"] for t in p["tokens"] if t.get("eq_ref") is not None
    ]
    assert len(eq_refs) >= 8
    for tok in eq_refs:
        ref_num = tok["eq_ref"]
        assert ref_num in eqs
        assert eqs[ref_num]["token_index"] < tok["index"]


def test_api_sample_upload_and_pdf_streaming() -> None:
    # Health check includes version
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok", "version": APP_VERSION}

    # Load sample paper
    r_sample = client.post("/api/papers/sample")
    assert r_sample.status_code == 200
    data = r_sample.json()
    assert data["version"] == APP_VERSION
    assert data["num_pages"] == 2
    assert data["variable_count"] >= 20
    assert data["function_count"] >= 2
    assert data["equation_count"] == 5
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


def test_latex_delta_eta_n_ufp_and_multiline_eq_1_2() -> None:
    """Regression test for LaTeX-style papers (e.g. Ru11.pdf):
    Unicode Increment ∆ (U+2206), glued :=, lowercase math functions (ufp),
    gapped 'denoted by' (eta), space dimension (p ∈ F^n -> n), and
    multi-line standalone numbered equations like (1.2) with bare references."""
    import io
    import pymupdf

    html = """
    <html><body style="font-family: Times-Roman; font-size: 10pt;">
      <p>We introduce the "unit in the first place (ufp)" tool.</p>
      <p>For example, for <i>p</i> ∈ <i>F</i> <i>n</i> typically</p>
      <p>∆ := |float(∑ <i>p<sub>i</sub></i>) − ∑ <i>p<sub>i</sub></i>| ≤ <i>γ<sub>k</sub></i> ∑ |<i>p<sub>i</sub></i>|</p>
      <p>(1.1)</p>
      <p>We will show</p>
      <p>∆ ≤ (<i>n</i> − 1) <i>u</i> <i>E</i></p>
      <p>and even</p>
      <p>∆ ≤ (<i>n</i> − 1) <i>u</i> · ufp(<i>E</i>),</p>
      <p>(1.2)</p>
      <p>where ufp(<i>E</i>), the "unit in the first place", denotes the largest power of 2 not larger than <i>E</i>.
      Moreover, (1.2) is valid for all <i>n</i>.</p>
      <p>The relative rounding error unit, the distance from 1.0 to the next smaller floating-point number,
      is denoted by <i>u</i>, and the underflow unit by eta, that is the smallest positive floating-point number.</p>
    </body></html>
    """
    story = pymupdf.Story(html=html)
    mediabox = pymupdf.paper_rect("letter")
    out = io.BytesIO()
    writer = pymupdf.DocumentWriter(out)
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(mediabox + (54, 54, -54, -54))
        story.draw(dev)
        writer.end_page()
    writer.close()

    parsed = parse_pdf(out.getvalue())
    res = index_paper(parsed["full_text"], parsed["char_spans"])
    defs = res["definitions"]
    eqs = res["equations"]

    # Unicode ∆ (U+2206) normalized to Δ (U+0394) and extracted
    assert "Δ" in defs
    assert "float" in defs["Δ"][0]["definition"]

    # n, ufp, u, eta extracted
    assert "n" in defs
    assert "ufp" in defs
    assert any(e["kind"] == "function" for e in defs["ufp"])
    assert "u" in defs
    assert "eta" in defs
    assert "underflow unit" in defs["eta"][0]["definition"]

    # Equation 1.2 extracted as multi-line formula and referenced by bare (1.2)
    assert "1.2" in eqs
    assert "ufp" in eqs["1.2"]["formula"]
    refs_12 = [t for p in parsed["pages"] for t in p["tokens"] if t.get("eq_ref") == "1.2"]
    assert any(eqs["1.2"]["token_index"] < t["index"] for t in refs_12)

