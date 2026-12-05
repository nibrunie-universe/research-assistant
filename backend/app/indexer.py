"""Scientific paper variable & definition indexing engine.

Extracts variable definitions from parsed PDF text along with exact token
positions so the reader only displays definitions that appeared *previously*
in the paper relative to the hovered word.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass
from typing import Any


# Single-character Greek symbols commonly used as scientific variables
GREEK_CHARS = "αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ"

# Common English words that must never be indexed as variables
STOPWORDS = {
    "the", "and", "for", "are", "but", "not", "you", "all", "can", "her",
    "was", "one", "our", "out", "day", "get", "has", "him", "his", "how",
    "its", "may", "new", "now", "old", "see", "two", "way", "who", "boy",
    "did", "let", "put", "say", "she", "too", "use", "with", "that", "this",
    "from", "have", "were", "been", "they", "will", "what", "when", "make",
    "like", "time", "just", "know", "take", "into", "year", "your", "good",
    "some", "than", "them", "then", "look", "only", "come", "over", "also",
    "back", "after", "work", "first", "well", "even", "want", "give", "most",
    "very", "each", "such", "both", "much", "more", "many", "here", "where",
    "which", "while", "these", "those", "their", "there", "about", "other",
    "could", "would", "should", "since", "hence", "thus", "note", "show",
    "used", "using", "given", "based", "model", "models", "data", "paper",
    "table", "figure", "section", "equation", "theorem", "lemma", "proof",
    "fig", "eq", "sec", "tab", "ref", "al", "et", "vs", "eg", "ie",
    "in", "is", "it", "of", "on", "or", "to", "as", "at", "be", "by", "do",
    "go", "he", "if", "me", "my", "no", "so", "up", "us", "we", "an",
    "set", "per", "via", "non", "pre", "sub", "max", "min", "sum", "log",
    "exp", "sin", "cos", "tan", "arg", "lim", "inf", "sup", "dim", "det",
    "true", "false", "null", "none", "zero", "unit", "step", "rate", "size",
    "norm", "loss", "cost", "risk", "term", "form", "case", "part", "type",
    "same", "high", "low", "best", "full", "next", "last", "real", "free",
    "open", "line", "list", "pair", "rank", "sign", "span", "task", "test",
    "text", "tree", "view", "word", "code", "name", "page", "file", "item",
    "layer", "input", "output", "value", "vector", "matrix", "scalar",
    "state", "space", "graph", "point", "score", "token", "batch", "head",
    "query", "key", "keys", "bias", "mask", "node", "edge", "path", "grid",
}

# Ambiguous 1-letter words in English prose that require math-font context on hover
MATH_CONTEXT_REQUIRED_SYMBOLS = {"a", "I"}

# Scientific quantity / entity cue nouns for appositive detection ("the learning rate η")
APPOSITIVE_CUE_NOUNS = {
    "rate", "rates", "dimension", "dimensions", "dimensionality", "size",
    "number", "count", "length", "width", "height", "depth", "matrix",
    "matrices", "vector", "vectors", "tensor", "tensors", "set", "sets",
    "space", "function", "functions", "functional", "loss", "objective",
    "weight", "weights", "parameter", "parameters", "hyperparameter",
    "coefficient", "coefficients", "threshold", "temperature", "probability",
    "probabilities", "distribution", "variance", "covariance", "mean",
    "average", "layer", "layers", "head", "heads", "state", "states",
    "token", "tokens", "embedding", "embeddings", "representation",
    "representations", "sequence", "sequences", "batch", "step", "steps",
    "index", "indices", "horizon", "radius", "norm", "distance", "metric",
    "error", "bound", "constant", "factor", "ratio", "scale", "scaling",
    "budget", "capacity", "energy", "entropy", "gradient", "gradients",
    "momentum", "decay", "margin", "penalty", "prior", "posterior",
    "kernel", "filter", "channel", "channels", "feature", "features",
    "label", "labels", "output", "outputs", "input", "inputs", "query",
    "queries", "key", "keys", "value", "values", "score", "scores", "mask",
    "bias", "activation", "target", "targets", "sample", "samples",
    "dataset", "corpus", "vocabulary", "graph", "node", "nodes", "edge",
    "edges", "path", "policy", "reward", "action", "discount", "flux",
    "mass", "velocity", "force", "field", "frequency", "wavelength",
    "phase", "amplitude", "density", "pressure", "volume", "charge",
    "current", "voltage", "resistance", "conductivity", "time", "period",
    "interval", "signal", "noise", "residual", "projection", "operator",
    "mapping", "map", "transform", "transformation", "manifold", "domain",
    "range", "rank", "degree", "order", "exponent", "power", "limit",
    "tolerance", "precision", "recall", "accuracy", "variance", "deviation",
    "regularization", "regularizer", "dropout", "stride", "padding",
    "window", "context", "attention", "logit", "logits", "hidden",
}

# Regex building block for a candidate variable symbol
_SYM_SUB = rf"[A-Za-z{GREEK_CHARS}][A-Za-z0-9]{{0,2}}_[A-Za-z0-9{GREEK_CHARS},+\-]{{1,10}}['*]?"
_SYM_SINGLE = rf"[A-Za-z{GREEK_CHARS}]['*]?"
_SYM_ALNUM = rf"[A-Za-z{GREEK_CHARS}][0-9]{{1,2}}"
_SYM_SHORT_CAPS = r"[A-Z]{2,4}"

# Strict math symbol (single letter, Greek, subscripted, or letter+digit)
STRICT_SYM_PAT = rf"(?:{_SYM_SUB}|{_SYM_ALNUM}|{_SYM_SINGLE})"
# Broader symbol for explicit definition patterns ("denoted by KL", "queries (Q)")
EXPLICIT_SYM_PAT = rf"(?:{_SYM_SUB}|{_SYM_ALNUM}|{_SYM_SHORT_CAPS}|{_SYM_SINGLE})"

_VALID_STRICT_RE = re.compile(rf"^{STRICT_SYM_PAT}$")
_VALID_EXPLICIT_RE = re.compile(rf"^{EXPLICIT_SYM_PAT}$")


def is_valid_variable(symbol: str, allow_short_caps: bool = False) -> bool:
    """Return True if `symbol` looks like a scientific/mathematical variable."""
    s = symbol.strip()
    if not s or len(s) > 16:
        return False
    if s.isdigit():
        return False
    if s.lower() in STOPWORDS:
        return False
    if allow_short_caps:
        return bool(_VALID_EXPLICIT_RE.match(s))
    return bool(_VALID_STRICT_RE.match(s))


def _clean_definition(text: str) -> str:
    """Trim whitespace, trailing punctuation, and overly long clauses."""
    d = re.sub(r"\s+", " ", text).strip()
    d = d.strip(" ,;:.—-")
    # Trim trailing clause connectors if left dangling
    d = re.sub(r"\s+(?:and|or|where|which|while|with|that|as|in|for|of|to)$", "", d, flags=re.IGNORECASE)
    d = d.strip(" ,;:.—-")
    if len(d) > 180:
        # Cut cleanly at nearest comma/space before 180 chars
        cut = d[:180].rsplit(" ", 1)[0]
        d = cut.rstrip(" ,;:") + "…"
    return d


_PURE_FILLER_WORDS = {
    "the", "and", "for", "are", "but", "not", "you", "all", "can", "was",
    "were", "been", "has", "have", "had", "this", "that", "these", "those",
    "with", "from", "into", "over", "also", "just", "only", "very", "such",
    "each", "both", "some", "more", "most", "when", "where", "which", "while",
    "here", "there", "then", "than", "thus", "hence", "since", "even", "well",
    "in", "is", "it", "of", "on", "or", "to", "as", "at", "be", "by", "we",
    "an", "if", "no", "so", "do", "up", "he", "she", "they", "them", "their",
}


def _is_good_definition(defn: str, symbol: str) -> bool:
    if not defn or len(defn) < 3:
        return False
    if defn.lower() == symbol.lower():
        return False
    words = re.findall(r"[A-Za-z]{2,}", defn)
    if not words:
        return False
    # Reject definitions that are only filler stopwords
    if all(w.lower() in _PURE_FILLER_WORDS for w in words):
        return False
    return True


@dataclass
class DefinitionEntry:
    symbol: str
    definition: str
    context: str
    page: int
    token_index: int
    require_math_context: bool
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "definition": self.definition,
            "context": self.context,
            "page": self.page,
            "token_index": self.token_index,
            "require_math_context": self.require_math_context,
        }


def _split_sentences_with_offsets(full_text: str) -> list[tuple[str, int, int]]:
    """Split full_text into sentences while preserving exact char offsets in full_text.

    Single newlines are replaced 1-to-1 with spaces so every char offset matches
    `char_spans` from `parse_pdf`. Paragraph breaks (\\n\\n) always split sentences.
    """
    # Replace single \n with space, keep \n\n as paragraph separator marker
    # We do this carefully 1-to-1 so len(flat) == len(full_text)
    chars = list(full_text)
    n = len(chars)
    para_breaks: list[tuple[int, int]] = []
    i = 0
    while i < n:
        if chars[i] == "\n":
            j = i
            while j < n and chars[j] == "\n":
                j += 1
            if j - i >= 2:
                para_breaks.append((i, j))
            else:
                chars[i] = " "
            i = j
        else:
            i += 1
    flat = "".join(chars)

    # First split into paragraphs by para_breaks
    paragraphs: list[tuple[int, int]] = []
    cursor = 0
    for b_start, b_end in para_breaks:
        if b_start > cursor:
            paragraphs.append((cursor, b_start))
        cursor = b_end
    if cursor < n:
        paragraphs.append((cursor, n))

    abbrevs = ("fig.", "eq.", "eqs.", "sec.", "tab.", "ref.", "dr.", "prof.", "no.", "vs.", "al.", "e.g.", "i.e.", "etc.")
    sentences: list[tuple[str, int, int]] = []

    for p_start, p_end in paragraphs:
        seg = flat[p_start:p_end]
        s_start = 0
        for m in re.finditer(r"([.!?])\s+(?=[A-Z0-9\(α-ωΑ-Ω])", seg):
            end_pos = m.start() + 1
            prefix = seg[max(0, end_pos - 8):end_pos].lower()
            if any(prefix.endswith(ab) for ab in abbrevs):
                continue
            sent = seg[s_start:end_pos].strip()
            if sent:
                lead = len(seg[s_start:end_pos]) - len(seg[s_start:end_pos].lstrip())
                sentences.append((sent, p_start + s_start + lead, p_start + end_pos))
            s_start = m.end()
        tail = seg[s_start:].strip()
        if tail:
            lead = len(seg[s_start:]) - len(seg[s_start:].lstrip())
            sentences.append((tail, p_start + s_start + lead, p_end))

    return sentences


def _lookup_token_at_char(
    char_pos: int,
    span_starts: list[int],
    char_spans: list[tuple[int, int, int, int]],
) -> tuple[int, int]:
    """Return (token_index, page) for the token at or immediately after `char_pos`."""
    if not char_spans:
        return (0, 1)
    idx = bisect.bisect_right(span_starts, char_pos) - 1
    if idx < 0:
        idx = 0
    if idx >= len(char_spans):
        idx = len(char_spans) - 1
    _, _, tok_idx, page = char_spans[idx]
    return (tok_idx, page)


# Precompiled regexes for scientific variable definition extraction

# 1. "where ..." / "here, ..." / "in which ..."
_WHERE_INTRO_RE = re.compile(
    r"\b(?:where|in which|here,)\s+(.+)",
    re.IGNORECASE,
)

# Multi-symbol clause: "W_Q, W_K, and W_V are learned projection matrices"
_MULTI_SYM_CLAUSE_RE = re.compile(
    rf"^({EXPLICIT_SYM_PAT}(?:\s*,\s*{EXPLICIT_SYM_PAT})*(?:\s*,?\s*and\s+{EXPLICIT_SYM_PAT}))\s+"
    rf"(?:∈\s*[^,.;]+?\s+)?(?:are|denote|represent)\s+(.+)$",
    re.IGNORECASE,
)

# Single-symbol clause: "d_k is the dimension of the keys"
_SINGLE_SYM_CLAUSE_RE = re.compile(
    rf"^({EXPLICIT_SYM_PAT})(?:\s*(?:∈|:)\s*[^,.;]+?)?\s+"
    rf"(?:is|are|denotes?|represents?|gives?|specifies?|controls?|measures?|indicates?|defines?|refers to|stands for|corresponds to)\s+(.+)$",
    re.IGNORECASE,
)

# 2. "Let X be ..." / "Let θ ∈ R^d denote ..."
_LET_RE = re.compile(
    rf"\bLet\s+({EXPLICIT_SYM_PAT}(?:\s*,\s*{EXPLICIT_SYM_PAT})*(?:\s*,?\s*and\s+{EXPLICIT_SYM_PAT})?)"
    rf"(?:\s*(?:∈|:)\s*[^,.;]+?)?\s+"
    rf"(?:be|denote|represent)\s+((?:(?!,\s*(?:and\s+)?let\b|;\s*let\b)[^.;])+)",
    re.IGNORECASE,
)

# 3a. "We denote <DEF> by/as <SYM>" / "<DEF>, denoted by/as <SYM>"
_DENOTED_BY_RE = re.compile(
    rf"(?:\bwe\s+(?:denote|represent|write)\s+|\b(?:the|a|an)\s+)([A-Za-z][A-Za-z0-9\-\s]{{2,65}}?)"
    rf"(?:,?\s+denoted\s+(?:by|as)?|\s+(?:by|as))\s+({EXPLICIT_SYM_PAT})(?=[\s,.;:)\]]|$)",
    re.IGNORECASE,
)

# 3b. "We define <SYM> as/to be <DEF>"
_DEFINE_AS_RE = re.compile(
    rf"\b(?:we\s+)?define\s+({EXPLICIT_SYM_PAT})(?:\s*(?:∈|:)\s*[^,.;]+?)?\s+(?:as|to be)\s+((?:(?!,\s*(?:and\s+)?(?:define|let)\b)[^.;])+)",
    re.IGNORECASE,
)

# 3c. "<SYM> denotes/represents/is defined as/refers to/stands for <DEF>"
_SYM_DENOTES_RE = re.compile(
    rf"(?:^|[\s,;(])({EXPLICIT_SYM_PAT})(?:\s*(?:∈|:)\s*[^,.;]+?)?\s+"
    rf"(?:denotes|represents|is defined as|is called|refers to|stands for)\s+([^.;]+)",
    re.IGNORECASE,
)

# 4a. Parenthetical: "the learning rate (η)", "queries (Q)"
_PAREN_DEF_SYM_RE = re.compile(
    rf"\b(?:(?:the|a|an)\s+)?([A-Za-z][A-Za-z0-9\-]*(?:\s+[A-Za-z][A-Za-z0-9\-]*){{0,3}})\s*\(\s*({EXPLICIT_SYM_PAT})\s*\)",
)

# 4b. Parenthetical reversed: "Q (the query matrix)", "α (learning rate)"
_PAREN_SYM_DEF_RE = re.compile(
    rf"(?:^|[\s,;])({STRICT_SYM_PAT})\s*\(\s*([A-Za-z][A-Za-z0-9\-\s]{{3,60}})\s*\)",
)

# 5. Inline appositive: "the learning rate η", "the number of layers L"
_APPOSITIVE_RE = re.compile(
    rf"\b(?:the|a|an)\s+([a-z][a-z\-]*(?:\s+(?:of|for|per)?\s*[a-z][a-z\-]*){{0,3}})\s+({STRICT_SYM_PAT})(?=[\s,.;:)\]]|$)",
)

_CLAUSE_VERB_RE = re.compile(
    r"\b(?:is|are|denotes?|represents?|gives?|specifies?|controls?|measures?|indicates?|defines?|refers|stands|corresponds)\b",
    re.IGNORECASE,
)

_APPOSITIVE_BLOCK_WORDS = {
    "when", "where", "while", "that", "which", "who", "whom", "whose",
    "even", "also", "then", "than", "if", "because", "although", "though",
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had",
    "computes", "becomes", "remains", "confirms", "reduces", "increases",
    "satisfies", "preserves", "stabilizes", "concentrate", "equals", "in",
}

# 6. Explicit equation definition: "L(θ) := ..." or "Z ≜ ..."
_EQ_DEF_RE = re.compile(
    rf"(?:^|[\s,;])({EXPLICIT_SYM_PAT})(?:\([^)]{{1,20}}\))?\s*(?::=|≜|≡)\s*([^.;\n]{{2,90}})",
)

# 7. Notation table line: "θ : model parameters" or "η — step size"
_TABLE_DEF_RE = re.compile(
    rf"^\s*({EXPLICIT_SYM_PAT})\s*(?::|—)\s*([A-Za-z][^.;\n]{{3,100}})$",
)


def _split_where_clauses(body: str) -> list[tuple[str, int]]:
    """Split a 'where ...' body into sub-clauses on semicolons / ', and ' / ', ' outside parens."""
    clauses: list[tuple[str, int]] = []
    depth = 0
    start = 0
    n = len(body)
    i = 0
    while i < n:
        ch = body[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}" and depth > 0:
            depth -= 1
        elif depth == 0:
            if ch == ";":
                seg = body[start:i].strip()
                if seg:
                    clauses.append((seg, start))
                start = i + 1
            elif ch == ",":
                # Peek ahead: split only if the current segment already has a defining verb
                # (so "W_Q, W_K, and W_V are ..." stays together as one multi-symbol clause!)
                seg_so_far = body[start:i]
                if _CLAUSE_VERB_RE.search(seg_so_far):
                    rest = body[i + 1:].lstrip()
                    if rest.lower().startswith("and "):
                        rest_after_and = rest[4:].lstrip()
                        if re.match(rf"^{EXPLICIT_SYM_PAT}\s+(?:∈|:|is|are|denotes?|represents?|gives?|specifies?|controls?|measures?|indicates?|defines?)", rest_after_and, re.IGNORECASE):
                            seg = seg_so_far.strip()
                            if seg:
                                clauses.append((seg, start))
                            and_idx = body.lower().find("and ", i + 1)
                            start = and_idx + 4
                            i = start
                            continue
                    elif re.match(rf"^{EXPLICIT_SYM_PAT}\s+(?:∈|:|is|are|denotes?|represents?|gives?|specifies?|controls?|measures?|indicates?|defines?)", rest, re.IGNORECASE):
                        seg = seg_so_far.strip()
                        if seg:
                            clauses.append((seg, start))
                        start = i + 1
        i += 1
    tail = body[start:].strip()
    if tail:
        clauses.append((tail, start))
    return clauses


def _split_symbol_list(sym_list_str: str) -> list[str]:
    parts = re.split(r"\s*,\s*and\s+|\s+and\s+|\s*,\s*", sym_list_str.strip())
    return [p.strip() for p in parts if p.strip()]


def index_variables(
    full_text: str,
    char_spans: list[tuple[int, int, int, int]],
) -> dict[str, list[dict[str, Any]]]:
    """Extract all scientific variable definitions ordered by position in the paper.

    Returns a dict mapping `symbol -> list of DefinitionEntry dicts` sorted by
    ascending `token_index`.
    """
    span_starts = [s[0] for s in char_spans]
    sentences = _split_sentences_with_offsets(full_text)

    # Deduplicate by (symbol, sentence_start) keeping highest confidence
    best_per_sent: dict[tuple[str, int], DefinitionEntry] = {}

    def record(
        symbol: str,
        raw_def: str,
        sent: str,
        sent_start: int,
        sym_char_pos: int,
        confidence: float,
        allow_short_caps: bool = False,
    ) -> None:
        sym = symbol.strip().rstrip(".,;:")
        if not is_valid_variable(sym, allow_short_caps=allow_short_caps):
            return
        defn = _clean_definition(raw_def)
        if not _is_good_definition(defn, sym):
            return
        tok_idx, page = _lookup_token_at_char(sym_char_pos, span_starts, char_spans)
        key = (sym, sent_start)
        existing = best_per_sent.get(key)
        if existing is None or confidence > existing.confidence:
            best_per_sent[key] = DefinitionEntry(
                symbol=sym,
                definition=defn,
                context=sent,
                page=page,
                token_index=tok_idx,
                require_math_context=(sym in MATH_CONTEXT_REQUIRED_SYMBOLS),
                confidence=confidence,
            )

    for sent, sent_start, _sent_end in sentences:
        # Pattern 1: "where ..." / "here, ..." / "in which ..."
        m_where = _WHERE_INTRO_RE.search(sent)
        if m_where:
            body = m_where.group(1)
            body_offset = sent_start + m_where.start(1)
            for clause, c_off in _split_where_clauses(body):
                clause_clean = clause.rstrip(".")
                m_multi = _MULTI_SYM_CLAUSE_RE.match(clause_clean)
                if m_multi:
                    syms = _split_symbol_list(m_multi.group(1))
                    defn = m_multi.group(2)
                    for s in syms:
                        record(s, defn, sent, sent_start, body_offset + c_off, 0.95, allow_short_caps=True)
                    continue
                m_single = _SINGLE_SYM_CLAUSE_RE.match(clause_clean)
                if m_single:
                    record(
                        m_single.group(1),
                        m_single.group(2),
                        sent,
                        sent_start,
                        body_offset + c_off,
                        0.95,
                        allow_short_caps=True,
                    )

        # Pattern 2: "Let X be/denote ..."
        for m in _LET_RE.finditer(sent):
            syms = _split_symbol_list(m.group(1))
            defn = m.group(2)
            for s in syms:
                record(s, defn, sent, sent_start, sent_start + m.start(1), 0.95, allow_short_caps=True)

        # Pattern 3a: "denoted by X" / "we denote ... by X"
        for m in _DENOTED_BY_RE.finditer(sent):
            record(m.group(2), m.group(1), sent, sent_start, sent_start + m.start(2), 0.92, allow_short_caps=True)

        # Pattern 3b: "We define X as ..."
        for m in _DEFINE_AS_RE.finditer(sent):
            record(m.group(1), m.group(2), sent, sent_start, sent_start + m.start(1), 0.92, allow_short_caps=True)

        # Pattern 3c: "X denotes/represents/is defined as ..."
        for m in _SYM_DENOTES_RE.finditer(sent):
            record(m.group(1), m.group(2), sent, sent_start, sent_start + m.start(1), 0.90, allow_short_caps=True)

        # Pattern 4a: Parenthetical "the learning rate (η)", "queries (Q)"
        for m in _PAREN_DEF_SYM_RE.finditer(sent):
            np = re.sub(r"^(?:and|or)\s+", "", m.group(1).strip(), flags=re.IGNORECASE).strip()
            sym = m.group(2).strip()
            if not np:
                continue
            words_np = np.split()
            # Keep only trailing noun phrase if leading words are verbs/clauses
            if words_np[0].lower() in {"section", "figure", "table", "equation", "appendix", "chapter", "algorithm", "step"}:
                continue
            for idx_w in range(len(words_np) - 1, -1, -1):
                if words_np[idx_w].lower() in _APPOSITIVE_BLOCK_WORDS:
                    np = " ".join(words_np[idx_w + 1:])
                    break
            record(sym, np, sent, sent_start, sent_start + m.start(2), 0.85, allow_short_caps=True)

        # Pattern 4b: Reversed parenthetical "Q (the query matrix)"
        for m in _PAREN_SYM_DEF_RE.finditer(sent):
            sym = m.group(1).strip()
            defn = m.group(2).strip()
            record(sym, defn, sent, sent_start, sent_start + m.start(1), 0.82, allow_short_caps=False)

        # Pattern 5: Inline appositive "the learning rate η", "the number of layers L"
        for m in _APPOSITIVE_RE.finditer(sent):
            np = m.group(1).strip()
            sym = m.group(2).strip()
            np_words = set(re.findall(r"[a-z]+", np.lower()))
            if np_words & _APPOSITIVE_BLOCK_WORDS:
                continue
            if not (np_words & APPOSITIVE_CUE_NOUNS):
                continue
            record(sym, np, sent, sent_start, sent_start + m.start(2), 0.78, allow_short_caps=False)

        # Pattern 6: Explicit equational definition "L(θ) := ..."
        for m in _EQ_DEF_RE.finditer(sent):
            record(m.group(1), f"defined as {m.group(2).strip()}", sent, sent_start, sent_start + m.start(1), 0.80, allow_short_caps=True)

        # Pattern 7: Notation table lines
        m_tab = _TABLE_DEF_RE.match(sent)
        if m_tab:
            record(m_tab.group(1), m_tab.group(2), sent, sent_start, sent_start + m_tab.start(1), 0.88, allow_short_caps=True)

    # Group by symbol, sorted by token_index ascending
    grouped: dict[str, list[DefinitionEntry]] = {}
    for entry in best_per_sent.values():
        grouped.setdefault(entry.symbol, []).append(entry)

    result: dict[str, list[dict[str, Any]]] = {}
    for sym, entries in grouped.items():
        entries.sort(key=lambda e: e.token_index)
        result[sym] = [e.to_dict() for e in entries]

    return result
