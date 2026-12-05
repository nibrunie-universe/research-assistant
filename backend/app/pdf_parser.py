"""PDF parsing with PyMuPDF (fitz): extracts word/symbol tokens with exact
normalized bounding boxes, math-font hints, subscript merging, and an aligned
character-to-token stream for accurate variable definition indexing."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

import pymupdf as fitz  # PyMuPDF


_MATH_ITALIC_GREEK_FIX = {
    "\u03f5": "ε",  # lunate epsilon -> epsilon
    "\u03d1": "θ",  # theta symbol -> theta
    "\u03d5": "φ",  # phi symbol -> phi
    "\u03f1": "ρ",  # rho symbol -> rho
    "\u03d6": "π",  # pi symbol -> pi
    "\u03c2": "σ",  # final sigma -> sigma
    "\u2206": "Δ",  # U+2206 INCREMENT (LaTeX \Delta) -> Greek Delta
    "\u2126": "Ω",  # U+2126 OHM SIGN -> Greek Omega
    "\u00b5": "μ",  # U+00B5 MICRO SIGN -> Greek mu
    "−": "-",
    "–": "-",
    "—": " — ",
}

_MATH_FONT_RE = re.compile(
    r"(cmmi|cmsy|cmex|math|italic|oblique|stix|mtmi|symbol|reguital|slanted|lmmath)",
    re.IGNORECASE,
)

# Characters that separate hoverable word/variable tokens
_SPLIT_CHARS = set(" \t\r\n,;:()[]{}=+-*/<>∈∉≤≥≈≠≡≜∝∑∏∫∂∇·×÷|!?'\"“”‘’")
_WHITESPACE_CHARS = set(" \t\r\n")
_GREEK_RE = re.compile(r"^[α-ωΑ-Ω]$")


def normalize_math_text(text: str) -> str:
    """Fold Unicode mathematical alphanumeric characters to standard ASCII/Greek."""
    out: list[str] = []
    for ch in text:
        if ch in _MATH_ITALIC_GREEK_FIX:
            out.append(_MATH_ITALIC_GREEK_FIX[ch])
            continue
        code = ord(ch)
        if 0x1D400 <= code <= 0x1D7FF:
            out.append(unicodedata.normalize("NFKC", ch))
        else:
            out.append(ch)
    return "".join(out)


def is_math_font(font_name: str, flags: int, text: str) -> bool:
    """Heuristic: True if the span uses an italic/math font or Greek/math symbols."""
    if flags & 2:  # PyMuPDF italic flag
        return True
    if _MATH_FONT_RE.search(font_name or ""):
        return True
    for ch in text:
        code = ord(ch)
        if 0x1D400 <= code <= 0x1D7FF or 0x0370 <= code <= 0x03FF:
            return True
    return False


@dataclass
class Token:
    index: int
    page: int
    text: str
    normalized: str
    x0: float
    y0: float
    x1: float
    y1: float
    is_math_font: bool
    font_size: float
    line_id: int
    eq_ref: str | None = None
    cite_ref: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "index": self.index,
            "page": self.page,
            "text": self.text,
            "normalized": self.normalized,
            "x0": round(self.x0, 5),
            "y0": round(self.y0, 5),
            "x1": round(self.x1, 5),
            "y1": round(self.y1, 5),
            "is_math_font": self.is_math_font,
        }
        if self.eq_ref is not None:
            d["eq_ref"] = self.eq_ref
        if self.cite_ref is not None:
            d["cite_ref"] = self.cite_ref
        return d


@dataclass
class _RawPiece:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    math_font: bool
    line_id: int
    is_punct: bool = False
    accent_prefix: str | None = None


def _detect_accent_prefix(text: str, font_name: str) -> str | None:
    """Detect standalone LaTeX accent glyphs (tilde, widetilde, hat, widehat)."""
    t = text.strip()
    if not t:
        return None
    if t in {"˜", "~", "\u0303", "\u02dc", "\ufffd"}:
        return "~"
    if t in {"ˆ", "\u0302", "\u02c6"}:
        return "^"
    if "cmex" in (font_name or "").lower():
        if t in {"e", "f", "g"}:
            return "~"
        if t in {"b", "c", "d"}:
            return "^"
    return None


def _is_accent_pair(acc: _RawPiece, target: _RawPiece) -> bool:
    """Return True if `acc` is a tilde/hat accent sitting over/before `target`."""
    if not acc.accent_prefix or target.is_punct or target.accent_prefix:
        return False
    if not re.match(r"^[A-Za-zα-ωΑ-Ω]", target.text):
        return False
    # Accent must horizontally overlap or sit immediately before target
    gap = target.x0 - acc.x1
    overlap = min(acc.x1, target.x1) - max(acc.x0, target.x0)
    if overlap < -acc.size * 0.35 and gap > acc.size * 0.45:
        return False
    if target.x1 < acc.x0 - acc.size * 0.3:
        return False
    return True


def _can_be_subscript_base(text: str) -> bool:
    if len(text) == 1 and (text.isalpha() or _GREEK_RE.match(text)):
        return True
    if re.match(r"^[A-Za-zα-ωΑ-Ω]{1,2}$", text) and text.lower() not in {
        "in", "of", "to", "is", "as", "by", "or", "an", "at", "on", "be", "we",
        "if", "it", "no", "so", "do", "up", "he", "me", "my", "us",
    }:
        return True
    return False


def _can_be_subscript_part(text: str) -> bool:
    return bool(re.match(r"^[A-Za-z0-9α-ωΑ-Ω,+-]{1,8}$", text))


def _is_subscript_pair(base: _RawPiece, sub: _RawPiece) -> bool:
    """Detect whether `sub` is visually a subscript immediately following `base`."""
    if base.is_punct or sub.is_punct:
        return False
    if not _can_be_subscript_base(base.text):
        return False
    if not _can_be_subscript_part(sub.text):
        return False
    if sub.size >= base.size * 0.88:
        return False
    base_h = max(base.y1 - base.y0, base.size * 0.7, 1.0)
    dx = sub.x0 - base.x1
    if dx < -base.size * 0.35 or dx > base.size * 0.45:
        return False
    base_mid = (base.y0 + base.y1) / 2.0
    sub_mid = (sub.y0 + sub.y1) / 2.0
    if sub_mid <= base_mid + base_h * 0.08:
        return False
    if sub.y0 > base.y1 + base_h * 0.45:
        return False
    return True


def _extract_pieces_from_line(
    line: dict[str, Any], line_id: int
) -> list[_RawPiece]:
    """Split a PyMuPDF rawdict line into word/symbol pieces and punctuation pieces."""
    pieces: list[_RawPiece] = []
    for span in line.get("spans", []):
        chars = span.get("chars", [])
        if not chars:
            continue
        font_name = span.get("font", "")
        flags = int(span.get("flags", 0))
        size = float(span.get("size", 10.0))

        buf_chars: list[str] = []
        bx0 = by0 = float("inf")
        bx1 = by1 = float("-inf")

        def flush() -> None:
            nonlocal buf_chars, bx0, by0, bx1, by1
            if not buf_chars:
                return
            raw_text = "".join(buf_chars)
            norm_text = normalize_math_text(raw_text).strip()
            trailing_dot = False
            if norm_text.endswith(".") and len(norm_text) > 1 and not re.match(r"^\d+\.\d+$", norm_text):
                norm_text = norm_text[:-1]
                trailing_dot = True
            if norm_text:
                accent = _detect_accent_prefix(norm_text, font_name)
                pieces.append(
                    _RawPiece(
                        text=norm_text,
                        x0=bx0,
                        y0=by0,
                        x1=bx1,
                        y1=by1,
                        size=size,
                        math_font=is_math_font(font_name, flags, raw_text) or (accent is not None),
                        line_id=line_id,
                        is_punct=False,
                        accent_prefix=accent,
                    )
                )
            if trailing_dot:
                pieces.append(
                    _RawPiece(
                        text=".",
                        x0=bx1,
                        y0=by0,
                        x1=bx1,
                        y1=by1,
                        size=size,
                        math_font=False,
                        line_id=line_id,
                        is_punct=True,
                    )
                )
            buf_chars = []
            bx0 = by0 = float("inf")
            bx1 = by1 = float("-inf")

        for ch_obj in chars:
            c = ch_obj.get("c", "")
            bbox = ch_obj.get("bbox")
            if not c or not bbox:
                continue
            c_norm = normalize_math_text(c)
            if c in _WHITESPACE_CHARS:
                flush()
                continue
            if c in _SPLIT_CHARS or c_norm.strip() in _SPLIT_CHARS:
                flush()
                pieces.append(
                    _RawPiece(
                        text=c_norm.strip() or c,
                        x0=bbox[0],
                        y0=bbox[1],
                        x1=bbox[2],
                        y1=bbox[3],
                        size=size,
                        math_font=False,
                        line_id=line_id,
                        is_punct=True,
                    )
                )
                continue
            if c == "." and not buf_chars:
                pieces.append(
                    _RawPiece(
                        text=".",
                        x0=bbox[0],
                        y0=bbox[1],
                        x1=bbox[2],
                        y1=bbox[3],
                        size=size,
                        math_font=False,
                        line_id=line_id,
                        is_punct=True,
                    )
                )
                continue
            buf_chars.append(c)
            bx0 = min(bx0, bbox[0])
            by0 = min(by0, bbox[1])
            bx1 = max(bx1, bbox[2])
            by1 = max(by1, bbox[3])
        flush()

    # 1. Merge subscript pairs (e.g. d + k -> d_k, W + Q -> W_Q, S + n -> S_n)
    sub_merged: list[_RawPiece] = []
    i = 0
    while i < len(pieces):
        cur = pieces[i]
        if not cur.accent_prefix and i + 1 < len(pieces) and _is_subscript_pair(cur, pieces[i + 1]):
            nxt = pieces[i + 1]
            sub_merged.append(
                _RawPiece(
                    text=f"{cur.text}_{nxt.text}",
                    x0=min(cur.x0, nxt.x0),
                    y0=min(cur.y0, nxt.y0),
                    x1=max(cur.x1, nxt.x1),
                    y1=max(cur.y1, nxt.y1),
                    size=cur.size,
                    math_font=True,
                    line_id=cur.line_id,
                    is_punct=False,
                )
            )
            i += 2
        else:
            sub_merged.append(cur)
            i += 1

    # 2. Merge accent prefixes (e.g. ~ + S_n -> ~S_n, ~ + s_n -> ~s_n, ~ + E -> ~E)
    merged: list[_RawPiece] = []
    i = 0
    while i < len(sub_merged):
        cur = sub_merged[i]
        if cur.accent_prefix and i + 1 < len(sub_merged) and _is_accent_pair(cur, sub_merged[i + 1]):
            nxt = sub_merged[i + 1]
            merged.append(
                _RawPiece(
                    text=f"{cur.accent_prefix}{nxt.text}",
                    x0=min(cur.x0, nxt.x0),
                    y0=min(cur.y0, nxt.y0),
                    x1=max(cur.x1, nxt.x1),
                    y1=max(cur.y1, nxt.y1),
                    size=nxt.size,
                    math_font=True,
                    line_id=nxt.line_id,
                    is_punct=False,
                )
            )
            i += 2
        else:
            merged.append(cur)
            i += 1
    return merged


def _extract_title(doc: fitz.Document, fallback_name: str) -> str:
    meta_title = (doc.metadata or {}).get("title") or ""
    meta_title = meta_title.strip()
    if meta_title and len(meta_title) >= 4 and meta_title.lower() not in {"untitled", "document"}:
        return meta_title

    if len(doc) > 0:
        page = doc[0]
        raw = page.get_text("dict")
        best_size = 0.0
        best_lines: list[str] = []
        for block in raw.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                max_sz = max(s.get("size", 0.0) for s in spans)
                txt = "".join(s.get("text", "") for s in spans).strip()
                if not txt or len(txt) < 3:
                    continue
                if max_sz > best_size + 0.5:
                    best_size = max_sz
                    best_lines = [txt]
                elif abs(max_sz - best_size) <= 0.5 and len(best_lines) < 3:
                    best_lines.append(txt)
        if best_lines:
            candidate = " ".join(best_lines).strip()
            if len(candidate) <= 220:
                return candidate

    return fallback_name


def parse_pdf(pdf_bytes: bytes, fallback_title: str = "Untitled Paper") -> dict[str, Any]:
    """Parse a PDF into pages, hoverable tokens, and an aligned text stream."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        title = _extract_title(doc, fallback_title)
        pages_out: list[dict[str, Any]] = []
        all_tokens: list[Token] = []
        text_parts: list[str] = []
        # Each entry: (char_start, char_end, token_index, page_num)
        char_spans: list[tuple[int, int, int, int]] = []
        cur_offset = 0
        token_index = 0
        line_counter = 0

        def emit_str(s: str) -> int:
            nonlocal cur_offset
            start = cur_offset
            text_parts.append(s)
            cur_offset += len(s)
            return start

        for page_idx in range(len(doc)):
            page = doc[page_idx]
            page_num = page_idx + 1
            width = float(page.rect.width) or 1.0
            height = float(page.rect.height) or 1.0

            raw = page.get_text("rawdict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
            page_tokens: list[Token] = []

            blocks = [b for b in raw.get("blocks", []) if b.get("type") == 0]
            for block in blocks:
                for line in block.get("lines", []):
                    line_counter += 1
                    pieces = _extract_pieces_from_line(line, line_counter)
                    bracket_depth = 0
                    for idx_p, piece in enumerate(pieces):
                        if piece.is_punct:
                            if piece.text == "[":
                                bracket_depth += 1
                            elif piece.text == "]" and bracket_depth > 0:
                                bracket_depth -= 1
                            # Glue ":=" together when ":" is immediately followed by "="
                            if piece.text == "=" and cur_offset > 0 and text_parts[-1] == ":":
                                emit_str("=")
                            # Attach closing punctuation tightly, space around operators
                            elif piece.text in ".,;:)]}":
                                emit_str(piece.text)
                            elif piece.text in "([{":
                                if cur_offset > 0 and not text_parts[-1].endswith((" ", "\n", "(", "[", "{")):
                                    emit_str(" ")
                                emit_str(piece.text)
                            else:
                                if cur_offset > 0 and not text_parts[-1].endswith((" ", "\n")):
                                    emit_str(" ")
                                emit_str(piece.text)
                            continue

                        norm = piece.text.strip(".,;:()[]{}")
                        if not norm:
                            continue

                        # Check if this token is wrapped directly in parentheses like "(1.2)"
                        prev_is_lparen = idx_p > 0 and pieces[idx_p - 1].is_punct and pieces[idx_p - 1].text == "("
                        next_is_rparen = idx_p + 1 < len(pieces) and pieces[idx_p + 1].is_punct and pieces[idx_p + 1].text == ")"
                        in_parens = prev_is_lparen and next_is_rparen

                        # Check if this token is a numeric citation inside square brackets like "[3]" or "[4, 5]"
                        cite_num = (
                            norm
                            if bracket_depth > 0 and re.match(r"^\d{1,3}$", norm)
                            else None
                        )

                        if cur_offset > 0 and not text_parts[-1].endswith((" ", "\n", "(", "[", "{")):
                            emit_str(" ")
                        c_start = emit_str(piece.text)
                        c_end = cur_offset

                        tok = Token(
                            index=token_index,
                            page=page_num,
                            text=piece.text,
                            normalized=norm,
                            x0=max(0.0, min(1.0, piece.x0 / width)),
                            y0=max(0.0, min(1.0, piece.y0 / height)),
                            x1=max(0.0, min(1.0, piece.x1 / width)),
                            y1=max(0.0, min(1.0, piece.y1 / height)),
                            is_math_font=piece.math_font,
                            font_size=piece.size,
                            line_id=piece.line_id,
                            eq_ref=(
                                norm
                                if in_parens and re.match(r"^\d{1,3}\.\d{1,2}[a-z]?$", norm)
                                else None
                            ),
                            cite_ref=cite_num,
                        )
                        page_tokens.append(tok)
                        all_tokens.append(tok)
                        char_spans.append((c_start, c_end, token_index, page_num))
                        token_index += 1
                    emit_str("\n")
                emit_str("\n")

            pages_out.append(
                {
                    "page": page_num,
                    "width": width,
                    "height": height,
                    "tokens": page_tokens,
                }
            )

        # Tag equation references like "Eq. (2)", "Equation 3", "Eqs. (1) and (2)"
        _eq_num_re = re.compile(r"^\d{1,3}(?:\.\d{1,2})?[a-z]?$")
        _eq_kw = {"eq", "eqs", "equation", "equations"}
        n_tok = len(all_tokens)
        for idx_t, tok in enumerate(all_tokens):
            low = tok.normalized.lower()
            if low in _eq_kw and idx_t + 1 < n_tok:
                nxt = all_tokens[idx_t + 1]
                if nxt.page == tok.page and _eq_num_re.match(nxt.normalized):
                    tok.eq_ref = nxt.normalized
                    nxt.eq_ref = nxt.normalized
                    if low in {"eqs", "equations"} and idx_t + 3 < n_tok:
                        mid = all_tokens[idx_t + 2].normalized.lower()
                        nxt2 = all_tokens[idx_t + 3]
                        if mid in {"and", "to"} and nxt2.page == tok.page and _eq_num_re.match(nxt2.normalized):
                            nxt2.eq_ref = nxt2.normalized

        for page_entry in pages_out:
            page_entry["tokens"] = [t.to_dict() for t in page_entry["tokens"]]

        return {
            "title": title,
            "num_pages": len(doc),
            "pages": pages_out,
            "all_tokens": all_tokens,
            "full_text": "".join(text_parts),
            "char_spans": char_spans,
        }
    finally:
        doc.close()
