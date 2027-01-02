"""Page Watcher (`page-watcher.aext`): local monitor for product availability and web page changes.

Security invariants:
- Strictly public `https://` URLs only (for both watched pages and optional phone push webhooks).
- Full SSRF + DNS resolution validation via `aether.browser.ssrf` before every request and every redirect.
- Direct IP pinning with TLS SNI (`sni_hostname`) on real network connections to prevent DNS rebinding.
- Zero `localStorage` / `sessionStorage`: rules and statuses live in SQLite (`page_watcher_rules`),
  optional webhook URL lives in `SecretStore`.
- Global Kill-Switch (`Ctrl+Alt+F9`) immediately stops the background worker and closes active HTTP clients.
"""

from __future__ import annotations

import html as html_lib
import json
import logging
import random
import re
import threading
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aether.browser.ssrf import DNSResolver, SSRFBlockedError, assert_url_ssrf_safe
from aether.config.secrets import SecretStore
from aether.database.sqlite_store import SQLiteStore

EXTENSION_ID = "page-watcher"
SETTING_CONFIG = "extensions.page_watcher.config"
WEBHOOK_SECRET_KEY = "page_watcher_webhook_url"

DEFAULT_PHRASES = {
    "pl": "Obserwowany produkt jest już dostępny.",
    "en": "Your watched item is back in stock.",
}

HTTP_TIMEOUT_SECONDS = 8.0
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
MAX_RULES = 25
STARTUP_DELAY_SECONDS = 5.0
RESUME_GAP_SECONDS = 30.0
MAX_BACKOFF_SECONDS = 3600.0
MIN_BACKOFF_SECONDS = 300.0
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 AETHER-PageWatcher/1.0"
)

RuleMode = Literal["auto", "text_appeared", "text_disappeared", "price_below"]
RuleStatus = Literal["pending", "in_stock", "out_of_stock", "triggered", "paused", "blocked", "error"]
R2_PAGE_WATCHER_OPS = frozenset({"add", "start", "resume_rule", "probe"})

