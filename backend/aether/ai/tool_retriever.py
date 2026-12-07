"""Lightweight, deterministic, zero-VRAM BM25-lite tool retriever for scalable LLM-first routing.

Dynamically indexes metadata (name, title, short_description, description, examples, tags,
and Pydantic argument names/enum values) from all currently eligible tools in ``ToolRegistry``
(including active plugins) with ZERO hardcoded tool names.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any, Sequence

from aether.tools.models import ToolExecutionContext, ToolSpec
from aether.tools.registry import ToolRegistry

DEFAULT_ROUTER_TOP_K = 6
MAX_ROUTER_TOP_K = 8

_POLISH_FOLD_TABLE = str.maketrans(
    {
        "ą": "a",
        "ć": "c",
        "ę": "e",
        "ł": "l",
        "ń": "n",
        "ó": "o",
        "ś": "s",
        "ź": "z",
        "ż": "z",
    }
)

# Split camelCase boundaries before tokenizing so identifiers like "readText" -> "read text".
_CAMEL_BOUNDARY_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Generic Polish/English function words that carry no tool-selection signal.
_STOP_WORDS = frozenset(
    {
        "a",
        "aby",
        "albo",
        "ale",
        "and",
        "are",
        "bo",
        "by",
        "co",
        "czy",
        "dla",
        "do",
        "for",
        "from",
        "i",
        "ile",
        "in",
        "is",
        "jak",
        "jaka",
        "jaki",
        "jakie",
        "jest",
        "juz",
        "lub",
        "ma",
        "mam",
        "mi",
        "mnie",
        "moj",
        "moja",
        "moje",
        "na",
        "nie",
        "no",
        "o",
        "od",
        "of",
        "on",
        "or",
        "po",
        "pod",
        "przed",
        "przez",
        "przy",
        "sie",
        "sobie",
        "ta",
        "tak",
        "te",
        "ten",
        "that",
        "the",
        "this",
        "to",
        "tu",
        "w",
        "we",
        "with",
        "z",
        "za",
        "ze",
    }
)

# Common Polish/English inflectional suffixes ordered longest-first.
# Applied only when the resulting stem retains at least 3 characters.
_LONG_SUFFIXES: tuple[str, ...] = (
    "ujacych",
    "ajacych",
    "jacych",
    "ywania",
    "ywanie",
    "owanie",
    "owania",
    "owaniu",
    "owego",
    "owemu",
    "owych",
    "owego",
    "iego",
    "iemu",
    "iami",
    "iach",
    "enie",
    "enia",
    "eniu",
    "anie",
    "ania",
    "aniu",
    "acji",
    "acja",
    "acje",
    "nych",
    "nego",
    "nemu",
    "nymi",
    "kami",
    "kach",
    "ami",
    "ach",
    "ego",
    "emu",
    "ych",
    "ich",
    "imi",
    "ymi",
    "cie",
    "nia",
    "nie",
    "niu",
    "owy",
    "owa",
    "owe",
    "iac",
    "ing",
    "ion",
    "ow",
    "em",
    "om",
    "am",
    "ej",
    "ie",
    "iu",
    "ia",
    "io",
    "ii",
    "ac",
    "ic",
    "yc",
    "ec",
    "aj",
    "uj",
    "ed",
    "es",
)

# Single-character inflectional endings stripped only from tokens of length >= 4.
_SHORT_ENDINGS = ("a", "e", "i", "o", "u", "y", "s")


def normalize_polish_text(text: str) -> str:
    """Fold Polish diacritics and Unicode accents into lowercase ASCII-friendly text."""
    spaced = _CAMEL_BOUNDARY_RE.sub(" ", text)
    lowered = spaced.lower().translate(_POLISH_FOLD_TABLE)
    decomposed = unicodedata.normalize("NFKD", lowered)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def stem_token(token: str) -> str:
    """Apply lightweight, deterministic Polish/English suffix trimming."""
    if len(token) <= 3 or token.isdigit():
        return token

    for suffix in _LONG_SUFFIXES:
        if token.endswith(suffix) and (len(token) - len(suffix)) >= 3:
            stemmed = token[: -len(suffix)]
            # Avoid collapsing distinct short words; run at most one light cleanup pass.
            if len(stemmed) >= 4 and stemmed.endswith(("a", "e", "i", "o", "u", "y")):
                if len(stemmed) - 1 >= 3:
                    return stemmed[:-1]
            return stemmed

    if len(token) >= 4 and token[-1] in _SHORT_ENDINGS:
        return token[:-1]
    return token


def tokenize_and_stem(text: str, *, drop_stopwords: bool = True) -> list[str]:
    """Normalize, tokenize, filter stopwords, and stem a Polish/English text snippet."""
    normalized = normalize_polish_text(text)
    raw_tokens = _TOKEN_RE.findall(normalized)
    stems: list[str] = []
    for tok in raw_tokens:
        if len(tok) < 2:
            continue
        if drop_stopwords and tok in _STOP_WORDS:
            continue
        stems.append(stem_token(tok))
    return stems


def _extract_bigrams(tokens: Sequence[str]) -> set[tuple[str, str]]:
    if len(tokens) < 2:
        return set()
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


def _extract_args_metadata_text(spec: ToolSpec) -> str:
    """Extract argument field names and literal/enum values from a ToolSpec's Pydantic model."""
    try:
        raw = spec.args_model.model_json_schema()
    except Exception:
        return ""
    props = raw.get("properties")
    if not isinstance(props, dict):
        return ""
    fragments: list[str] = []
    for field_name, prop in props.items():
        fragments.append(str(field_name))
        if not isinstance(prop, dict):
            continue
        enum_vals = prop.get("enum")
        if isinstance(enum_vals, list):
            fragments.extend(str(v) for v in enum_vals if v is not None)
        hint = prop.get("router_hint")
        if isinstance(hint, str) and hint.strip():
            fragments.append(hint.strip())
    return " ".join(fragments)


