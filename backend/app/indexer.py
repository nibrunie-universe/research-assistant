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

# Regex building block for a candidate variable symbol (supports optional ~ / ^ accent)
_ACCENT_OPT = r"[~^]?"
_SYM_SUB = rf"{_ACCENT_OPT}[A-Za-z{GREEK_CHARS}][A-Za-z0-9]{{0,2}}_[A-Za-z0-9{GREEK_CHARS},+\-]{{1,10}}['*]?"
_SYM_SINGLE = rf"{_ACCENT_OPT}[A-Za-z{GREEK_CHARS}]['*]?"
_SYM_ALNUM = rf"{_ACCENT_OPT}[A-Za-z{GREEK_CHARS}][0-9]{{1,2}}"
_SYM_SHORT_CAPS = r"[A-Z]{2,4}"
# Lowercase short math operator/constant names (e.g. ufp, ulp, fl, eta, float, eps)
_SYM_LOWER_MATH = r"[a-z]{2,6}"

# Strict math symbol (single letter, Greek, subscripted, or letter+digit)
STRICT_SYM_PAT = rf"(?:{_SYM_SUB}|{_SYM_ALNUM}|{_SYM_SINGLE})"
# Broader symbol for explicit definition patterns ("denoted by KL", "by eta", "unit in the first place (ufp)")
EXPLICIT_SYM_PAT = rf"(?:{_SYM_SUB}|{_SYM_ALNUM}|{_SYM_SHORT_CAPS}|{_SYM_LOWER_MATH}|{_SYM_SINGLE})"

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
    kind: str = "variable"  # "variable" | "function"
    signature: str | None = None
    formula: str | None = None
    equation_number: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "symbol": self.symbol,
            "definition": self.definition,
            "context": self.context,
            "page": self.page,
            "token_index": self.token_index,
            "require_math_context": self.require_math_context,
            "kind": self.kind,
        }
        if self.signature:
            d["signature"] = self.signature
        if self.formula:
            d["formula"] = self.formula
        if self.equation_number:
            d["equation_number"] = self.equation_number
        return d


def _prettify_math_sum(expr: str) -> str:
    """Format PDF-split summations/products like '∑ n i = 1 | p_i |' -> '∑_{i=1}^{n} |p_i|'."""
    s = re.sub(r"\s+", " ", expr).strip()
    # Pattern: "∑ <upper> <var> = <lower>" (e.g. "∑ n i = 1 | p_i |")
    s = re.sub(
        r"([∑∏])\s+([A-Za-z0-9\-\+]+)\s+([a-z])\s*=\s*([A-Za-z0-9]+)\b",
        r"\1_{\3=\4}^{\2}",
        s,
    )
    # Clean spaces inside absolute value bars "| p_i |" -> "|p_i|"
    s = re.sub(r"\|\s+([^|]+?)\s+\|", r"|\1|", s)
    return s


def _split_sentences_with_offsets(full_text: str) -> list[tuple[str, int, int]]:
    """Split full_text into sentences while preserving exact char offsets in full_text.

    Single newlines are replaced 1-to-1 with spaces so every char offset matches
    `char_spans` from `parse_pdf`. Paragraph breaks (\\n\\n) split sentences EXCEPT
    when they fall inside a split summation/integral/math expression (e.g. '∑ n\\n\\ni = 1 |p_i|').
    """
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
                before = full_text[max(0, i - 30):i].rstrip()
                after = full_text[j:min(n, j + 30)].lstrip()
                is_math_cont = bool(
                    re.search(r"(?:[∑∏∫](?:\s+[A-Za-z0-9\-\+]+)?|:=|=)\s*$", before)
                    or re.match(r"^(?:[a-z]\s*=\s*[0-9a-zA-Z]|\||p_[a-z0-9])", after)
                )
                if is_math_cont:
                    for k in range(i, j):
                        chars[k] = " "
                else:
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

