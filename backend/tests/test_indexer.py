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


def test_api_sample_upload_and_pdf_streaming(tmp_path, monkeypatch) -> None:
    import app.main as main_mod
    from app.storage import PaperStorage

    monkeypatch.setattr(main_mod, "storage", PaperStorage(data_dir=tmp_path))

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


def test_sqlite_json_storage_cache_import_and_reparse(tmp_path, monkeypatch) -> None:
    """Verify SQLite + JSON file creation, source tagging, cache reuse,
    library listing, JSON export/import, and force reparse."""
    import json
    import app.main as main_mod
    from app.storage import PaperStorage

    isolated_storage = PaperStorage(data_dir=tmp_path)
    monkeypatch.setattr(main_mod, "storage", isolated_storage)

    # Initially empty library
    r_list0 = client.get("/api/papers")
    assert r_list0.status_code == 200
    assert r_list0.json()["papers"] == []

    # 1. First read creates JSON file tagged with source + SQLite row (cached=False)
    r_first = client.post("/api/papers/sample")
    assert r_first.status_code == 200
    first = r_first.json()
    paper_id = first["paper_id"]
    assert first["cached"] is False
    assert first["source"] == main_mod.SAMPLE_SOURCE

    ann_file = tmp_path / "annotations" / f"{paper_id}.json"
    assert ann_file.is_file()
    ann_disk = json.loads(ann_file.read_text(encoding="utf-8"))
    assert ann_disk["source"] == main_mod.SAMPLE_SOURCE
    assert "definitions" in ann_disk and "equations" in ann_disk

    # 2. Second request reuses stored annotations (cached=True)
    r_second = client.post("/api/papers/sample")
    assert r_second.status_code == 200
    assert r_second.json()["cached"] is True
    assert r_second.json()["paper_id"] == paper_id

    # 3. Library menu endpoint lists the stored paper
    r_list = client.get("/api/papers")
    assert r_list.status_code == 200
    papers = r_list.json()["papers"]
    assert len(papers) == 1
    assert papers[0]["paper_id"] == paper_id
    assert papers[0]["source"] == main_mod.SAMPLE_SOURCE

    # 4. Select stored paper by ID
    r_get = client.get(f"/api/papers/{paper_id}")
    assert r_get.status_code == 200
    assert r_get.json()["cached"] is True

    # 5. Export annotations JSON, modify it, and import it back
    r_exp = client.get(f"/api/papers/{paper_id}/annotations")
    assert r_exp.status_code == 200
    exported = r_exp.json()
    exported["definitions"]["Z_custom"] = [
        {
            "symbol": "Z_custom",
            "definition": "custom imported test variable",
            "context": "Imported manually.",
            "page": 1,
            "token_index": 1,
            "require_math_context": False,
            "kind": "variable",
        }
    ]
    r_imp = client.post(
        f"/api/papers/{paper_id}/annotations/import",
        files={
            "file": (
                "custom-annotations.json",
                json.dumps(exported).encode("utf-8"),
                "application/json",
            )
        },
    )
    assert r_imp.status_code == 200
    assert "Z_custom" in r_imp.json()["definitions"]

    # Confirm persisted in both JSON file and SQLite
    r_after_imp = client.get(f"/api/papers/{paper_id}")
    assert "Z_custom" in r_after_imp.json()["definitions"]

    # 6. Force reparse regenerates fresh annotations from PDF (removing Z_custom)
    r_reparse = client.post(f"/api/papers/{paper_id}/reparse")
    assert r_reparse.status_code == 200
    reparsed = r_reparse.json()
    assert reparsed["cached"] is False
    assert "Z_custom" not in reparsed["definitions"]
    assert reparsed["variable_count"] >= 20

    # 7. Rename paper label updates SQLite + JSON file and persists across reparse
    r_rename = client.patch(
        f"/api/papers/{paper_id}",
        json={"title": "Rump 2011 — Custom Label"},
    )
    assert r_rename.status_code == 200
    assert r_rename.json()["title"] == "Rump 2011 — Custom Label"
    assert json.loads(ann_file.read_text(encoding="utf-8"))["title"] == "Rump 2011 — Custom Label"
    assert client.get("/api/papers").json()["papers"][0]["title"] == "Rump 2011 — Custom Label"

    # Reparse preserves custom label
    r_reparse2 = client.post(f"/api/papers/{paper_id}/reparse")
    assert r_reparse2.status_code == 200
    assert r_reparse2.json()["title"] == "Rump 2011 — Custom Label"

    # Empty label rejected with 400
    r_empty = client.patch(f"/api/papers/{paper_id}", json={"title": "   "})
    assert r_empty.status_code == 400