def _common_prefix_len(a: str, b: str) -> int:
    limit = min(len(a), len(b))
    idx = 0
    while idx < limit and a[idx] == b[idx]:
        idx += 1
    return idx


@dataclass(frozen=True, slots=True)
class ScoredTool:
    """A candidate tool scored against a user command by the dynamic retriever."""

    name: str
    score: float
    matched_terms: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ToolRetrievalResult:
    """Top-K retrieval result produced from the live ToolRegistry."""

    selected_names: tuple[str, ...]
    scored_tools: tuple[ScoredTool, ...]
    total_eligible: int


@dataclass(frozen=True, slots=True)
class _IndexedToolDoc:
    name: str
    order_index: int
    weighted_tf: dict[str, float]
    doc_length: float
    bigrams: frozenset[tuple[str, str]]
    raw_terms: frozenset[str]


def _index_tool_spec(spec: ToolSpec, order_index: int) -> _IndexedToolDoc:
    """Build a weighted bag-of-stems representation from a ToolSpec's live metadata."""
    weighted_tf: dict[str, float] = {}
    bigrams: set[tuple[str, str]] = set()
    raw_terms: set[str] = set()

    def _add_field(text: str, weight: float, *, collect_bigrams: bool = False) -> None:
        if not text:
            return
        normalized = normalize_polish_text(text)
        for tok in _TOKEN_RE.findall(normalized):
            if len(tok) >= 2 and tok not in _STOP_WORDS:
                raw_terms.add(tok)
        stems = tokenize_and_stem(text, drop_stopwords=True)
        if collect_bigrams:
            bigrams.update(_extract_bigrams(stems))
        for stem, count in Counter(stems).items():
            # Cap single-field repetition to prevent verbose descriptions from skewing TF.
            capped = min(count, 3)
            weighted_tf[stem] = weighted_tf.get(stem, 0.0) + (capped * weight)

    _add_field(spec.name, 2.2)
    if spec.tags:
        for tag in spec.tags:
            _add_field(tag, 2.4, collect_bigrams=True)
    for example in spec.examples:
        _add_field(example, 2.0, collect_bigrams=True)
    _add_field(spec.short_description, 1.9, collect_bigrams=True)
    _add_field(spec.title, 1.7, collect_bigrams=True)
    _add_field(spec.description, 1.1)
    _add_field(_extract_args_metadata_text(spec), 0.7)

    doc_length = sum(weighted_tf.values()) or 1.0
    return _IndexedToolDoc(
        name=spec.name,
        order_index=order_index,
        weighted_tf=weighted_tf,
        doc_length=doc_length,
        bigrams=frozenset(bigrams),
        raw_terms=frozenset(raw_terms),
    )