# 4a. Parenthetical: "the learning rate (η)", "queries (Q)", "unit in the first place (ufp)"
_PAREN_DEF_SYM_RE = re.compile(
    rf"\b(?:(?:the|a|an)\s+)?([A-Za-z][A-Za-z0-9\-]*(?:\s+[A-Za-z][A-Za-z0-9\-]*){{0,4}})\s*\(\s*({EXPLICIT_SYM_PAT})\s*\)",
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

# 8. Function definition patterns
# Named or symbolic function identifier: e.g. f, g, J, H, L_ce, Score, Attention, ufp, ulp, fl, float
_FUNC_NAME_PAT = rf"(?:{_SYM_SUB}|[A-Z][A-Za-z0-9]{{1,18}}|[a-z]{{2,6}}|[A-Za-z{GREEK_CHARS}])"
_FUNC_ARGS_PAT = rf"[A-Za-z0-9{GREEK_CHARS}_,\s·⋅\-\'˜~∘◦]{{1,36}}"

# Explicit function equation: "J(θ) = L_ce(θ) + λ H(A)" or "ufp(r) := 2^⌊log 2 |r|⌋"
_FUNC_EQ_RE = re.compile(
    rf"(?:^|[\s,;⇒])({_FUNC_NAME_PAT})\s*\(\s*({_FUNC_ARGS_PAT})\s*\)\s*(=|:=|:\s*=|≜|≡)\s*([^\n.;]{{1,140}})",
)

# Prose function definition: "ufp(˜E), the 'unit in the first place', denotes ..." or "Score(Q, K) computes ..."
_FUNC_PROSE_RE = re.compile(
    rf"(?:^|[\s,;])({_FUNC_NAME_PAT})\s*\(\s*({_FUNC_ARGS_PAT})\s*\)"
    rf"(?:\s*,\s*[^,.;]{{3,60}}\s*,)?\s+"
    rf"(?:computes?|maps?|returns?|measures?|outputs?|evaluates?|gives?|defines?|denotes?|represents?|is defined as|is)\s+([^.;]{{4,160}})",
    re.IGNORECASE,
)

# Inverted "Denote by <SYM>(·) <DEF>" or "We denote by <SYM> : R -> F <DEF>"
_DENOTE_BY_INV_RE = re.compile(
    rf"\b(?:we\s+)?denote\s+by\s+({_FUNC_NAME_PAT})"
    rf"(?:\s*\(\s*({_FUNC_ARGS_PAT})\s*\)|\s*:\s*([^,\n.]{{3,25}}?))?\s+"
    rf"((?:the|a|an)\s+[^.;]{{4,140}})",
    re.IGNORECASE,
)

# Appositive-tolerant "The <DEF>, <appositive>, is denoted by <SYM>"
_APPOS_DENOTED_RE = re.compile(
    rf"\b(?:the|a|an)\s+([A-Za-z][A-Za-z0-9\-\s]{{2,55}}?)\s*,\s*[^;]{{4,110}}?,\s*is\s+denoted\s+(?:by|as)\s+({EXPLICIT_SYM_PAT})(?=[\s,.;:)\]]|$)",
    re.IGNORECASE,
)

# Elided gapping after "denoted by": "..., and the <DEF> by <SYM>[, that is <EXTRA>]"
_GAPPED_BY_RE = re.compile(
    rf",\s+and\s+(?:the|a|an)\s+([A-Za-z][A-Za-z0-9\-\s]{{2,55}}?)\s+by\s+({EXPLICIT_SYM_PAT})"
    rf"(?:,\s*(?:that is|i\.e\.,?)\s+([^.;]{{4,100}}))?",
    re.IGNORECASE,
)

# Space dimension: "for p ∈ F n" (from LaTeX p \in \mathbb{F}^n)
_SPACE_DIM_RE = re.compile(
    rf"\b(?:for|let|with)\s+([a-zA-Z{GREEK_CHARS}])\s*∈\s*([A-Z])\s+([a-z])(?=[\s,.;:)\]]|$)",
)

# Quantified "let n floating-point numbers p_i ∈ F be given"
_LET_COUNT_RE = re.compile(
    rf"\blet\s+([a-z])\s+([a-z][a-z\-\s]{{3,45}}?)\s+(?:{_SYM_SUB}|[a-zA-Z])\s*∈",
    re.IGNORECASE,
)

# Numbered display equation on a line: "... = ... (2)"
_NUMBERED_EQ_LINE_RE = re.compile(
    r"^\s*(.+?(?:=|:=|≜|≡|≤|≥|≈).+?)\s*\(\s*(\d{1,3}(?:\.\d{1,2})?[a-z]?)\s*\)\s*$",
)

# Standalone equation number on its own line immediately following an equation line: "(2)"
_STANDALONE_EQ_NUM_RE = re.compile(
    r"^\s*\(\s*(\d{1,3}(?:\.\d{1,2})?[a-z]?)\s*\)\s*$",
)

_FUNC_STRUCTURAL_BLOCK = {
    "eq", "eqs", "equation", "equations", "fig", "figure", "table", "section",
    "theorem", "lemma", "corollary", "proposition", "definition", "algorithm",
    "appendix", "chapter", "case", "where", "when", "while", "with", "the",
    "given", "using", "after", "before", "under", "since", "because", "although",
    "if", "for", "and", "or", "not", "by", "in", "of", "to", "as", "at", "on",
    "let", "we", "our", "this", "that", "these", "those", "here", "there",
    "queries", "keys", "values", "notice", "assuming", "across", "during",
    "each", "both", "all", "some", "many", "most", "such", "from", "into",
}


def is_valid_function_name(name: str) -> bool:
    s = name.strip()
    if not s or len(s) > 20:
        return False
    if s.isdigit():
        return False
    if s.lower() in _FUNC_STRUCTURAL_BLOCK:
        return False
    # Lowercase multi-char words must not be common English stopwords
    if len(s) > 1 and s.islower() and s in STOPWORDS:
        return False
    return bool(re.match(rf"^{_FUNC_NAME_PAT}$", s))


def _looks_like_math_args(args: str) -> bool:
    """Verify parenthesized arguments look like math parameters (e.g. 'θ', 'Q, K', 'x, y')."""
    parts = [p.strip() for p in args.split(",") if p.strip()]
    if not parts or len(parts) > 6:
        return False
    for p in parts:
        # Each arg should be short (<= 12 chars) and not a multi-word English phrase
        if len(p) > 12 or len(p.split()) > 2:
            return False
        if p.lower() in {"the", "and", "for", "with", "from", "that", "this", "which"}:
            return False
    return True


def _clean_formula(expr: str) -> str:
    f = re.sub(r"\s+", " ", expr).strip()
    f = f.rstrip(" ,;.")
    return f


_MATH_FUNC_WORDS = {
    "ufp", "ulp", "eta", "fl", "float", "softmax", "max", "min", "log", "exp",
    "sin", "cos", "tan", "arg", "lim", "inf", "sup", "dim", "det", "realmin",
    "mod", "sgn", "eps", "abs", "var", "cov", "std", "tr", "diag", "rank",
    "with", "for", "and", "even", "provided", "where", "when", "if",
}

_PROSE_REF_BEFORE_EQ_RE = re.compile(
    r"(?:\.\s+[A-Z][a-z]+|\b(?:then|in|by|from|of|see|and|or|using|with|into|to|as|since|cf\.?|eq\.?|eqs\.?|equation|equations|yields|gives|implies|compare))\s*$",
    re.IGNORECASE,
)


def _is_math_or_eq_line(line: str) -> bool:
    """Return True if a line looks like part of a display equation block."""
    s = line.strip()
    if not s or len(s) > 165:
        return False
    # Count non-math English prose words (3+ letters, excluding math operators/connectors)
    all_words = re.findall(r"[A-Za-z]{3,}", s)
    prose_words = [w for w in all_words if w.lower() not in _MATH_FUNC_WORDS]
    math_op_count = sum(s.count(op) for op in ("=", ":= ", "≜", "≡", "≤", "≥", "≈", "⇒", "∈", "∑", "∏", "∫", "±", "·", "<", ">", "⌊", "⌋", "√", "∇"))

    if len(prose_words) >= 7:
        return False
    if re.search(r"\b(?:by|that|yields|gives|proves|satisfies|shows|namely|follows)\s*$", s, re.IGNORECASE) and len(prose_words) >= 4:
        return False
    if s.endswith(".") and len(prose_words) >= 4 and math_op_count < 2:
        return False
    if math_op_count >= 1:
        return True
    # Short connector/clause lines inside multi-line display equations ("and even", "provided n u < 1", "p_i) -")
    if len(prose_words) <= 3 and len(s) <= 45 and not s.endswith(":") and not s.lower().startswith(("is defined", "are easily", "more precisely")):
        return True
    return False


def index_equations(
    full_text: str,
    char_spans: list[tuple[int, int, int, int]],
) -> dict[str, dict[str, Any]]:
    """Extract numbered equations (single-line and multi-line) ordered by position.

    Returns a dict mapping equation number string (e.g. "1", "1.2") to:
      { number, formula, page, token_index, context }
    """
    span_starts = [s[0] for s in char_spans]
    equations: dict[str, dict[str, Any]] = {}

    # Split full_text into lines preserving exact character offsets
    lines: list[tuple[str, int, int]] = []
    pos = 0
    for raw_line in full_text.splitlines(keepends=True):
        stripped = raw_line.rstrip("\r\n")
        lines.append((stripped, pos, pos + len(stripped)))
        pos += len(raw_line)

    n_lines = len(lines)
    i = 0
    while i < n_lines:
        line_text, l_start, _l_end = lines[i]
        m = _NUMBERED_EQ_LINE_RE.match(line_text)
        if m:
            raw_lhs = m.group(1).strip()
            formula = _clean_formula(raw_lhs)
            eq_num = m.group(2).strip()
            # Reject prose lines that merely end with an in-text reference like "... . Then (2.9)"
            if (
                len(formula) <= 220
                and eq_num not in equations
                and not _PROSE_REF_BEFORE_EQ_RE.search(raw_lhs)
            ):
                tok_idx, page = _lookup_token_at_char(l_start, span_starts, char_spans)
                equations[eq_num] = {
                    "number": eq_num,
                    "formula": formula,
                    "page": page,
                    "token_index": tok_idx,
                    "context": formula,
                }
            i += 1
            continue

        # Handle standalone "(1.2)" or "(2)" line immediately following a single- or multi-line display equation
        m_num = _STANDALONE_EQ_NUM_RE.match(line_text)
        if m_num:
            eq_num = m_num.group(1).strip()
            if eq_num not in equations:
                collected: list[str] = []
                first_char_pos = l_start
                j = i - 1
                blank_run = 0
                while j >= 0 and len(collected) < 12:
                    prev_text, prev_start, _ = lines[j]
                    if not prev_text.strip():
                        blank_run += 1
                        if blank_run > 2 or (collected and len(" ".join(collected)) > 140):
                            break
                        j -= 1
                        continue
                    blank_run = 0
                    if _STANDALONE_EQ_NUM_RE.match(prev_text):
                        break
                    if _is_math_or_eq_line(prev_text):
                        collected.append(prev_text.strip())
                        first_char_pos = prev_start
                        j -= 1
                    else:
                        break

                if collected:
                    collected.reverse()
                    formula = _clean_formula(" ".join(collected))
                    has_rel = any(op in formula for op in ("=", ":=", "≜", "≡", "≤", "≥", "≈", "<", ">", "⇒"))
                    if has_rel and len(formula) <= 260:
                        # Use the end of the equation number line so the equation's own "(1.2)"
                        # does not self-trigger, while all later references to "(1.2)" do!
                        tok_idx, page = _lookup_token_at_char(_l_end, span_starts, char_spans)
                        equations[eq_num] = {
                            "number": eq_num,
                            "formula": formula,
                            "page": page,
                            "token_index": tok_idx,
                            "context": formula,
                        }
            i += 1
            continue

        i += 1

    return equations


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
        kind: str = "variable",
        signature: str | None = None,
        formula: str | None = None,
        equation_number: str | None = None,
    ) -> None:
        sym = symbol.strip().rstrip(".,;:")
        if kind == "function":
            if not is_valid_function_name(sym):
                return
        else:
            if not is_valid_variable(sym, allow_short_caps=allow_short_caps):
                return
        defn = _clean_definition(raw_def)
        if kind == "variable" and not _is_good_definition(defn, sym):
            return
        if kind == "function" and len(defn) < 2:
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
                kind=kind,
                signature=signature,
                formula=formula,
                equation_number=equation_number,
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

        # Pattern 3a-ii: "The <DEF>, <appositive>, is denoted by <SYM>"
        for m in _APPOS_DENOTED_RE.finditer(sent):
            record(m.group(2), m.group(1), sent, sent_start, sent_start + m.start(2), 0.93, allow_short_caps=True)

        # Pattern 3a-iii: Elided gapping after "denoted by": "..., and the <DEF> by <SYM>[, that is <EXTRA>]"
        if "denoted" in sent.lower():
            for m in _GAPPED_BY_RE.finditer(sent):
                base_def = m.group(1).strip()
                extra = (m.group(3) or "").strip()
                full_def = f"{base_def} ({extra})" if extra else base_def
                record(m.group(2), full_def, sent, sent_start, sent_start + m.start(2), 0.93, allow_short_caps=True)

        # Pattern 3a-iv: Inverted "Denote by <SYM>(·) <DEF>" / "We denote by fl: R → F <DEF>"
        for m in _DENOTE_BY_INV_RE.finditer(sent):
            sym = m.group(1).strip()
            fargs = m.group(2)
            fdom = m.group(3)
            defn = m.group(4).strip()
            if fargs is not None or fdom is not None:
                sig = f"{sym}({fargs.strip()})" if fargs is not None else f"{sym}: {fdom.strip()}"
                record(sym, defn, sent, sent_start, sent_start + m.start(1), 0.94, kind="function", signature=sig)
            else:
                record(sym, defn, sent, sent_start, sent_start + m.start(1), 0.92, allow_short_caps=True)

        # Pattern 3b: "We define X as ..."
        for m in _DEFINE_AS_RE.finditer(sent):
            record(m.group(1), m.group(2), sent, sent_start, sent_start + m.start(1), 0.92, allow_short_caps=True)

        # Pattern 3c: "X denotes/represents/is defined as ..."
        for m in _SYM_DENOTES_RE.finditer(sent):
            record(m.group(1), m.group(2), sent, sent_start, sent_start + m.start(1), 0.90, allow_short_caps=True)

        # Pattern 4a: Parenthetical "the learning rate (η)", "queries (Q)", "unit in the first place (ufp)"
        for m in _PAREN_DEF_SYM_RE.finditer(sent):
            np = re.sub(r"^(?:and|or)\s+", "", m.group(1).strip(), flags=re.IGNORECASE).strip()
            sym = m.group(2).strip()
            if not np:
                continue
            words_np = np.split()
            if words_np[0].lower() in {"section", "figure", "table", "equation", "appendix", "chapter", "algorithm", "step"}:
                continue
            paren_block = _APPOSITIVE_BLOCK_WORDS - {"in"}
            for idx_w in range(len(words_np) - 1, -1, -1):
                if words_np[idx_w].lower() in paren_block:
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

        # Pattern 6: Explicit equational definition "L(θ) := ..." or "Δ := ..." or "S := ∑_{i=1}^n |p_i|"
        for m in _EQ_DEF_RE.finditer(sent):
            rhs = m.group(2).strip()
            # Stop at inequality bound or trailing prose clause after ":="
            rhs = re.split(
                r"\s*(?:≤|≥|<|>|\bprovided\b|\band applying\b|\bas follows\b|\bof the true\b|\bis available\b|\bwhere\b|\bwith\b)",
                rhs,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip()
            rhs = _prettify_math_sum(rhs)
            if rhs:
                record(m.group(1), f"defined as {rhs}", sent, sent_start, sent_start + m.start(1), 0.86, allow_short_caps=True)

        # Pattern 6b: Vector/space dimension "for p ∈ F n" (from p ∈ F^n)
        for m in _SPACE_DIM_RE.finditer(sent):
            vec_sym, space_sym, dim_sym = m.group(1), m.group(2), m.group(3)
            record(vec_sym, f"vector in {space_sym}^{dim_sym}", sent, sent_start, sent_start + m.start(1), 0.80, allow_short_caps=False)
            record(dim_sym, f"dimension of {space_sym}^{dim_sym} (length of {vec_sym})", sent, sent_start, sent_start + m.start(3), 0.79, allow_short_caps=False)

        # Pattern 6c: Quantified "let n floating-point numbers p_i ∈ F be given"
        for m in _LET_COUNT_RE.finditer(sent):
            cnt_sym = m.group(1).strip()
            noun_phrase = m.group(2).strip()
            record(cnt_sym, f"number of {noun_phrase}", sent, sent_start, sent_start + m.start(1), 0.88, allow_short_caps=False)

        # Pattern 7: Notation table lines
        m_tab = _TABLE_DEF_RE.match(sent)
        if m_tab:
            record(m_tab.group(1), m_tab.group(2), sent, sent_start, sent_start + m_tab.start(1), 0.88, allow_short_caps=True)

        # Pattern 8a: Explicit function equation "J(θ) = L_ce(θ) + λ H(A) (3)" or "Score(Q, K) := ..."
        for m in _FUNC_EQ_RE.finditer(sent):
            fname = m.group(1).strip()
            fargs = re.sub(r"\s+", " ", m.group(2).strip())
            fop = m.group(3).strip()
            frhs_raw = m.group(4).strip()
            if not is_valid_function_name(fname) or not _looks_like_math_args(fargs):
                continue
            eq_num: str | None = None
            m_eq_tail = re.search(r"\(\s*(\d{1,3}(?:\.\d{1,2})?[a-z]?)\s*\)\s*$", frhs_raw)
            if m_eq_tail:
                eq_num = m_eq_tail.group(1)
                frhs_raw = frhs_raw[: m_eq_tail.start()].strip()
            frhs = _clean_formula(frhs_raw)
            if not frhs or len(frhs) < 2:
                continue
            sig = f"{fname}({fargs})"
            formula = f"{sig} {fop} {frhs}"
            record(
                fname,
                formula,
                sent,
                sent_start,
                sent_start + m.start(1),
                0.96,
                kind="function",
                signature=sig,
                formula=formula,
                equation_number=eq_num,
            )

        # Pattern 8b: Prose function definition "Score(Q, K) computes the scaled similarity"
        for m in _FUNC_PROSE_RE.finditer(sent):
            fname = m.group(1).strip()
            fargs = re.sub(r"\s+", " ", m.group(2).strip())
            fdesc = m.group(3).strip()
            if not is_valid_function_name(fname) or not _looks_like_math_args(fargs):
                continue
            if not _is_good_definition(fdesc, fname):
                continue
            sig = f"{fname}({fargs})"
            record(
                fname,
                fdesc,
                sent,
                sent_start,
                sent_start + m.start(1),
                0.91,
                kind="function",
                signature=sig,
            )

    # Group by symbol, sorted by token_index ascending
    grouped: dict[str, list[DefinitionEntry]] = {}
    for entry in best_per_sent.values():
        grouped.setdefault(entry.symbol, []).append(entry)

    result: dict[str, list[dict[str, Any]]] = {}
    for sym, entries in grouped.items():
        entries.sort(key=lambda e: e.token_index)
        result[sym] = [e.to_dict() for e in entries]

    return result


# Numbered or standard scientific section heading line
# e.g. "1. Introduction", "2.1 Scaled Dot-Product Attention", "1. Goal of the paper. Let F..."
_SECTION_HEADING_RE = re.compile(
    r"^\s*(?:(\d{1,2}(?:\.\d{1,2})?\.?)\s+([A-Z][A-Za-z0-9\-\s,:;/]{2,75}?)(?:\.\s+[A-Z]|\s*$)|(Abstract|Introduction|Background|Related Work|Methodology|Methods|Experiments|Results|Discussion|Conclusion|Conclusions|Acknowledgments|Acknowledgements|References|Appendix)(?:\.|\s*$))",
)


def index_sections(
    full_text: str,
    char_spans: list[tuple[int, int, int, int]],
) -> list[dict[str, Any]]:
    """Extract ordered section headings from the paper with page & token_index."""
    span_starts = [s[0] for s in char_spans]
    sections: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    pos = 0
    for raw_line in full_text.splitlines(keepends=True):
        stripped = raw_line.strip()
        if stripped and len(stripped) <= 180:
            m = _SECTION_HEADING_RE.match(stripped)
            if m:
                if m.group(1) and m.group(2):
                    num = m.group(1).rstrip(".")
                    heading = re.sub(r"\s*-\s*", "-", m.group(2).strip().rstrip(".:"))
                    # Reject figure/table captions or bibliography/date lines
                    if (
                        len(heading) >= 3
                        and not heading.lower().startswith(("fig", "table", "eq", "http", "doi"))
                        and not re.match(r"^\d+$", heading)
                    ):
                        label = f"{num}. {heading}"
                    else:
                        label = ""
                elif m.group(3):
                    label = m.group(3).strip()
                else:
                    label = ""

                if label:
                    key = label.lower()
                    if key not in seen_titles:
                        seen_titles.add(key)
                        tok_idx, page = _lookup_token_at_char(pos, span_starts, char_spans)
                        sections.append(
                            {
                                "id": f"sec-{len(sections) + 1}",
                                "title": label,
                                "page": page,
                                "token_index": tok_idx,
                            }
                        )
        pos += len(raw_line)

    return sections


_REFERENCES_HEADER_RE = re.compile(
    r"^\s*(?:\d{1,2}\.?\s+)?(?:REFERENCES|References|BIBLIOGRAPHY|Bibliography|Works Cited)\s*\.?\s*$",
)
_REF_BRACKET_START_RE = re.compile(r"^\s*\[\s*(\d{1,3})\s*\]\s*(.*)$")
_REF_NUM_START_RE = re.compile(r"^\s*(\d{1,3})\.\s+([A-Z].+)$")


def _clean_reference_text(raw: str) -> str:
    txt = re.sub(r"\s+", " ", raw).strip()
    # Re-join hyphenated line wraps ("floating - point" -> "floating-point")
    txt = re.sub(r"([A-Za-z])\s*-\s*([A-Za-z])", r"\1-\2", txt)
    txt = re.sub(r"\s+([,.;:)])", r"\1", txt)
    txt = re.sub(r"([(])\s+", r"\1", txt)
    return txt.strip()


def index_references(
    full_text: str,
    char_spans: list[tuple[int, int, int, int]],
) -> dict[str, dict[str, Any]]:
    """Extract numbered bibliographic references from the paper's References section.

    Returns a dict mapping reference number string (e.g. "1", "3") to:
      { number, text, page, token_index }
    """
    span_starts = [s[0] for s in char_spans]
    lines: list[tuple[str, int]] = []
    pos = 0
    for raw_line in full_text.splitlines(keepends=True):
        lines.append((raw_line.rstrip("\r\n"), pos))
        pos += len(raw_line)

    # Locate the last "References" / "Bibliography" heading line
    ref_header_idx: int | None = None
    for idx, (line_text, _l_pos) in enumerate(lines):
        if _REFERENCES_HEADER_RE.match(line_text):
            ref_header_idx = idx

    if ref_header_idx is None:
        return {}

    references: dict[str, dict[str, Any]] = {}
    cur_num: str | None = None
    cur_pos: int = 0
    cur_parts: list[str] = []

    def flush_ref() -> None:
        nonlocal cur_num, cur_pos, cur_parts
        if cur_num is None:
            return
        text = _clean_reference_text(" ".join(cur_parts))
        if len(text) >= 8 and cur_num not in references:
            tok_idx, page = _lookup_token_at_char(cur_pos, span_starts, char_spans)
            references[cur_num] = {
                "number": cur_num,
                "text": text,
                "page": page,
                "token_index": tok_idx,
            }
        cur_num = None
        cur_parts = []

    # Detect whether entries use "[1]" style or "1." style
    tail_lines = lines[ref_header_idx + 1 :]
    has_bracket_refs = any(_REF_BRACKET_START_RE.match(lt) for lt, _ in tail_lines)

    for line_text, l_pos in tail_lines:
        stripped = line_text.strip()
        if not stripped:
            continue
        # Stop if an Appendix section begins after References
        if re.match(r"^\s*(?:Appendix|APPENDIX)\b", stripped):
            flush_ref()
            break
        # Skip standalone page numbers / running headers inside bibliography
        if re.match(r"^\d{1,3}$", stripped):
            continue

        m_br = _REF_BRACKET_START_RE.match(stripped)
        if m_br:
            flush_ref()
            cur_num = m_br.group(1)
            cur_pos = l_pos
            rest = m_br.group(2).strip()
            cur_parts = [rest] if rest else []
            continue

        if not has_bracket_refs:
            m_num = _REF_NUM_START_RE.match(stripped)
            if m_num:
                flush_ref()
                cur_num = m_num.group(1)
                cur_pos = l_pos
                cur_parts = [m_num.group(2).strip()]
                continue

        if cur_num is not None:
            # Avoid absorbing unrelated trailing lines beyond a reasonable length
            if len(" ".join(cur_parts)) < 600:
                cur_parts.append(stripped)

    flush_ref()
    return references


_ALGO_HEADER_RE = re.compile(
    r"^\s*(Algorithm\s+\d+(?:\.\d+)?)\.?\s*(.*)$",
    re.IGNORECASE,
)
_ALGO_CONTROL_RE = re.compile(
    r"^\s*(?:for|while|if|else|elif|end|return|function|procedure|input|output|require|ensure)\b",
    re.IGNORECASE,
)
_ASSIGN_STMT_RE = re.compile(
    rf"^\s*({STRICT_SYM_PAT})\s*=\s*(.+?)\s*$",
)
_TRIVIAL_RHS_RE = re.compile(
    r"^(?:\d+(?:\.\d+)?(?:\s*:\s*[A-Za-z0-9]+)?|[a-z]\s*:\s*[a-z])$",
)


def _index_algorithm_and_equation_assignments(
    full_text: str,
    char_spans: list[tuple[int, int, int, int]],
    existing_definitions: dict[str, list[dict[str, Any]]],
) -> None:
    """Extract variable definitions from Algorithm blocks (e.g. '~S_k = fl(S_k)',
    '~s_1 = p_1', 'q = fl(φ p)') and display equation LHS assignments when a
    variable has no prior prose explainer."""
    span_starts = [s[0] for s in char_spans]
    lines: list[tuple[str, int]] = []
    pos = 0
    for raw_line in full_text.splitlines(keepends=True):
        lines.append((raw_line.rstrip("\r\n"), pos))
        pos += len(raw_line)

    in_algo_label: str | None = None
    blank_streak = 0

    for line_text, l_pos in lines:
        stripped = line_text.strip()
        if not stripped:
            blank_streak += 1
            if blank_streak >= 4:
                in_algo_label = None
            continue
        blank_streak = 0

        m_algo = _ALGO_HEADER_RE.match(stripped)
        if m_algo:
            in_algo_label = m_algo.group(1)
            continue

        # Exit algorithm block once normal prose resumes
        if in_algo_label is not None:
            words = re.findall(r"[A-Za-z]{3,}", stripped)
            has_eq = "=" in stripped or ":=" in stripped
            if len(words) >= 8 and not has_eq and not _ALGO_CONTROL_RE.match(stripped):
                in_algo_label = None

        # Only parse assignments inside Algorithm blocks OR short standalone math lines with '='
        if "=" not in stripped or ":=" in stripped:
            continue
        if in_algo_label is None:
            words = re.findall(r"[A-Za-z]{3,}", stripped)
            if len(words) >= 6 or len(stripped) > 120:
                continue

        # Remove trailing equation number "(1)" if present
        cleaned_line = re.sub(r"\s*\(\s*\d{1,3}(?:\.\d{1,2})?[a-z]?\s*\)\s*$", "", stripped)
        # Split semicolon-separated statements (and comma-separated parallel assignments like Q = X W_Q, K = X W_K)
        stmts = [s.strip() for s in cleaned_line.split(";") if s.strip()]
        expanded_stmts: list[str] = []
        for st in stmts:
            if "," in st and st.count("=") >= 2:
                parts = [p.strip() for p in st.split(",") if "=" in p]
                expanded_stmts.extend(parts)
            else:
                expanded_stmts.append(st)

        for st in expanded_stmts:
            if _ALGO_CONTROL_RE.match(st):
                continue
            # Skip inequalities / comparisons / function calls on LHS
            if any(op in st for op in ("≤", "≥", "≠", "==", "⇒")):
                continue
            m_asgn = _ASSIGN_STMT_RE.match(st)
            if not m_asgn:
                continue
            sym = m_asgn.group(1).strip()
            rhs = _clean_formula(m_asgn.group(2))
            if not is_valid_variable(sym, allow_short_caps=False):
                continue
            if not rhs or len(rhs) > 90 or _TRIVIAL_RHS_RE.match(rhs):
                continue
            # Avoid matching prose-like RHS or chained equalities like "fl(a+b) = a+b"
            if "=" in rhs:
                continue

            tok_idx, page = _lookup_token_at_char(l_pos, span_starts, char_spans)
            formula = f"{sym} = {rhs}"
            context = f"{in_algo_label}: {formula}" if in_algo_label else formula

            entries = existing_definitions.setdefault(sym, [])
            # Only add if this symbol doesn't already have an earlier definition
            # (or an identical formula already recorded nearby)
            if any(e["token_index"] <= tok_idx for e in entries):
                continue
            entries.append(
                {
                    "symbol": sym,
                    "definition": f"computed as {rhs}" if in_algo_label else f"defined as {rhs}",
                    "context": context,
                    "page": page,
                    "token_index": tok_idx,
                    "require_math_context": sym in MATH_CONTEXT_REQUIRED_SYMBOLS,
                    "kind": "variable",
                    "formula": formula,
                }
            )
            entries.sort(key=lambda e: e["token_index"])


def index_paper(
    full_text: str,
    char_spans: list[tuple[int, int, int, int]],
) -> dict[str, Any]:
    """Index variables, functions, numbered equations, sections, and references."""
    definitions = index_variables(full_text, char_spans)
    equations = index_equations(full_text, char_spans)
    sections = index_sections(full_text, char_spans)
    references = index_references(full_text, char_spans)

    # Extract algorithm & display-equation LHS assignments for variables without prior explainers
    _index_algorithm_and_equation_assignments(full_text, char_spans, definitions)

    # Also extract any ":=" variable/function definitions from assembled multi-line equations
    for eq_num, eq in equations.items():
        formula = eq["formula"]
        for m in _EQ_DEF_RE.finditer(formula):
            sym = m.group(1).strip()
            if not is_valid_variable(sym, allow_short_caps=True):
                continue
            rhs = re.split(r"\s*(?:≤|≥|<|>|provided\b)", m.group(2).strip(), maxsplit=1)[0].strip()
            if not rhs:
                continue
            entry = {
                "symbol": sym,
                "definition": f"defined as {rhs}",
                "context": formula,
                "page": eq["page"],
                "token_index": eq["token_index"],
                "require_math_context": sym in MATH_CONTEXT_REQUIRED_SYMBOLS,
                "kind": "variable",
                "formula": f"{sym} := {rhs}",
                "equation_number": eq_num,
            }
            existing = definitions.setdefault(sym, [])
            nearby_idx = next(
                (i for i, e in enumerate(existing) if abs(e["token_index"] - eq["token_index"]) <= 25),
                None,
            )
            if nearby_idx is None:
                existing.append(entry)
                existing.sort(key=lambda e: e["token_index"])
            elif len(entry["definition"]) > len(existing[nearby_idx]["definition"]):
                # Replace truncated sentence fragment with the full assembled equation definition
                entry["token_index"] = min(entry["token_index"], existing[nearby_idx]["token_index"])
                existing[nearby_idx] = entry

    function_syms = {
        sym
        for sym, entries in definitions.items()
        if any(e.get("kind") == "function" for e in entries)
    }
    variable_syms = set(definitions.keys()) - function_syms

    return {
        "definitions": definitions,
        "equations": equations,
        "sections": sections,
        "references": references,
        "variable_count": len(variable_syms),
        "function_count": len(function_syms),
        "equation_count": len(equations),
        "reference_count": len(references),
    }