def test_paper_sections_and_notes_sqlite_json_io(tmp_path, monkeypatch) -> None:
    """Verify section extraction, unlinked & section-linked notes stored as JSON
    in SQLite, and notes JSON export/import."""
    import json
    import app.main as main_mod
    from app.storage import PaperStorage

    monkeypatch.setattr(main_mod, "storage", PaperStorage(data_dir=tmp_path))

    r_sample = client.post("/api/papers/sample")
    assert r_sample.status_code == 200
    paper = r_sample.json()
    paper_id = paper["paper_id"]

    # Sections extracted
    sections = paper["sections"]
    assert len(sections) >= 4
    assert any("Scaled Dot-Product Attention" in s["title"] for s in sections)

    # Initially empty notes
    r_notes0 = client.get(f"/api/papers/{paper_id}/notes")
    assert r_notes0.status_code == 200
    assert r_notes0.json()["notes"] == []

    # Save an unlinked note and a section-linked note
    sec = sections[1]
    r_put = client.put(
        f"/api/papers/{paper_id}/notes",
        json={
            "notes": [
                {
                    "id": "n-1",
                    "content": "General takeaway about adaptive scaling.",
                    "section_id": None,
                    "section_title": None,
                    "section_page": None,
                    "section_token_index": None,
                },
                {
                    "id": "n-2",
                    "content": "Check temperature schedule in this section.",
                    "section_id": sec["id"],
                    "section_title": sec["title"],
                    "section_page": sec["page"],
                    "section_token_index": sec["token_index"],
                    "selected_text": "adaptive temperature scalar",
                    "selected_page": 1,
                    "selected_token_index": 252,
                },
            ]
        },
    )
    assert r_put.status_code == 200
    saved = r_put.json()["notes"]
    assert len(saved) == 2
    assert saved[0]["section_title"] is None
    assert saved[1]["section_title"] == sec["title"]
    assert saved[1]["selected_text"] == "adaptive temperature scalar"
    assert saved[1]["selected_page"] == 1
    assert saved[1]["selected_token_index"] == 252

    # Export notes JSON
    r_exp = client.get(f"/api/papers/{paper_id}/notes/export")
    assert r_exp.status_code == 200
    exported = r_exp.json()
    assert exported["paper_id"] == paper_id
    assert len(exported["notes"]) == 2

    # Modify exported JSON and import it back
    exported["notes"].append(
        {
            "id": "n-3",
            "content": "Imported note from external JSON file.",
            "section_id": "custom:Appendix A",
            "section_title": "Appendix A",
            "section_page": None,
            "section_token_index": None,
        }
    )
    r_imp = client.post(
        f"/api/papers/{paper_id}/notes/import",
        files={
            "file": (
                "notes.json",
                json.dumps(exported).encode("utf-8"),
                "application/json",
            )
        },
    )
    assert r_imp.status_code == 200
    assert len(r_imp.json()["notes"]) == 3

    # Verify persisted in SQLite on subsequent GET
    r_get = client.get(f"/api/papers/{paper_id}/notes")
    assert len(r_get.json()["notes"]) == 3
    assert r_get.json()["notes"][2]["content"] == "Imported note from external JSON file."