_SHOPIFY_PRODUCT_RE = re.compile(
    r"^(?P<prefix>(?:/[a-z]{2}(?:-[a-z]{2})?)?(?:/collections/[^/]+)?)/products/(?P<handle>[^/?#]+?)(?:\.(?:html|js|json))?/?$",
    re.IGNORECASE,
)
_JSONLD_RE = re.compile(
    r"<script\b[^>]*type\s*=\s*['\"]application/ld\+json['\"][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)
_TITLE_RE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_META_TAG_RE = re.compile(r"<meta\b[^>]+>", re.IGNORECASE)
_ATTR_RE = re.compile(r"([a-zA-Z0-9:_-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_STRIP_BLOCKS_RE = re.compile(r"<(?:script|style|noscript|svg)\b[^>]*>.*?</(?:script|style|noscript|svg)>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_PRICE_TEXT_RE = re.compile(r"(?:PLN|USD|EUR|GBP|zł|\$|€|£)\s*(\d[\d\s.,]{0,12})|(\d[\d\s.,]{0,12})\s*(?:PLN|USD|EUR|GBP|zł|\$|€|£)", re.IGNORECASE)
_ANTIBOT_MARKERS = (
    "just a moment...",
    "attention required! | cloudflare",
    "cf-browser-verification",
    "checking your browser before accessing",
    "verify you are human",
    "g-recaptcha",
    "hcaptcha",
    "turnstile",
)

_logger = logging.getLogger("aether.extensions.page_watcher")


class PageWatcherError(ValueError):
    """User-facing validation or runtime error for Page Watcher."""


# --- SSRF-safe public HTTPS validation -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PublicHttpsTarget:
    normalized_url: str
    host: str
    port: int
    path_and_query: str
    resolved_ips: tuple[str, ...]

    @property
    def host_header(self) -> str:
        return self.host if self.port == 443 else f"{self.host}:{self.port}"

    def pinned_url(self) -> str:
        ip = self.resolved_ips[0]
        formatted_ip = f"[{ip}]" if ":" in ip else ip
        return f"https://{formatted_ip}:{self.port}{self.path_and_query}"


def validate_public_https_url(
    url: str,
    *,
    dns_resolver: DNSResolver | None = None,
) -> PublicHttpsTarget:
    """Accept strictly public ``https://`` URLs; reject http://, local/private IPs, and internal DNS."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise PageWatcherError("Adres URL nie może być pusty.")
    if len(cleaned) > 500 or re.search(r"[\s\x00-\x1f\x7f]", cleaned):
        raise PageWatcherError("Nieprawidłowy adres URL.")
    try:
        parts = urlsplit(cleaned)
        port = parts.port or 443
    except ValueError as exc:
        raise PageWatcherError("Nieprawidłowy adres URL.") from exc
    if parts.scheme.lower() != "https":
        raise PageWatcherError("Dozwolone są wyłącznie publiczne adresy https:// (http:// i lokalne są zablokowane).")
    if parts.username is not None or parts.password is not None:
        raise PageWatcherError("Adres URL nie może zawierać wbudowanego loginu ani hasła.")
    if port <= 0 or port > 65535:
        raise PageWatcherError("Nieprawidłowy numer portu w adresie URL.")
    try:
        checked = assert_url_ssrf_safe(
            cleaned,
            dns_resolver=dns_resolver,
            require_dns_resolution=True,
        )
    except SSRFBlockedError as exc:
        raise PageWatcherError(str(exc)) from exc
    host = checked.host or (parts.hostname or "").lower()
    if not host or not checked.resolved_ips:
        raise PageWatcherError("Nie udało się zweryfikować publicznego adresu IP dla podanego hosta.")
    path_and_query = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return PublicHttpsTarget(
        normalized_url=cleaned,
        host=host,
        port=port,
        path_and_query=path_and_query,
        resolved_ips=tuple(checked.resolved_ips),
    )


def _ascii_header(text: str, fallback: str = "AETHER Page Watcher") -> str:
    """Encode an HTTP header value strictly as ASCII so httpx never raises UnicodeEncodeError."""
    normalized = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    cleaned = " ".join(normalized.split()).strip()
    return cleaned[:160] if cleaned else fallback


# --- Shopify + JSON-LD + HTML parsers ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShopifyTarget:
    js_url: str
    handle: str
    variant_id: str | None


@dataclass(frozen=True, slots=True)
class CheckOutcome:
    matched: bool
    status: Literal["in_stock", "out_of_stock", "blocked", "error"]
    title: str = ""
    variant: str = ""
    price: str = ""
    price_value: float | None = None
    blocked: bool = False
    error: str | None = None


def parse_shopify_target(url: str) -> ShopifyTarget | None:
    """If ``url`` looks like a Shopify product page, return its public ``/products/<handle>.js`` URL."""
    parts = urlsplit(url)
    match = _SHOPIFY_PRODUCT_RE.match(parts.path or "")
    if not match:
        return None
    handle = match.group("handle").strip()
    if not handle:
        return None
    prefix = match.group("prefix") or ""
    # Strip /collections/<slug> because Shopify serves product JSON at /products/<handle>.js (with optional locale).
    prefix = re.sub(r"/collections/[^/]+$", "", prefix, flags=re.IGNORECASE)
    netloc = parts.netloc
    js_url = f"https://{netloc}{prefix}/products/{handle}.js"
    query = parse_qs(parts.query)
    variant_vals = query.get("variant")
    variant_id = variant_vals[0].strip() if variant_vals and variant_vals[0].strip() else None
    return ShopifyTarget(js_url=js_url, handle=handle, variant_id=variant_id)


def _parse_numeric_price(raw: Any, *, shopify_cents: bool = False) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return round(raw / 100.0, 2) if shopify_cents else float(raw)
    if isinstance(raw, float):
        return round(raw / 100.0, 2) if shopify_cents and raw.is_integer() and raw >= 100 else round(raw, 2)
    text = str(raw).strip()
    if not text:
        return None
    if shopify_cents and text.isdigit():
        return round(int(text) / 100.0, 2)
    cleaned = re.sub(r"[^\d.,]", "", text)
    if not cleaned:
        return None
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        cleaned = ".".join(parts) if len(parts[-1]) in (1, 2) else "".join(parts)
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def _format_price(amount: float | None, currency: str = "") -> str:
    if amount is None:
        return ""
    cur = currency.strip().upper()
    return f"{amount:.2f} {cur}".strip()


def evaluate_shopify_json(
    data: Any,
    *,
    variant_id: str | None = None,
    mode: RuleMode = "auto",
    max_price: float | None = None,
) -> CheckOutcome | None:
    """Evaluate a Shopify ``/products/<handle>.js`` payload. Returns None if payload is not Shopify product JSON."""
    if not isinstance(data, dict):
        return None
    variants = data.get("variants")
    if not isinstance(variants, list) and "available" not in data:
        return None

    title = str(data.get("title") or "").strip()
    currency = str(data.get("currency") or "").strip()
    variant_title = ""
    available: bool
    raw_price: Any

    if variant_id is not None:
        matched_variant = next(
            (v for v in (variants or []) if isinstance(v, dict) and str(v.get("id")) == str(variant_id)),
            None,
        )
        if matched_variant is None:
            return CheckOutcome(
                matched=False,
                status="error",
                title=title,
                error=f"Nie znaleziono wariantu {variant_id} na stronie produktu.",
            )
        available = bool(matched_variant.get("available") is True)
        raw_vtitle = str(matched_variant.get("title") or "").strip()
        variant_title = "" if raw_vtitle.lower() == "default title" else raw_vtitle
        raw_price = matched_variant.get("price") if matched_variant.get("price") is not None else data.get("price")
    else:
        if "available" in data:
            available = bool(data.get("available") is True)
        else:
            available = any(isinstance(v, dict) and v.get("available") is True for v in (variants or []))
        raw_price = data.get("price")
        if raw_price is None and isinstance(variants, list) and variants:
            first = next((v for v in variants if isinstance(v, dict) and v.get("available")), variants[0])
            if isinstance(first, dict):
                raw_price = first.get("price")

    price_val = _parse_numeric_price(raw_price, shopify_cents=True)
    price_str = _format_price(price_val, currency)

    if mode == "price_below":
        if max_price is None:
            return CheckOutcome(
                matched=False, status="error", title=title, variant=variant_title, price=price_str,
                price_value=price_val, error="Podaj maksymalną cenę dla reguły cenowej.",
            )
        hit = available and price_val is not None and price_val <= max_price
        return CheckOutcome(
            matched=hit,
            status="in_stock" if hit else "out_of_stock",
            title=title,
            variant=variant_title,
            price=price_str,
            price_value=price_val,
        )

    if max_price is not None and available:
        hit = price_val is not None and price_val <= max_price
        return CheckOutcome(
            matched=hit,
            status="in_stock" if hit else "out_of_stock",
            title=title,
            variant=variant_title,
            price=price_str,
            price_value=price_val,
        )

    return CheckOutcome(
        matched=available,
        status="in_stock" if available else "out_of_stock",
        title=title,
        variant=variant_title,
        price=price_str,
        price_value=price_val,
    )


def _iter_jsonld_nodes(obj: Any) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    if isinstance(obj, dict):
        nodes.append(obj)
        if "@graph" in obj:
            nodes.extend(_iter_jsonld_nodes(obj["@graph"]))
    elif isinstance(obj, list):
        for item in obj:
            nodes.extend(_iter_jsonld_nodes(item))
    return nodes


def _is_product_type(raw_type: Any) -> bool:
    if isinstance(raw_type, str):
        return raw_type.rstrip("/").rsplit("/", 1)[-1].lower() == "product"
    if isinstance(raw_type, list):
        return any(_is_product_type(item) for item in raw_type)
    return False


def _availability_state(raw: Any) -> bool | None:
    if not isinstance(raw, str):
        return None
    token = raw.strip().rstrip("/").rsplit("/", 1)[-1].lower()
    if token in {"instock", "limitedavailability", "onlineonly", "instoreonly"}:
        return True
    if token in {"outofstock", "soldout", "discontinued", "preorder", "backorder"}:
        return False
    return None


def _extract_jsonld_product(html_text: str) -> tuple[bool | None, str, float | None, str]:
    """Return ``(in_stock_or_none, title, price_value, currency)`` from schema.org/Product JSON-LD."""
    best_title = ""
    best_price: float | None = None
    best_currency = ""
    saw_in_stock = False
    saw_out_of_stock = False

    for match in _JSONLD_RE.finditer(html_text):
        raw_json = html_lib.unescape(match.group(1)).strip()
        if not raw_json:
            continue
        try:
            parsed = json.loads(raw_json)
        except ValueError:
            continue
        for node in _iter_jsonld_nodes(parsed):
            if not _is_product_type(node.get("@type")):
                continue
            if not best_title and isinstance(node.get("name"), str):
                best_title = " ".join(node["name"].split()).strip()
            offers = node.get("offers")
            offer_list = offers if isinstance(offers, list) else ([offers] if isinstance(offers, dict) else [])
            for offer in offer_list:
                if not isinstance(offer, dict):
                    continue
                nested = offer.get("offers")
                candidates = nested if isinstance(nested, list) else [offer]
                for item in candidates:
                    if not isinstance(item, dict):
                        continue
                    avail = _availability_state(item.get("availability"))
                    if avail is True:
                        saw_in_stock = True
                    elif avail is False:
                        saw_out_of_stock = True
                    p = _parse_numeric_price(item.get("price") if item.get("price") is not None else item.get("lowPrice"))
                    if p is not None and (best_price is None or p < best_price):
                        best_price = p
                        best_currency = str(item.get("priceCurrency") or best_currency).strip()
    if saw_in_stock:
        return True, best_title, best_price, best_currency
    if saw_out_of_stock:
        return False, best_title, best_price, best_currency
    return None, best_title, best_price, best_currency


def _extract_meta_and_title(html_text: str) -> tuple[str, float | None, str]:
    title = ""
    price_val: float | None = None
    currency = ""
    for tag in _META_TAG_RE.findall(html_text):
        attrs = {k.lower(): (v1 or v2) for k, v1, v2 in _ATTR_RE.findall(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        content = html_lib.unescape(attrs.get("content") or "").strip()
        if not content:
            continue
        if key == "og:title" and not title:
            title = " ".join(content.split())
        elif key in {"product:price:amount", "og:price:amount"} and price_val is None:
            price_val = _parse_numeric_price(content)
        elif key in {"product:price:currency", "og:price:currency"} and not currency:
            currency = content
    if not title:
        m = _TITLE_RE.search(html_text)
        if m:
            title = " ".join(html_lib.unescape(m.group(1)).split()).strip()
    return title, price_val, currency


def _visible_text(html_text: str) -> str:
    cleaned = _STRIP_BLOCKS_RE.sub(" ", html_text)
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    return " ".join(html_lib.unescape(cleaned).split())


def is_antibot_response(status_code: int, headers: httpx.Headers | dict[str, str], body: str) -> bool:
    if status_code in {403, 429}:
        return True
    lower_headers = {k.lower(): v.lower() for k, v in headers.items()}
    if "cf-mitigated" in lower_headers:
        return True
    if status_code == 503:
        snippet = body[:8192].lower()
        return any(marker in snippet for marker in _ANTIBOT_MARKERS)
    return False


def evaluate_html_page(
    html_text: str,
    *,
    mode: RuleMode,
    match_text: str = "",
    max_price: float | None = None,
) -> CheckOutcome:
    """Evaluate a general HTML page using JSON-LD Product, text match, or price threshold."""
    jsonld_in_stock, ld_title, ld_price, ld_currency = _extract_jsonld_product(html_text)
    meta_title, meta_price, meta_currency = _extract_meta_and_title(html_text)
    title = ld_title or meta_title
    price_val = ld_price if ld_price is not None else meta_price
    currency = ld_currency or meta_currency
    visible = _visible_text(html_text)
    if price_val is None and mode == "price_below":
        m = _PRICE_TEXT_RE.search(visible)
        if m:
            price_val = _parse_numeric_price(m.group(1) or m.group(2))
    price_str = _format_price(price_val, currency)

    if mode == "text_appeared":
        needle = match_text.strip()
        if not needle:
            return CheckOutcome(matched=False, status="error", title=title, price=price_str, error="Podaj szukany tekst.")
        hit = needle.casefold() in visible.casefold()
        return CheckOutcome(
            matched=hit, status="in_stock" if hit else "out_of_stock",
            title=title, price=price_str, price_value=price_val,
        )

    if mode == "text_disappeared":
        needle = match_text.strip()
        if not needle:
            return CheckOutcome(matched=False, status="error", title=title, price=price_str, error="Podaj szukany tekst.")
        if len(visible) < 20:
            return CheckOutcome(
                matched=False, status="error", title=title, price=price_str,
                error="Strona zwróciła pustą treść — nie można potwierdzić zniknięcia tekstu.",
            )
        hit = needle.casefold() not in visible.casefold()
        return CheckOutcome(
            matched=hit, status="in_stock" if hit else "out_of_stock",
            title=title, price=price_str, price_value=price_val,
        )

    if mode == "price_below":
        if max_price is None:
            return CheckOutcome(matched=False, status="error", title=title, price=price_str, error="Podaj próg ceny.")
        if price_val is None:
            return CheckOutcome(
                matched=False, status="error", title=title,
                error="Nie znaleziono ceny na stronie — użyj reguły tekstowej.",
            )
        hit = price_val <= max_price and jsonld_in_stock is not False
        return CheckOutcome(
            matched=hit, status="in_stock" if hit else "out_of_stock",
            title=title, price=price_str, price_value=price_val,
        )

    # mode == "auto"
    if jsonld_in_stock is None:
        return CheckOutcome(
            matched=False,
            status="error",
            title=title,
            price=price_str,
            price_value=price_val,
            error="Nie wykryto danych Shopify ani JSON-LD Product — wybierz regułę tekstową.",
        )
    hit = jsonld_in_stock and (max_price is None or (price_val is not None and price_val <= max_price))
    return CheckOutcome(
        matched=hit,
        status="in_stock" if hit else "out_of_stock",
        title=title,
        price=price_str,
        price_value=price_val,
    )


# --- Pydantic models for HostBridge --------------------------------------------------------------


class PageWatcherConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    monitoring_enabled: bool = True
    speak_in_dnd: bool = False
    webhook_url: str = Field(default="", max_length=500)


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StatusOp(_Op):
    op: Literal["status"]


class ConfigOp(_Op):
    op: Literal["config"]
    speak_in_dnd: bool = False
    webhook_url: str = Field(default="", max_length=500)


class AddRuleOp(_Op):
    op: Literal["add"]
    url: str = Field(..., min_length=12, max_length=500)
    name: str = Field(default="", max_length=120)
    mode: RuleMode = "auto"
    match_text: str = Field(default="", max_length=160)
    max_price: float | None = Field(default=None, gt=0, le=1_000_000)
    interval_minutes: int = Field(default=5, ge=2, le=60)
    tts_phrase: str = Field(default="", max_length=160)


class ProbeOp(_Op):
    op: Literal["probe"]
    url: str = Field(..., min_length=12, max_length=500)
    mode: RuleMode = "auto"
    match_text: str = Field(default="", max_length=160)
    max_price: float | None = Field(default=None, gt=0, le=1_000_000)


class StartOp(_Op):
    op: Literal["start"]


class StopOp(_Op):
    op: Literal["stop"]


class ResumeRuleOp(_Op):
    op: Literal["resume_rule"]
    rule_id: int = Field(..., ge=1)


class PauseRuleOp(_Op):
    op: Literal["pause_rule"]
    rule_id: int = Field(..., ge=1)


class DeleteRuleOp(_Op):
    op: Literal["delete_rule"]
    rule_id: int = Field(..., ge=1)


class CheckNowOp(_Op):
    op: Literal["check_now"]
    rule_id: int | None = Field(default=None, ge=1)


class TestWebhookOp(_Op):
    op: Literal["test_webhook"]
    webhook_url: str | None = Field(default=None, max_length=500)


class PageWatcherArgs(BaseModel):
    """Arguments of the ``page_watcher`` host action."""

    model_config = ConfigDict(extra="forbid")

    request: (
        StatusOp
        | ConfigOp
        | AddRuleOp
        | ProbeOp
        | StartOp
        | StopOp
        | ResumeRuleOp
        | PauseRuleOp
        | DeleteRuleOp
        | CheckNowOp
        | TestWebhookOp
    ) = Field(..., discriminator="op")


# --- Alert record & PageWatcher service ----------------------------------------------------------


@dataclass(slots=True)
class _PageAlert:
    id: int
    rule_id: int
    title: str
    variant: str
    price: str
    url: str
    at: float

    def view(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule_id": self.rule_id,
            "title": self.title,
            "variant": self.variant,
            "price": self.price,
            "url": self.url,
            "at": self.at,
        }


class PageWatcher:
    """Background product & web-page monitor with SSRF protection, Shopify variants, TTS, and ntfy push."""

    def __init__(
        self,
        store: SQLiteStore,
        secrets: SecretStore,
        *,
        is_extension_enabled: Callable[[], bool] = lambda: True,
        speak: Callable[[str, str], None] = lambda _text, _lang: None,
        quiet: Callable[[], bool] = lambda: False,
        language: Callable[[], str] = lambda: "pl",
        voice_enabled: Callable[[], bool] = lambda: True,
        http_transport: httpx.BaseTransport | None = None,
        webhook_transport: httpx.BaseTransport | None = None,
        dns_resolver: DNSResolver | None = None,
        clock: Callable[[], float] = time.time,
        rng: random.Random | None = None,
        startup_delay_seconds: float = STARTUP_DELAY_SECONDS,
    ) -> None:
        self._store = store
        self._secrets = secrets
        self._is_extension_enabled = is_extension_enabled
        self._speak = speak
        self._quiet = quiet
        self._language = language
        self._voice_enabled = voice_enabled
        self._http_transport = http_transport
        self._webhook_transport = webhook_transport
        self._dns_resolver = dns_resolver
        self._clock = clock
        self._rng = rng or random.Random()
        self._startup_delay = startup_delay_seconds

        self._changed = threading.Condition()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._clients_lock = threading.Lock()
        self._active_clients: set[httpx.Client] = set()
        self._config: PageWatcherConfig | None = None
        self._alert: _PageAlert | None = None
        self._next_alert_id = 0
        self._webhook_error: str | None = None

    # -- settings ----------------------------------------------------------------------------

    def config(self) -> PageWatcherConfig:
        if self._config is None:
            try:
                saved = json.loads(self._store.get_setting(SETTING_CONFIG) or "{}")
                webhook_url = self._secrets.get_secret(WEBHOOK_SECRET_KEY) or ""
                self._config = PageWatcherConfig(**(saved | {"webhook_url": webhook_url}))
            except (ValueError, TypeError, ValidationError):
                self._config = PageWatcherConfig()
        return self._config

    def _save_config(self, cfg: PageWatcherConfig) -> None:
        old = self.config()
        if cfg.webhook_url and cfg.webhook_url != old.webhook_url:
            self._secrets.set_secret(WEBHOOK_SECRET_KEY, cfg.webhook_url)
        elif not cfg.webhook_url and old.webhook_url:
            self._secrets.delete_secret(WEBHOOK_SECRET_KEY)
        self._store.set_setting(SETTING_CONFIG, cfg.model_dump_json(exclude={"webhook_url"}))
        self._config = cfg

    def save_user_config(self, *, speak_in_dnd: bool, webhook_url: str) -> None:
        clean_webhook = webhook_url.strip()
        if clean_webhook:
            validate_public_https_url(clean_webhook, dns_resolver=self._dns_resolver)
        updated = self.config().model_copy(update={"speak_in_dnd": speak_in_dnd, "webhook_url": clean_webhook})
        self._save_config(updated)
        with self._changed:
            self._webhook_error = None

    def delete_data(self) -> None:
        """Called when the extension is uninstalled without keeping data."""
        self.stop(clear=True, wait=1.0)
        if self.config().webhook_url:
            self._secrets.delete_secret(WEBHOOK_SECRET_KEY)
        with self._store.transaction() as conn:
            conn.execute("DELETE FROM page_watcher_rules;")
        self._store.set_setting(SETTING_CONFIG, "{}")
        self._config = None

    # -- R2 descriptions (also validates SSRF during preview) --------------------------------

    def describe_r2_request(self, req: Any) -> str:
        match req:
            case AddRuleOp():
                target = validate_public_https_url(req.url, dns_resolver=self._dns_resolver)
                if req.mode in {"text_appeared", "text_disappeared"} and not req.match_text.strip():
                    raise PageWatcherError("Podaj szukany tekst dla wybranego trybu detekcji.")
                if req.mode == "price_below" and req.max_price is None:
                    raise PageWatcherError("Podaj maksymalną cenę dla reguły cenowej.")
                return f"Obserwuj stronę {target.host} (co {req.interval_minutes} min)"
            case ProbeOp():
                target = validate_public_https_url(req.url, dns_resolver=self._dns_resolver)
                return f"Sprawdź stronę {target.host}"
            case StartOp():
                return "Włącz cykliczne sprawdzanie obserwowanych stron w tle"
            case ResumeRuleOp():
                rule = self._get_rule(req.rule_id)
                if rule is None:
                    raise PageWatcherError("Nie znaleziono tej reguły.")
                target = validate_public_https_url(rule["url"], dns_resolver=self._dns_resolver)
                return f"Wznów obserwację strony {target.host}"
            case _:
                return "Akcja Strażnika Stron"

    # -- HostBridge entry point --------------------------------------------------------------

    def handle(self, args: PageWatcherArgs) -> dict[str, Any]:
        req = args.request
        match req:
            case StatusOp():
                return self.status()
            case ConfigOp():
                self.save_user_config(speak_in_dnd=req.speak_in_dnd, webhook_url=req.webhook_url)
                return self.status()
            case AddRuleOp():
                rule_id = self.add_rule(req)
                self.check_rule(rule_id)
                self.start_if_enabled(initial_delay=0.0)
                return self.status()
            case ProbeOp():
                outcome = self.probe_url(req.url, mode=req.mode, match_text=req.match_text, max_price=req.max_price)
                return self.status() | {
                    "probe": {
                        "matched": outcome.matched,
                        "status": outcome.status,
                        "title": outcome.title,
                        "variant": outcome.variant,
                        "price": outcome.price,
                        "error": outcome.error,
                    }
                }
            case StartOp():
                self._save_config(self.config().model_copy(update={"monitoring_enabled": True}))
                self.start_background(initial_delay=0.0)
                return self.status()
            case StopOp():
                self._save_config(self.config().model_copy(update={"monitoring_enabled": False}))
                self.stop(clear=False)
                return self.status()
            case ResumeRuleOp():
                self.resume_rule(req.rule_id)
                self._save_config(self.config().model_copy(update={"monitoring_enabled": True}))
                self.start_background(initial_delay=0.0)
                return self.status()
            case PauseRuleOp():
                self.pause_rule(req.rule_id)
                return self.status()
            case DeleteRuleOp():
                self.delete_rule(req.rule_id)
                return self.status()
            case CheckNowOp():
                if req.rule_id is not None:
                    self.check_rule(req.rule_id)
                else:
                    self.check_all_active()
                return self.status()
            case TestWebhookOp():
                target_url = (req.webhook_url if req.webhook_url is not None else self.config().webhook_url).strip()
                if not target_url:
                    raise PageWatcherError("Najpierw wpisz adres URL powiadomień (np. https://ntfy.sh/moj-kanal).")
                self.send_test_webhook(target_url)
                return self.status() | {"webhook_tested": True}

    # -- CRUD in SQLite ----------------------------------------------------------------------

    def list_rules(self) -> list[dict[str, Any]]:
        with self._store.transaction() as conn:
            rows = conn.execute("SELECT * FROM page_watcher_rules ORDER BY id DESC;").fetchall()
        return [dict(row) for row in rows]

    def _get_rule(self, rule_id: int) -> dict[str, Any] | None:
        with self._store.transaction() as conn:
            row = conn.execute("SELECT * FROM page_watcher_rules WHERE id = ?;", (rule_id,)).fetchone()
        return dict(row) if row is not None else None

    def add_rule(self, req: AddRuleOp) -> int:
        target = validate_public_https_url(req.url, dns_resolver=self._dns_resolver)
        if req.mode in {"text_appeared", "text_disappeared"} and not req.match_text.strip():
            raise PageWatcherError("Podaj szukany tekst dla wybranego trybu detekcji.")
        if req.mode == "price_below" and req.max_price is None:
            raise PageWatcherError("Podaj maksymalną cenę dla reguły cenowej.")
        with self._store.transaction() as conn:
            count = int(conn.execute("SELECT COUNT(*) FROM page_watcher_rules;").fetchone()[0])
            if count >= MAX_RULES:
                raise PageWatcherError(f"Możesz obserwować maksymalnie {MAX_RULES} stron jednocześnie.")
            now = self._clock()
            cursor = conn.execute(
                """
                INSERT INTO page_watcher_rules (
                    url, name, mode, match_text, max_price, interval_minutes, tts_phrase,
                    enabled, status, created_at, updated_at, next_due_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 'pending', ?, ?, ?);
                """,
                (
                    target.normalized_url,
                    " ".join(req.name.split()),
                    req.mode,
                    req.match_text.strip(),
                    req.max_price,
                    req.interval_minutes,
                    " ".join(req.tts_phrase.split()),
                    now,
                    now,
                    now,
                ),
            )
            rule_id = int(cursor.lastrowid)
        self._wake_event.set()
        return rule_id

    def pause_rule(self, rule_id: int) -> None:
        now = self._clock()
        with self._store.transaction() as conn:
            updated = conn.execute(
                "UPDATE page_watcher_rules SET enabled = 0, status = 'paused', updated_at = ? WHERE id = ?;",
                (now, rule_id),
            ).rowcount
        if not updated:
            raise PageWatcherError("Nie znaleziono tej reguły.")

    def resume_rule(self, rule_id: int) -> None:
        rule = self._get_rule(rule_id)
        if rule is None:
            raise PageWatcherError("Nie znaleziono tej reguły.")
        validate_public_https_url(rule["url"], dns_resolver=self._dns_resolver)
        now = self._clock()
        with self._store.transaction() as conn:
            conn.execute(
                """
                UPDATE page_watcher_rules
                SET enabled = 1, status = 'pending', consecutive_blocks = 0,
                    backoff_until = NULL, last_error = NULL, next_due_at = ?, updated_at = ?
                WHERE id = ?;
                """,
                (now, now, rule_id),
            )
        self._wake_event.set()

    def delete_rule(self, rule_id: int) -> None:
        with self._store.transaction() as conn:
            conn.execute("DELETE FROM page_watcher_rules WHERE id = ?;", (rule_id,))
        with self._changed:
            if self._alert is not None and self._alert.rule_id == rule_id:
                self._alert = None
                self._changed.notify_all()

    # -- status & Orb alerts -----------------------------------------------------------------

    def is_watching(self) -> bool:
        with self._changed:
            return self._worker is not None and self._worker.is_alive() and not self._stop_event.is_set()

    def status(self) -> dict[str, Any]:
        cfg = self.config()
        rules = self.list_rules()
        with self._changed:
            webhook_error = self._webhook_error
            alert = self._alert.view() if self._alert else None
        return {
            "watching": self.is_watching(),
            "monitoring_enabled": cfg.monitoring_enabled,
            "config": {
                "monitoring_enabled": cfg.monitoring_enabled,
                "speak_in_dnd": cfg.speak_in_dnd,
                "webhook_url": cfg.webhook_url,
            },
            "rules": rules,
            "alert": alert,
            "webhook_error": webhook_error,
            "voice_enabled": self._voice_enabled(),
        }

    def wait_for_alert(self, shown: int, *, timeout: float = 5.0) -> dict[str, Any]:
        """Long-poll for the Floating Orb alert card."""
        with self._changed:
            different = lambda: (self._alert.id if self._alert else 0) != shown  # noqa: E731
            watching = self._worker is not None and self._worker.is_alive() and not self._stop_event.is_set()
            if watching and not different():
                self._changed.wait_for(lambda: different() or self._stop_event.is_set(), timeout)
            watching = self._worker is not None and self._worker.is_alive() and not self._stop_event.is_set()
            return {"watching": watching, "alert": self._alert.view() if self._alert else None}

    def close_alert(self, alert_id: int) -> None:
        with self._changed:
            if self._alert is not None and self._alert.id == alert_id:
                self._alert = None
                self._changed.notify_all()

    def alert_url_for_open(self, alert_id: int) -> str:
        """Return the SSRF-validated product URL for an alert and close it."""
        with self._changed:
            if self._alert is None or self._alert.id != alert_id:
                raise PageWatcherError("Ten alert nie jest już aktywny.")
            url = self._alert.url
            self._alert = None
            self._changed.notify_all()
        target = validate_public_https_url(url, dns_resolver=self._dns_resolver)
        return target.normalized_url

    # -- lifecycle & worker thread -----------------------------------------------------------

    def start_if_enabled(self, *, initial_delay: float | None = None) -> bool:
        """Start background checking if the extension is enabled, monitoring is on, and rules exist."""
        if not self._is_extension_enabled() or not self.config().monitoring_enabled:
            return False
        active = [r for r in self.list_rules() if r["enabled"] and r["status"] != "triggered"]
        if not active:
            return False
        self.start_background(initial_delay=self._startup_delay if initial_delay is None else initial_delay)
        return True

    def start_background(self, *, initial_delay: float = 0.0) -> None:
        with self._changed:
            if self._worker is not None and self._worker.is_alive() and not self._stop_event.is_set():
                self._wake_event.set()
                return
            self._stop_event.clear()
            self._wake_event.clear()
            worker = threading.Thread(
                target=self._run_loop,
                args=(max(0.0, initial_delay),),
                name="aether-page-watcher",
                daemon=True,
            )
            self._worker = worker
            worker.start()
            self._changed.notify_all()

    def stop(self, *, clear: bool = False, wait: float = 0.0) -> None:
        """Immediately halt the worker and abort any in-flight HTTP requests (Kill-Switch safe)."""
        with self._changed:
            self._stop_event.set()
            self._wake_event.set()
            worker = self._worker
            self._worker = None
            if clear:
                self._alert = None
            self._changed.notify_all()
        with self._clients_lock:
            clients = list(self._active_clients)
            self._active_clients.clear()
        for client in clients:
            try:
                client.close()
            except Exception:
                pass
        if wait > 0 and worker is not None and worker is not threading.current_thread():
            worker.join(wait)

    def _run_loop(self, initial_delay: float) -> None:
        if initial_delay > 0 and self._stop_event.wait(initial_delay):
            return
        # On startup, check all active rules right away so overnight restocks trigger immediately.
        if not self._stop_event.is_set():
            self._mark_active_due()
        last_wall = self._clock()
        while not self._stop_event.is_set():
            if not self._is_extension_enabled() or not self.config().monitoring_enabled:
                break
            now = self._clock()
            # Detect PC wake from sleep/hibernate: wall-clock jumped far ahead of our wait.
            if now - last_wall > RESUME_GAP_SECONDS + 5.0:
                self._mark_active_due()
            last_wall = now

            rules = self.list_rules()
            active = [r for r in rules if r["enabled"] and r["status"] != "triggered"]
            if not active:
                if self._wake_event.wait(timeout=5.0):
                    self._wake_event.clear()
                continue

            earliest_next: float | None = None
            for rule in active:
                if self._stop_event.is_set():
                    return
                due = rule.get("next_due_at")
                backoff = rule.get("backoff_until")
                effective_due = max(due or 0.0, backoff or 0.0)
                if effective_due <= self._clock():
                    self.check_rule(int(rule["id"]))
                    refreshed = self._get_rule(int(rule["id"]))
                    if refreshed and refreshed["enabled"] and refreshed["status"] != "triggered":
                        nxt = refreshed.get("next_due_at")
                        if nxt is not None:
                            earliest_next = nxt if earliest_next is None else min(earliest_next, nxt)
                else:
                    earliest_next = effective_due if earliest_next is None else min(earliest_next, effective_due)

            if self._stop_event.is_set():
                return
            wait_s = 5.0
            if earliest_next is not None:
                wait_s = max(0.05, min(30.0, earliest_next - self._clock()))
            last_wall = self._clock()
            if self._wake_event.wait(timeout=wait_s):
                self._wake_event.clear()
        with self._changed:
            if self._worker is threading.current_thread():
                self._worker = None
            self._changed.notify_all()

    def _mark_active_due(self) -> None:
        now = self._clock()
        with self._store.transaction() as conn:
            conn.execute(
                """
                UPDATE page_watcher_rules
                SET next_due_at = ?
                WHERE enabled = 1 AND status != 'triggered' AND (backoff_until IS NULL OR backoff_until <= ?);
                """,
                (now, now),
            )

    # -- HTTP fetch with SSRF + manual redirects + client abort ------------------------------

    def _fetch_public_https(self, url: str, *, accept: str) -> httpx.Response:
        current_url = url
        for _ in range(MAX_REDIRECTS + 1):
            if self._stop_event.is_set():
                raise PageWatcherError("Sprawdzanie zostało przerwane.")
            target = validate_public_https_url(current_url, dns_resolver=self._dns_resolver)
            headers = {
                "User-Agent": _USER_AGENT,
                "Accept": accept,
                "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
            }
            if self._http_transport is None:
                req_url = target.pinned_url()
                headers["Host"] = target.host_header
                extensions: dict[str, Any] = {"sni_hostname": target.host}
            else:
                req_url = target.normalized_url
                extensions = {}

            client = httpx.Client(
                trust_env=False,
                follow_redirects=False,
                timeout=HTTP_TIMEOUT_SECONDS,
                transport=self._http_transport,
            )
            with self._clients_lock:
                if self._stop_event.is_set():
                    client.close()
                    raise PageWatcherError("Sprawdzanie zostało przerwane.")
                self._active_clients.add(client)
            try:
                with client.stream("GET", req_url, headers=headers, extensions=extensions) as resp:
                    if resp.status_code in {301, 302, 303, 307, 308}:
                        location = resp.headers.get("location", "").strip()
                        if not location:
                            raise PageWatcherError("Nieprawidłowe przekierowanie HTTP.")
                        current_url = urljoin(target.normalized_url, location)
                        continue
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        if self._stop_event.is_set():
                            raise PageWatcherError("Sprawdzanie zostało przerwane.")
                        total += len(chunk)
                        if total > MAX_RESPONSE_BYTES:
                            chunks.append(chunk[: max(0, MAX_RESPONSE_BYTES - (total - len(chunk)))])
                            break
                        chunks.append(chunk)
                    return httpx.Response(
                        status_code=resp.status_code,
                        headers=resp.headers,
                        content=b"".join(chunks),
                        request=resp.request,
                    )
            finally:
                with self._clients_lock:
                    self._active_clients.discard(client)
                try:
                    client.close()
                except Exception:
                    pass
        raise PageWatcherError("Zbyt wiele przekierowań HTTP.")

    # -- checking rules ----------------------------------------------------------------------

    def probe_url(
        self,
        url: str,
        *,
        mode: RuleMode = "auto",
        match_text: str = "",
        max_price: float | None = None,
    ) -> CheckOutcome:
        """One-shot SSRF-safe check of ``url`` (Shopify priority in auto/price_below, HTML fallback)."""
        target = validate_public_https_url(url, dns_resolver=self._dns_resolver)
        shopify = parse_shopify_target(target.normalized_url) if mode in {"auto", "price_below"} else None

        if shopify is not None:
            try:
                js_resp = self._fetch_public_https(
                    shopify.js_url,
                    accept="application/json, text/javascript, */*;q=0.8",
                )
                if is_antibot_response(js_resp.status_code, js_resp.headers, js_resp.text):
                    return CheckOutcome(
                        matched=False,
                        status="blocked",
                        blocked=True,
                        error=f"Strona ograniczyła dostęp (HTTP {js_resp.status_code} / anty-bot) — włączono backoff.",
                    )
                if js_resp.status_code == 200:
                    try:
                        payload = js_resp.json()
                    except ValueError:
                        payload = None
                    outcome = evaluate_shopify_json(
                        payload,
                        variant_id=shopify.variant_id,
                        mode=mode,
                        max_price=max_price,
                    )
                    if outcome is not None:
                        return outcome
            except PageWatcherError:
                raise
            except (httpx.HTTPError, OSError):
                # Fall through to HTML check on transport hiccup unless stopped.
                if self._stop_event.is_set():
                    raise PageWatcherError("Sprawdzanie zostało przerwane.")

        try:
            resp = self._fetch_public_https(
                target.normalized_url,
                accept="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            )
        except PageWatcherError:
            raise
        except httpx.TimeoutException:
            return CheckOutcome(matched=False, status="error", error="Przekroczono czas odpowiedzi strony (8 s).")
        except (httpx.HTTPError, OSError):
            return CheckOutcome(matched=False, status="error", error="Nie udało się połączyć ze stroną.")

        body = resp.text
        if is_antibot_response(resp.status_code, resp.headers, body):
            return CheckOutcome(
                matched=False,
                status="blocked",
                blocked=True,
                error=f"Strona zablokowała zapytanie (HTTP {resp.status_code} / ochrona anty-bot) — włączono backoff.",
            )
        if resp.status_code >= 400:
            return CheckOutcome(matched=False, status="error", error=f"Strona zwróciła błąd HTTP {resp.status_code}.")
        return evaluate_html_page(body, mode=mode, match_text=match_text, max_price=max_price)

    def check_all_active(self) -> list[dict[str, Any]]:
        results = []
        for rule in self.list_rules():
            if self._stop_event.is_set():
                break
            if rule["enabled"] and rule["status"] != "triggered":
                res = self.check_rule(int(rule["id"]))
                if res is not None:
                    results.append(res)
        return results

    def check_rule(self, rule_id: int) -> dict[str, Any] | None:
        rule = self._get_rule(rule_id)
        if rule is None:
            return None
        was_triggered = rule["status"] == "triggered"
        now = self._clock()
        try:
            outcome = self.probe_url(
                rule["url"],
                mode=rule["mode"],
                match_text=rule["match_text"],
                max_price=rule["max_price"],
            )
        except PageWatcherError as exc:
            outcome = CheckOutcome(matched=False, status="error", error=str(exc))

        if self._stop_event.is_set():
            return None

        interval_s = max(2, min(60, int(rule["interval_minutes"]))) * 60.0
        jittered_next = now + interval_s * self._rng.uniform(0.8, 1.2)
        title = outcome.title or rule["detected_title"]
        variant = outcome.variant or rule["detected_variant"]
        price = outcome.price or rule["detected_price"]

        if outcome.matched and not was_triggered:
            with self._store.transaction() as conn:
                conn.execute(
                    """
                    UPDATE page_watcher_rules
                    SET status = 'triggered', detected_title = ?, detected_variant = ?, detected_price = ?,
                        consecutive_blocks = 0, last_checked_at = ?, last_triggered_at = ?,
                        last_error = NULL, backoff_until = NULL, next_due_at = NULL, updated_at = ?
                    WHERE id = ?;
                    """,
                    (title, variant, price, now, now, now, rule_id),
                )
            display_name = rule["name"] or title or urlsplit(rule["url"]).hostname or rule["url"]
            self._emit_alert(rule=rule, title=display_name, variant=variant, price=price, at=now)
        elif outcome.blocked:
            blocks = int(rule.get("consecutive_blocks") or 0) + 1
            backoff_s = min(MAX_BACKOFF_SECONDS, max(interval_s, MIN_BACKOFF_SECONDS) * (2 ** (blocks - 1)))
            backoff_until = now + backoff_s
            with self._store.transaction() as conn:
                conn.execute(
                    """
                    UPDATE page_watcher_rules
                    SET status = 'blocked', consecutive_blocks = ?, last_checked_at = ?,
                        last_error = ?, backoff_until = ?, next_due_at = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    (blocks, now, outcome.error, backoff_until, backoff_until, now, rule_id),
                )
        else:
            new_status: RuleStatus = "triggered" if was_triggered else outcome.status
            with self._store.transaction() as conn:
                conn.execute(
                    """
                    UPDATE page_watcher_rules
                    SET status = ?, detected_title = ?, detected_variant = ?, detected_price = ?,
                        consecutive_blocks = 0, last_checked_at = ?, last_error = ?,
                        backoff_until = NULL, next_due_at = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    (
                        new_status, title, variant, price, now, outcome.error,
                        None if new_status == "triggered" else jittered_next, now, rule_id,
                    ),
                )
        return self._get_rule(rule_id)

    # -- alerts: Orb card + local TTS + ntfy.sh / HTTPS webhook ------------------------------

    def _emit_alert(self, *, rule: dict[str, Any], title: str, variant: str, price: str, at: float) -> None:
        with self._changed:
            self._next_alert_id += 1
            self._alert = _PageAlert(
                id=self._next_alert_id,
                rule_id=int(rule["id"]),
                title=title,
                variant=variant,
                price=price,
                url=str(rule["url"]),
                at=at,
            )
            self._changed.notify_all()

        cfg = self.config()
        lang = "en" if self._language() == "en" else "pl"
        phrase = (rule.get("tts_phrase") or "").strip() or DEFAULT_PHRASES[lang]
        if cfg.webhook_url:
            threading.Thread(
                target=self._send_webhook,
                kwargs={
                    "webhook_url": cfg.webhook_url,
                    "title": title,
                    "variant": variant,
                    "price": price,
                    "product_url": str(rule["url"]),
                    "is_test": False,
                },
                name="aether-page-watcher-webhook",
                daemon=True,
            ).start()

        if self._stop_event.is_set():
            return
        if not self._voice_enabled() or (self._quiet() and not cfg.speak_in_dnd):
            return
        try:
            self._speak(phrase, lang)
        except Exception as exc:
            _logger.warning("Page Watcher could not speak: %s", type(exc).__name__)

    def send_test_webhook(self, webhook_url: str) -> None:
        """Synchronously validate and send a test push notification to the user's phone."""
        lang = "en" if self._language() == "en" else "pl"
        title = "AETHER Page Watcher — test" if lang == "en" else "AETHER Strażnik Stron — test"
        error = self._send_webhook(
            webhook_url=webhook_url,
            title=title,
            variant="",
            price="",
            product_url=webhook_url,
            is_test=True,
        )
        if error:
            raise PageWatcherError(error)

    def _send_webhook(
        self,
        *,
        webhook_url: str,
        title: str,
        variant: str,
        price: str,
        product_url: str,
        is_test: bool,
    ) -> str | None:
        error: str | None = None
        try:
            target = validate_public_https_url(webhook_url, dns_resolver=self._dns_resolver)
            lines = [title]
            if variant:
                lines.append(f"Wariant: {variant}" if self._language() != "en" else f"Variant: {variant}")
            if price:
                lines.append(f"Cena: {price}" if self._language() != "en" else f"Price: {price}")
            lines.append(
                "Test powiadomień AETHER na telefon." if is_test and self._language() != "en"
                else ("AETHER phone notification test." if is_test else (
                    "Status: Dostępny!" if self._language() != "en" else "Status: Back in stock!"
                ))
            )
            if not is_test:
                lines.append(product_url)
            body = "\n".join(lines).encode("utf-8")

            headers = {
                "User-Agent": _USER_AGENT,
                "Title": _ascii_header(f"AETHER: {title}"),
                "Priority": "default" if is_test else "high",
                "Tags": "bell" if is_test else "shopping,white_check_mark",
                "Content-Type": "text/plain; charset=utf-8",
            }
            if not is_test:
                headers["Click"] = _ascii_header(product_url, fallback=product_url)

            transport = self._webhook_transport if self._webhook_transport is not None else self._http_transport
            if transport is None:
                req_url = target.pinned_url()
                headers["Host"] = target.host_header
                extensions: dict[str, Any] = {"sni_hostname": target.host}
            else:
                req_url = target.normalized_url
                extensions = {}

            client = httpx.Client(
                trust_env=False,
                follow_redirects=False,
                timeout=HTTP_TIMEOUT_SECONDS,
                transport=transport,
            )
            with self._clients_lock:
                self._active_clients.add(client)
            try:
                answer = client.post(req_url, content=body, headers=headers, extensions=extensions)
            finally:
                with self._clients_lock:
                    self._active_clients.discard(client)
                try:
                    client.close()
                except Exception:
                    pass
            if not answer.is_success:
                error = f"Webhook powiadomień odpowiedział błędem HTTP {answer.status_code}."
        except PageWatcherError as exc:
            error = str(exc)
        except (httpx.HTTPError, OSError):
            error = "Nie udało się wysłać powiadomienia na telefon (brak połączenia z webhookiem)."
        with self._changed:
            self._webhook_error = error
        return error
