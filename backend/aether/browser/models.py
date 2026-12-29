"""Strict Pydantic models for the AETHER 1.2 Local Browser Agent (`browser.agent`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

BrowserAction = Literal[
    "open_read",
    "read_page",
    "search_docs",
    "extract_links",
    "click",
    "fill_form",
    "submit_form",
]

READ_ONLY_BROWSER_ACTIONS: frozenset[str] = frozenset(
    {"open_read", "read_page", "search_docs", "extract_links"}
)
MUTATING_BROWSER_ACTIONS: frozenset[str] = frozenset(
    {"click", "fill_form", "submit_form"}
)


class BrowserLink(BaseModel):
    """Sanitized link extracted from a web page."""

    model_config = ConfigDict(extra="forbid")

    text: str = ""
    href: str


class BrowserActionPreview(BaseModel):
    """Structured pre-execution preview shown before R2/R3 confirmation."""

    model_config = ConfigDict(extra="forbid")

    action: BrowserAction
    target_url: str
    host: str
    selector: str | None = None
    masked_fields_preview: dict[str, str] | None = None
    field_count: int = 0
    headless: bool = True
    isolated_profile: bool = True
    sends_data_externally: bool = True
    risk_level: Literal["R2", "R3", "R4"]
    reversible: bool
    effect_summary: str


class BrowserAgentArgs(BaseModel):
    """Strict typed input contract for ``browser.agent`` (extra fields forbidden)."""

    model_config = ConfigDict(extra="forbid")

    action: BrowserAction = Field(
        default="read_page",
        description="Akcja przeglądarki: read_page/open_read (domyślna), search_docs, extract_links, click, fill_form lub submit_form.",
        json_schema_extra={"router_hint": "read_page|search_docs|extract_links|click|fill_form|submit_form"},
    )
    url: str = Field(
        ...,
        min_length=4,
        max_length=2048,
        description="Docelowy adres URL (wyłącznie http:// lub https://; cele lokalne/prywatne blokowane przez SSRF R4).",
    )
    query: str | None = Field(
        default=None,
        min_length=1,
        max_length=300,
        description="Fraza wyszukiwania w treści strony dokumentacji (dla search_docs).",
    )
    selector: str | None = Field(
        default=None,
        min_length=1,
        max_length=300,
        description="Selektor CSS/tekstowy elementu (dla click, fill_form, submit_form).",
    )
    form_fields: dict[str, str] | None = Field(
        default=None,
        description="Mapa pól formularza {selektor: wartość} (dla fill_form / submit_form, maks. 20 pól).",
        json_schema_extra={"router_hint": "obj"},
    )
    value: str | None = Field(
        default=None,
        max_length=4000,
        description="Pojedyncza wartość pola tekstowego używana razem z 'selector' (dla fill_form).",
    )
    headless: bool = Field(
        default=True,
        description="Domyślnie True (tryb bezokienkowy); False uruchamia widoczne, izolowane okno.",
    )
    timeout_seconds: float = Field(
        default=15.0,
        ge=2.0,
        le=30.0,
        description="Twardy limit czasu operacji przeglądarki w sekundach (2–30 s).",
    )
    max_chars: int = Field(
        default=8000,
        ge=200,
        le=20000,
        description="Maksymalna liczba znaków wyodrębnionego tekstu strony (200–20000).",
    )
    max_links: int = Field(
        default=30,
        ge=1,
        le=100,
        description="Maksymalna liczba wyodrębnionych linków ze strony (1–100).",
    )

    @field_validator("action", mode="before")
    @classmethod
    def _normalize_read_action_aliases(cls, value: object) -> object:
        if value is None:
            return "read_page"
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"", "read", "extract_text", "get_text", "open", "visit", "summarize"}:
                return "read_page"
        return value

    @field_validator("form_fields")
    @classmethod
    def _validate_form_fields(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        if len(value) > 20:
            raise ValueError("Parametr 'form_fields' może zawierać maksymalnie 20 pól.")
        cleaned: dict[str, str] = {}
        for k, v in value.items():
            key = str(k).strip()
            if not key or len(key) > 200:
                raise ValueError("Klucz pola w 'form_fields' musi mieć długość 1–200 znaków.")
            val = str(v)
            if len(val) > 4000:
                raise ValueError("Wartość pola w 'form_fields' nie może przekraczać 4000 znaków.")
            cleaned[key] = val
        return cleaned


class BrowserAgentResult(BaseModel):
    """Structured output returned by ``browser.agent``."""

    model_config = ConfigDict(extra="forbid")

    action: BrowserAction
    supported: bool
    isolated_profile: bool = True
    headless: bool = True
    requested_url: str
    final_url: str | None = None
    title: str | None = None
    text: str | None = None
    truncated: bool = False
    links: list[BrowserLink] = Field(default_factory=list)
    matches: list[str] = Field(default_factory=list)
    clicked: bool = False
    filled_fields: list[str] = Field(default_factory=list)
    submitted: bool = False
    redacted: bool = False
    preview: BrowserActionPreview | None = None
    install_hint: str | None = None
    message: str | None = None
    summary: str