def test_bibliographic_references_and_citation_tokens() -> None:
    """Verify [n] citation token tagging and References section extraction."""
    pdf_bytes = get_sample_pdf_bytes()
    parsed = parse_pdf(pdf_bytes)
    indexed = index_paper(parsed["full_text"], parsed["char_spans"])

    refs = indexed["references"]
    assert indexed["reference_count"] == 3
    assert "1" in refs and "Vaswani" in refs["1"]["text"]
    assert "2" in refs and "Longformer" in refs["2"]["text"]
    assert "3" in refs and "Nesterov" in refs["3"]["text"]

    # Verify body citation tokens [1], [1, 2], [3] are tagged with cite_ref
    cite_tokens = [
        t for p in parsed["pages"] for t in p["tokens"] if t.get("cite_ref") is not None
    ]
    cited_nums = {t["cite_ref"] for t in cite_tokens}
    assert {"1", "2", "3"}.issubset(cited_nums)
    # At least one citation token for each reference appears BEFORE the References entry
    for num in ("1", "2", "3"):
        assert any(
            t["cite_ref"] == num and t["index"] < refs[num]["token_index"]
            for t in cite_tokens
        )


def test_tilde_accent_distinction_and_full_sum_definition() -> None:
    """Regression test for Ru11.pdf page 4:
    1. S and ~S_n (tilde-accented) must be distinct tokens/variables.
    2. Split summation 'S := ∑ n\\n\\ni = 1 | p_i |' must extract the full sum."""
    import io
    import pymupdf

    html = """
    <html><body style="font-family: Times-Roman; font-size: 10pt;">
      <p>So abbreviating <i>S</i> := ∑ <i>n</i></p>
      <p><i>i</i> = 1 |<i>p<sub>i</sub></i>| and applying (3.1) yields</p>
      <p>Let ˜<i>S<sub>n</sub></i> denote the computed floating-point sum, while <i>S</i> is the exact sum.</p>
      <p>Then |˜<i>S<sub>n</sub></i> − <i>S</i>| ≤ <i>γ</i> <i>S</i>.</p>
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

    # Full sum definition for S (not truncated to just '∑ n')
    assert "S" in defs
    assert "∑_{i=1}^{n}" in defs["S"][0]["definition"]
    assert "|p_i|" in defs["S"][0]["definition"]

    # ~S_n is distinct from S in both tokens and definitions
    tok_texts = {t["normalized"] for p in parsed["pages"] for t in p["tokens"]}
    assert "S" in tok_texts
    assert "~S_n" in tok_texts
    assert "~S_n" in defs
    assert "computed floating" in defs["~S_n"][0]["definition"]


def test_algorithm_and_equation_lhs_variable_extraction() -> None:
    """Verify variables defined inside Algorithm blocks (e.g. ~s_k, ~S_k, ~S_1, q)
    and standalone equations without prose explainers are extracted."""
    import io
    import pymupdf

    html = """
    <html><body style="font-family: Times-Roman; font-size: 10pt;">
      <p>Algorithm 3.2. Recursive summation with error bound estimation.</p>
      <p>˜<i>s<sub>1</sub></i> = <i>p<sub>1</sub></i>; ˜<i>S<sub>1</sub></i> = |<i>p<sub>1</sub></i>|</p>
      <p>for <i>k</i> = 2 : <i>n</i></p>
      <p><i>s<sub>k</sub></i> = ˜<i>s<sub>k</sub></i> + <i>p<sub>k</sub></i>; ˜<i>s<sub>k</sub></i> = fl(<i>s<sub>k</sub></i>)</p>
      <p><i>S<sub>k</sub></i> = ˜<i>S<sub>k</sub></i> + |<i>p<sub>k</sub></i>|; ˜<i>S<sub>k</sub></i> = fl(<i>S<sub>k</sub></i>)</p>
      <p>Finally we also compute the auxiliary term:</p>
      <p><i>z</i> = <i>a</i> + <i>b</i></p>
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

    assert "~s_1" in defs and "p_1" in defs["~s_1"][0]["definition"]
    assert "~S_1" in defs and "p_1" in defs["~S_1"][0]["definition"]
    assert "~s_k" in defs and "fl" in defs["~s_k"][0]["definition"]
    assert "~S_k" in defs and "fl" in defs["~S_k"][0]["definition"]
    assert "Algorithm 3.2" in defs["~S_k"][0]["context"]
    assert "z" in defs and "a + b" in defs["z"][0]["definition"]
    # Loop header 'for k = 2:n' should not pollute definitions with trivial range
    assert "k" not in defs