def retrieve_top_k_tools(
    user_command: str,
    registry: ToolRegistry,
    ctx: ToolExecutionContext | None = None,
    *,
    top_k: int = DEFAULT_ROUTER_TOP_K,
    include_r4: bool = False,
    include_unavailable: bool = False,
) -> ToolRetrievalResult:
    """Dynamically rank all eligible tools in ``registry`` for ``user_command`` and return Top-K.

    Pure Python, 0 MB VRAM, 0 external libraries, and 0 hardcoded tool names.
    """
    specs = registry.get_eligible_specs(
        ctx,
        include_r4=include_r4,
        include_unavailable=include_unavailable,
    )
    total_eligible = len(specs)
    if total_eligible == 0:
        return ToolRetrievalResult(selected_names=(), scored_tools=(), total_eligible=0)

    clamped_k = max(1, min(top_k, total_eligible))
    docs = [_index_tool_spec(spec, idx) for idx, spec in enumerate(specs)]

    query_stems = tokenize_and_stem(user_command, drop_stopwords=True)
    if not query_stems:
        # Fallback if the entire input consisted of stopwords: keep non-stopword raw tokens.
        query_stems = tokenize_and_stem(user_command, drop_stopwords=False)

    query_raw_terms = {
        tok
        for tok in _TOKEN_RE.findall(normalize_polish_text(user_command))
        if len(tok) >= 2 and tok not in _STOP_WORDS
    }
    query_bigrams = _extract_bigrams(query_stems)

    if not query_stems:
        selected = tuple(doc.name for doc in docs[:clamped_k])
        scored = tuple(ScoredTool(name=doc.name, score=0.0, matched_terms=()) for doc in docs[:clamped_k])
        return ToolRetrievalResult(
            selected_names=selected,
            scored_tools=scored,
            total_eligible=total_eligible,
        )

    # Document frequency across all currently eligible tools in the registry.
    df: Counter[str] = Counter()
    for doc in docs:
        for term in doc.weighted_tf:
            df[term] += 1

    avgdl = sum(doc.doc_length for doc in docs) / total_eligible
    k1 = 1.2
    b = 0.5
    unique_query_stems = list(dict.fromkeys(query_stems))

    def _idf(term: str) -> float:
        doc_freq = df.get(term, 0)
        return math.log(1.0 + (total_eligible - doc_freq + 0.5) / (doc_freq + 0.5))

    scored_list: list[tuple[float, int, ScoredTool]] = []
    for doc in docs:
        score = 0.0
        matched: list[str] = []
        dl_norm = 1.0 - b + b * (doc.doc_length / avgdl)

        for q_stem in unique_query_stems:
            tf = doc.weighted_tf.get(q_stem, 0.0)
            if tf > 0.0:
                score += _idf(q_stem) * ((tf * (k1 + 1.0)) / (tf + k1 * dl_norm))
                matched.append(q_stem)
                continue

            # Prefix fallback for Polish morphological variants (e.g. "procek" / "procesor").
            # Weighted noticeably lower than exact stem matches to prevent false collisions.
            if len(q_stem) >= 4:
                best_prefix_score = 0.0
                best_doc_term: str | None = None
                for d_term, d_tf in doc.weighted_tf.items():
                    if len(d_term) < 4:
                        continue
                    prefix_len = _common_prefix_len(q_stem, d_term)
                    min_len = min(len(q_stem), len(d_term))
                    if prefix_len >= 4 and (prefix_len / min_len) >= 0.72:
                        ratio = prefix_len / max(len(q_stem), len(d_term))
                        cand_score = (
                            0.35
                            * ratio
                            * _idf(d_term)
                            * ((d_tf * (k1 + 1.0)) / (d_tf + k1 * dl_norm))
                        )
                        if cand_score > best_prefix_score:
                            best_prefix_score = cand_score
                            best_doc_term = d_term
                if best_prefix_score > 0.0 and best_doc_term is not None:
                    score += best_prefix_score
                    matched.append(f"{q_stem}~{best_doc_term}")

        # Exact unstemmed token match bonus (distinguishes e.g. "procesor" vs "procesy").
        exact_raw_overlap = query_raw_terms & doc.raw_terms
        if exact_raw_overlap:
            score += 0.55 * len(exact_raw_overlap)

        # Phrase / bigram bonus for multi-word matches in examples/tags/titles.
        if query_bigrams:
            bigram_overlap = query_bigrams & doc.bigrams
            if bigram_overlap:
                score += 0.85 * len(bigram_overlap)

        scored_list.append(
            (
                score,
                doc.order_index,
                ScoredTool(
                    name=doc.name,
                    score=round(score, 4),
                    matched_terms=tuple(matched),
                ),
            )
        )

    # Sort descending by score, deterministic tie-breaker by registration order.
    scored_list.sort(key=lambda item: (-item[0], item[1]))
    top_items = scored_list[:clamped_k]
    return ToolRetrievalResult(
        selected_names=tuple(item[2].name for item in top_items),
        scored_tools=tuple(item[2] for item in top_items),
        total_eligible=total_eligible,
    )