def test_equation_2_9_with_math_words_and_prose_reference_rejection() -> None:
    """Regression test for Ru11.pdf Eq. (2.9):
    - Display equation ending with '.' containing math words (ufp, eta, with) must be extracted on p. 1
    - Later prose line ending with '... . Then (2.9)' must NOT overwrite/masquerade as Eq. (2.9)."""
    import io
    import pymupdf

    html = """
    <html><body style="font-family: Times-Roman; font-size: 10pt;">
      <p>When rounding <i>x</i> ∈ R into <i>f</i> := fl(<i>x</i>) ∈ F, the error is sharply characterized by</p>
      <p><i>f</i> = <i>x</i> + δ + η with |δ| ≤ <i>u</i> · ufp(<i>x</i>) ≤ <i>u</i> · ufp(<i>f</i>) ≤ <i>u</i> |<i>f</i>|, |η| ≤ eta/2, δη = 0.</p>
      <p>(2.9)</p>
      <p>Later in the proof we assume <i>i</i> = 1 |<i>p<sub>i</sub></i>| &lt; |<i>p<sub>n</sub></i>|. Then (2.9)</p>
      <p>and (2.6) give the desired bound.</p>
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
    eqs = res["equations"]

    assert "2.9" in eqs
    assert "f = x + δ + η" in eqs["2.9"]["formula"]
    assert "Then" not in eqs["2.9"]["formula"]
    assert "sharply characterized" not in eqs["2.9"]["formula"]


def test_frontend_bundle_served_by_fastapi() -> None:
    """Verify FastAPI serves the compiled frontend index.html at '/'."""
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers.get("content-type", "")
    assert "Research Assistant" in r.text


def test_scroll_position_persistence_and_restore(tmp_path, monkeypatch) -> None:
    """Verify PUT /api/papers/{id}/scroll persists scroll position in SQLite,
    restores it when the paper is reopened, and preserves it across reparse."""
    import app.main as main_mod
    from app.storage import PaperStorage

    monkeypatch.setattr(main_mod, "storage", PaperStorage(data_dir=tmp_path))

    r_open = client.post("/api/papers/sample")
    assert r_open.status_code == 200
    paper_id = r_open.json()["paper_id"]
    assert r_open.json()["reading_state"] == {}

    # Save scroll position
    r_save = client.put(
        f"/api/papers/{paper_id}/scroll",
        json={"scroll_top": 842.0, "scroll_left": 12.0, "scroll_ratio": 0.425},
    )
    assert r_save.status_code == 200
    assert r_save.json()["scroll_top"] == 842.0
    assert r_save.json()["scroll_ratio"] == 0.425

    # Reopen from library -> reading_state restored
    r_reopen = client.get(f"/api/papers/{paper_id}")
    assert r_reopen.status_code == 200
    rs = r_reopen.json()["reading_state"]
    assert rs["scroll_top"] == 842.0
    assert rs["scroll_left"] == 12.0
    assert rs["scroll_ratio"] == 0.425

    # Preserved across reparse
    r_reparse = client.post(f"/api/papers/{paper_id}/reparse")
    assert r_reparse.status_code == 200
    assert r_reparse.json()["reading_state"]["scroll_top"] == 842.0








