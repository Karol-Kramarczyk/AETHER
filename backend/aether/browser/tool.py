"""ToolSpec registration for ``browser.agent`` with R2/R3/R4 policy, SSRF guard, and secret masking."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel

from aether.browser.adapter import BrowserAdapter, PlaywrightBrowserAdapter
from aether.browser.models import (
    MUTATING_BROWSER_ACTIONS,
    BrowserActionPreview,
    BrowserAgentArgs,
    BrowserAgentResult,
    BrowserLink,
)
from aether.browser.ssrf import SSRFBlockedError, validate_url_ssrf
from aether.config.logging_setup import REDACTED, redact_text
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)

_EXTRA_BROWSER_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), REDACTED),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), REDACTED),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), REDACTED),
    (re.compile(r"(?i)([?&](?:api_?key|token|access_token|secret|password|passwd)=)[^\s&#'\"]+"), rf"\1{REDACTED}"),
    (
        re.compile(r"(?i)(has[łl]o|pin|cvv)(\s*[:=]\s*)['\"]?[^\s,'\";]+['\"]?"),
        rf"\1\2{REDACTED}",
    ),
)


def redact_browser_text(text: str) -> tuple[str, bool]:
    """Redact secrets from browser text, URLs, form values, and errors (idempotent)."""
    masked = redact_text(text)
    for pattern, replacement in _EXTRA_BROWSER_SECRET_PATTERNS:
        masked = pattern.sub(replacement, masked)
    masked = redact_text(masked)
    return masked, (masked != text)


def redact_and_truncate(text: str, max_chars: int) -> tuple[str, bool, bool]:
    """Always redact FULL text BEFORE truncating so secrets straddling the boundary never leak.

    Returns ``(masked_text, redacted, truncated)``.
    """
    full_masked, redacted = redact_browser_text(text)
    if len(full_masked) > max_chars:
        clipped = f"{full_masked[:max_chars].rstrip()} ..."
        clipped, _ = redact_browser_text(clipped)
        return clipped, redacted, True
    return full_masked, redacted, False


def redact_browser_args_for_storage(stored_args: dict[str, Any]) -> dict[str, Any]:
    """Redact sensitive values in ``browser.agent`` arguments before storing in SQLite approval_requests."""
    out = dict(stored_args)
    if isinstance(out.get("url"), str):
        out["url"], _ = redact_browser_text(out["url"])
    if isinstance(out.get("value"), str):
        out["value"], _ = redact_browser_text(out["value"])
    if isinstance(out.get("form_fields"), dict):
        redacted_fields: dict[str, str] = {}
        for k, v in out["form_fields"].items():
            mk, _ = redact_browser_text(str(k))
            mv, _ = redact_browser_text(str(v))
            redacted_fields[mk] = mv
        out["form_fields"] = redacted_fields
    return out


def resolve_browser_adapter(ctx: ToolExecutionContext) -> BrowserAdapter:
    """Return injected BrowserAdapter from ``ctx`` or default ``PlaywrightBrowserAdapter``."""
    if ctx.browser_adapter is not None:
        return ctx.browser_adapter
    return PlaywrightBrowserAdapter()


def _always_available(_ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    return True, None


def _build_browser_preview(
    args: BrowserAgentArgs,
    *,
    host: str,
    risk_level: Literal["R2", "R3", "R4"],
) -> BrowserActionPreview:
    masked_url, _, _ = redact_and_truncate(args.url, 180)
    masked_selector: str | None = None
    if args.selector:
        masked_selector, _, _ = redact_and_truncate(args.selector, 120)

    masked_fields: dict[str, str] | None = None
    field_count = 0
    if args.action in ("fill_form", "submit_form"):
        raw_fields: dict[str, str] = {}
        if args.form_fields:
            raw_fields.update(args.form_fields)
        elif args.selector and args.value is not None:
            raw_fields[args.selector] = args.value
        if raw_fields:
            masked_fields = {}
            for k, v in raw_fields.items():
                mk, _, _ = redact_and_truncate(k, 80)
                mv, _, _ = redact_and_truncate(v, 80)
                masked_fields[mk] = mv
            field_count = len(masked_fields)

    mode_label = "headless" if args.headless else "widoczne okno"
    is_mutating = args.action in MUTATING_BROWSER_ACTIONS

    if args.action in ("open_read", "read_page"):
        effect = (
            f"Odczyt strony '{host}' w izolowanej przeglądarce ({mode_label}, czysty profil bez cookies; "
            f"wysyła żądanie HTTP poza komputer) | URL: {masked_url}"
        )
    elif args.action == "search_docs":
        masked_q, _, _ = redact_and_truncate(args.query or "", 80)
        effect = (
            f"Wyszukanie frazy '{masked_q}' na stronie '{host}' w izolowanej przeglądarce ({mode_label}, "
            f"czysty profil; wysyła żądanie HTTP poza komputer) | URL: {masked_url}"
        )
    elif args.action == "extract_links":
        effect = (
            f"Wyodrębnienie linków ze strony '{host}' w izolowanej przeglądarce ({mode_label}, "
            f"czysty profil; wysyła żądanie HTTP poza komputer) | URL: {masked_url}"
        )
    elif args.action == "click":
        effect = (
            f"Kliknięcie elementu '{masked_selector}' na stronie '{host}' w izolowanej przeglądarce "
            f"(akcja mutująca R3 — nieodwracalna, wysyła dane poza komputer, wymaga wyraźnej zgody) "
            f"| URL: {masked_url}"
        )
    elif args.action == "fill_form":
        effect = (
            f"Wypełnienie formularza ({field_count} pól) na stronie '{host}' w izolowanej przeglądarce "
            f"(akcja mutująca R3 — nieodwracalna, wysyła dane poza komputer, wymaga wyraźnej zgody) "
            f"| URL: {masked_url}"
        )
    else:  # submit_form
        effect = (
            f"Wysłanie formularza ({field_count} pól) na stronie '{host}' w izolowanej przeglądarce "
            f"(akcja mutująca R3 — nieodwracalna, wysyła dane poza komputer, wymaga wyraźnej zgody) "
            f"| URL: {masked_url}"
        )

    effect, _ = redact_browser_text(effect)
    return BrowserActionPreview(
        action=args.action,
        target_url=masked_url,
        host=host,
        selector=masked_selector,
        masked_fields_preview=masked_fields,
        field_count=field_count,
        headless=args.headless,
        isolated_profile=True,
        sends_data_externally=True,
        risk_level=risk_level,
        reversible=(not is_mutating),
        effect_summary=effect,
    )


def _browser_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, BrowserAgentArgs)

    if args.action == "search_docs" and (not args.query or not args.query.strip()):
        return ScopeAssessment(
            allowed=False,
            scope_path="browser:agent:read",
            target_resources=("browser",),
            expected_effect="Brak frazy wyszukiwania dla akcji search_docs.",
            denial_reason="Akcja 'search_docs' wymaga niepustego parametru 'query'.",
        )

    if args.action == "click" and (not args.selector or not args.selector.strip()):
        return ScopeAssessment(
            allowed=False,
            scope_path="browser:agent:interact",
            target_resources=("browser",),
            expected_effect="Brak selektora elementu dla akcji click.",
            denial_reason="Akcja 'click' wymaga podania parametru 'selector'.",
        )

    if args.action == "fill_form":
        has_map = bool(args.form_fields)
        has_single = bool(args.selector and args.selector.strip() and args.value is not None)
        if not has_map and not has_single:
            return ScopeAssessment(
                allowed=False,
                scope_path="browser:agent:interact",
                target_resources=("browser",),
                expected_effect="Brak pól formularza dla akcji fill_form.",
                denial_reason=(
                    "Akcja 'fill_form' wymaga niepustej mapy 'form_fields' "
                    "albo pary parametrów 'selector' oraz 'value'."
                ),
            )

    if args.action == "submit_form":
        has_target = bool(args.selector and args.selector.strip()) or bool(args.form_fields)
        if not has_target:
            return ScopeAssessment(
                allowed=False,
                scope_path="browser:agent:interact",
                target_resources=("browser",),
                expected_effect="Brak selektora przycisku/formularza dla akcji submit_form.",
                denial_reason=(
                    "Akcja 'submit_form' wymaga podania 'selector' lub 'form_fields'."
                ),
            )

    # Strict SSRF check: private/local/metadata/blocked-scheme URLs -> unconditional R4 block!
    ssrf = validate_url_ssrf(
        args.url,
        allowed_private_hosts=ctx.browser_allowed_private_hosts,
        dns_resolver=ctx.browser_dns_resolver,
        require_dns_resolution=False,
    )
    if not ssrf.allowed:
        safe_url_label, _ = redact_browser_text(args.url[:160])
        # allowed=True + effective_risk_level=R4 ensures PermissionManager unconditionally
        # blocks at R4, records `blocked_r4` in security_events, and creates zero approvals.
        return ScopeAssessment(
            allowed=True,
            scope_path="browser:agent:ssrf_blocked",
            target_resources=(ssrf.host or safe_url_label,),
            expected_effect=f"ZABLOKOWANA (R4 — SSRF): {ssrf.blocked_reason}",
            effective_risk_level=RiskLevel.R4,
            reversible_override=False,
            sends_data_externally_override=False,
            require_explicit_approval=True,
        )

    host = ssrf.host or "unknown"
    is_mutating = args.action in MUTATING_BROWSER_ACTIONS
    effective_risk: RiskLevel = RiskLevel.R3 if is_mutating else RiskLevel.R2
    preview = _build_browser_preview(
        args,
        host=host,
        risk_level="R3" if is_mutating else "R2",
    )

    resources = [f"url:{preview.target_url}", f"host:{host}"]
    if preview.selector:
        resources.append(f"selector:{preview.selector}")

    return ScopeAssessment(
        allowed=True,
        scope_path="browser:agent:interact" if is_mutating else "browser:agent:read",
        target_resources=tuple(resources),
        expected_effect=preview.effect_summary,
        effective_risk_level=effective_risk,
        reversible_override=(not is_mutating),
        sends_data_externally_override=True,
        require_explicit_approval=is_mutating,
        action_preview=preview.model_dump(),
    )


def _browser_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, BrowserAgentArgs)

    # Defense-in-depth Layer 2: validate requested URL immediately before calling adapter.
    pre_ssrf = validate_url_ssrf(
        args.url,
        allowed_private_hosts=ctx.browser_allowed_private_hosts,
        dns_resolver=ctx.browser_dns_resolver,
        require_dns_resolution=False,
    )
    if not pre_ssrf.allowed:
        raise ToolExecutionError(f"Zablokowano (R4 — SSRF): {pre_ssrf.blocked_reason}")

    adapter = resolve_browser_adapter(ctx)
    try:
        raw = adapter.execute(
            args,
            allowed_private_hosts=ctx.browser_allowed_private_hosts,
            dns_resolver=ctx.browser_dns_resolver,
        )
    except SSRFBlockedError as exc:
        raise ToolExecutionError(f"Zablokowano (R4 — SSRF): {exc}") from exc
    except ToolExecutionError as exc:
        masked_err, _ = redact_browser_text(str(exc))
        raise ToolExecutionError(masked_err) from exc
    except Exception as exc:
        masked_err, _ = redact_browser_text(str(exc))
        raise ToolExecutionError(f"Błąd wykonania agenta przeglądarki: {masked_err}") from exc

    # Defense-in-depth Layer 3: verify isolated_profile flag and final_url SSRF safety BEFORE returning data!
    if raw.get("isolated_profile") is not True:
        raise ToolExecutionError(
            "Zablokowano: agent przeglądarki wymaga ściśle izolowanego profilu (isolated_profile=True)."
        )

    raw_final_url = raw.get("final_url")
    if isinstance(raw_final_url, str) and raw_final_url.strip():
        final_ssrf = validate_url_ssrf(
            raw_final_url,
            allowed_private_hosts=ctx.browser_allowed_private_hosts,
            dns_resolver=ctx.browser_dns_resolver,
            require_dns_resolution=False,
        )
        if not final_ssrf.allowed:
            raise ToolExecutionError(
                f"Zablokowano przekierowanie do niedozwolonego celu (R4 — SSRF): {final_ssrf.blocked_reason}"
            )

    redacted = False
    masked_req_url, r_req = redact_browser_text(str(raw.get("requested_url") or args.url))
    redacted = redacted or r_req

    masked_final_url: str | None = None
    if isinstance(raw_final_url, str) and raw_final_url.strip():
        masked_final_url, r_fin = redact_browser_text(raw_final_url)
        redacted = redacted or r_fin

    masked_title: str | None = None
    if raw.get("title") is not None:
        masked_title, r_title, _ = redact_and_truncate(str(raw.get("title") or ""), 300)
        redacted = redacted or r_title

    masked_text: str | None = None
    truncated = bool(raw.get("truncated", False))
    if raw.get("text") is not None:
        masked_text, r_text, text_trunc = redact_and_truncate(str(raw.get("text") or ""), args.max_chars)
        redacted = redacted or r_text
        truncated = truncated or text_trunc

    sanitized_links: list[BrowserLink] = []
    for item in (raw.get("links") or [])[: args.max_links]:
        if isinstance(item, BrowserLink):
            lt, r_lt, _ = redact_and_truncate(item.text, 200)
            lh, r_lh = redact_browser_text(item.href)
            redacted = redacted or r_lt or r_lh
            sanitized_links.append(BrowserLink(text=lt, href=lh))
        elif isinstance(item, dict) and item.get("href"):
            lt, r_lt, _ = redact_and_truncate(str(item.get("text") or ""), 200)
            lh, r_lh = redact_browser_text(str(item.get("href") or ""))
            redacted = redacted or r_lt or r_lh
            sanitized_links.append(BrowserLink(text=lt, href=lh))

    sanitized_matches: list[str] = []
    for m in (raw.get("matches") or [])[:30]:
        mm, r_m, _ = redact_and_truncate(str(m), 300)
        redacted = redacted or r_m
        sanitized_matches.append(mm)

    sanitized_filled: list[str] = []
    for f in raw.get("filled_fields") or []:
        mf, r_f, _ = redact_and_truncate(str(f), 160)
        redacted = redacted or r_f
        sanitized_filled.append(mf)

    masked_message: str | None = None
    if raw.get("message"):
        masked_message, r_msg = redact_browser_text(str(raw["message"]))
        redacted = redacted or r_msg

    supported = bool(raw.get("supported"))
    is_mutating = args.action in MUTATING_BROWSER_ACTIONS
    host = pre_ssrf.host or "unknown"
    preview = _build_browser_preview(
        args,
        host=host,
        risk_level="R3" if is_mutating else "R2",
    )

    if not supported:
        summary = masked_message or "Przeglądarka Playwright nie jest dostępna w tym środowisku."
    elif args.action in ("open_read", "read_page"):
        red_note = " (sekrety zamaskowane)" if redacted else ""
        summary = (
            f"Odczytano stronę '{masked_title or host}' ({len(masked_text or '')} znaków, "
            f"profil izolowany){red_note}."
        )
    elif args.action == "search_docs":
        summary = (
            f"Przeszukano dokumentację '{host}': znaleziono {len(sanitized_matches)} dopasowań."
        )
    elif args.action == "extract_links":
        summary = f"Wyodrębniono {len(sanitized_links)} linków ze strony '{host}'."
    elif args.action == "click":
        summary = f"Kliknięto element '{preview.selector}' na stronie '{host}' (profil izolowany)."
    elif args.action == "fill_form":
        summary = (
            f"Wypełniono formularz ({len(sanitized_filled)} pól) na stronie '{host}' (profil izolowany)."
        )
    else:
        summary = (
            f"Wysłano formularz ({len(sanitized_filled)} pól) na stronie '{host}' (profil izolowany)."
        )
    summary, _ = redact_browser_text(summary)

    result = BrowserAgentResult(
        action=args.action,
        supported=supported,
        isolated_profile=True,
        headless=bool(raw.get("headless", args.headless)),
        requested_url=masked_req_url,
        final_url=masked_final_url,
        title=masked_title,
        text=masked_text,
        truncated=truncated,
        links=sanitized_links,
        matches=sanitized_matches,
        clicked=bool(raw.get("clicked", False)) if supported else False,
        filled_fields=sanitized_filled if supported else [],
        submitted=bool(raw.get("submitted", False)) if supported else False,
        redacted=redacted,
        preview=preview,
        install_hint=str(raw["install_hint"]) if raw.get("install_hint") else None,
        message=masked_message,
        summary=summary,
    )
    return result.model_dump()


def _browser_verifier(
    args: BaseModel, output: dict[str, Any], ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, BrowserAgentArgs)
    if "supported" not in output or output.get("isolated_profile") is not True:
        return VerificationOutcome(
            False, "Brak potwierdzenia ściśle izolowanego profilu przeglądarki (isolated_profile=True)."
        )

    final_url = output.get("final_url")
    if isinstance(final_url, str) and final_url.strip():
        check = validate_url_ssrf(
            final_url,
            allowed_private_hosts=ctx.browser_allowed_private_hosts,
            dns_resolver=ctx.browser_dns_resolver,
            require_dns_resolution=False,
        )
        if not check.allowed:
            return VerificationOutcome(
                False, f"Wykryto niedozwolony docelowy URL (SSRF R4): {check.blocked_reason}"
            )

    # Verify zero unredacted secrets in every string field of output.
    for field_name in ("requested_url", "final_url", "title", "text", "message", "summary"):
        val = output.get(field_name)
        if isinstance(val, str) and redact_browser_text(val)[0] != val:
            return VerificationOutcome(
                False, f"Wykryto niezamaskowany sekret w polu wyniku '{field_name}'."
            )

    for link in output.get("links") or []:
        if isinstance(link, dict):
            for lk in ("text", "href"):
                lv = link.get(lk)
                if isinstance(lv, str) and redact_browser_text(lv)[0] != lv:
                    return VerificationOutcome(False, "Wykryto niezamaskowany sekret w liście linków.")

    for match_str in output.get("matches") or []:
        if isinstance(match_str, str) and redact_browser_text(match_str)[0] != match_str:
            return VerificationOutcome(False, "Wykryto niezamaskowany sekret w wynikach search_docs.")

    for fld in output.get("filled_fields") or []:
        if isinstance(fld, str) and redact_browser_text(fld)[0] != fld:
            return VerificationOutcome(False, "Wykryto niezamaskowany sekret w liście pól formularza.")

    preview_val = output.get("preview")
    if isinstance(preview_val, dict):
        for pk in ("target_url", "selector", "effect_summary"):
            pv = preview_val.get(pk)
            if isinstance(pv, str) and redact_browser_text(pv)[0] != pv:
                return VerificationOutcome(False, f"Wykryto niezamaskowany sekret w podglądzie '{pk}'.")
        pf = preview_val.get("masked_fields_preview")
        if isinstance(pf, dict):
            for fk, fv in pf.items():
                if (isinstance(fk, str) and redact_browser_text(fk)[0] != fk) or (
                    isinstance(fv, str) and redact_browser_text(fv)[0] != fv
                ):
                    return VerificationOutcome(False, "Wykryto niezamaskowany sekret w podglądzie pól formularza.")

    if not output["supported"]:
        if output.get("clicked") is True or output.get("submitted") is True or output.get("filled_fields"):
            return VerificationOutcome(
                False, "Nieprawidłowy stan fallbacku: oznaczono interakcję przeglądarki jako wykonaną."
            )
        if not isinstance(output.get("message"), str) or not output["message"].strip():
            return VerificationOutcome(False, "Brak jasnego komunikatu błędu dla niedostępnego Playwrighta.")
        return VerificationOutcome(True, "Zweryfikowano uczciwy komunikat o braku Playwrighta/binariów Chromium.")

    is_fallback_read = (
        args.action in ("fill_form", "submit_form")
        and isinstance(output.get("text"), str)
        and isinstance(output.get("message"), str)
        and "pola wyszukiwania" in output["message"].lower()
    )
    if args.action == "click" and output.get("clicked") is not True:
        return VerificationOutcome(False, "Nie potwierdzono kliknięcia elementu na stronie.")
    if args.action == "fill_form" and not output.get("filled_fields") and not is_fallback_read:
        return VerificationOutcome(False, "Nie potwierdzono wypełnienia żadnego pola formularza.")
    if args.action == "submit_form" and output.get("submitted") is not True and not is_fallback_read:
        return VerificationOutcome(False, "Nie potwierdzono wysłania formularza.")
    if args.action in ("open_read", "read_page") and not isinstance(output.get("text"), str):
        return VerificationOutcome(False, "Nie zwrócono treści tekstowej strony.")

    return VerificationOutcome(True, "Izolowana operacja przeglądarki i maskowanie sekretów zweryfikowane.")


def build_browser_tools() -> tuple[ToolSpec, ...]:
    """Return Phase 2 Local Browser Agent ToolSpec for registration in ToolRegistry."""
    return (
        ToolSpec(
            name="browser.agent",
            title="Lokalny Agent Przeglądarki (izolowany profil, ochrona SSRF)",
            description=(
                "Odczytuje treść, dokumentację i linki stron WWW (R2) oraz klika lub wypełnia/wysyła "
                "formularze po jawnej zgodzie R3 z podglądem w świeżym, izolowanym profilu bez cookies; "
                "twardo blokuje cele SSRF (localhost, sieci prywatne, metadane, schematy nie-HTTP) na poziomie R4."
            ),
            short_description="Przeglądarka WWW",
            examples=(
                "otwórz w przeglądarce https://example.com",
                "wejdź na stronę i streść",
                "sprawdź URL",
                "wyszukaj w docs",
                "wyciągnij linki ze strony WWW",
                "wypełnij formularz na stronie",
            ),
            tags=(
                "przegladarka",
                "przegladarce",
                "otworz",
                "wejdz",
                "sprawdz",
                "odczytaj",
                "stresc",
                "podsumuj",
                "www",
                "web",
                "strona",
                "strone",
                "witryna",
                "adres",
                "url",
                "http",
                "https",
                "link",
                "linki",
                "formularz",
                "dokumentacja",
                "docs",
                "browser",
            ),
            risk_level=RiskLevel.R2,
            args_model=BrowserAgentArgs,
            required_capabilities=frozenset({"browser_isolated_agent"}),
            reversible=True,
            sends_data_externally=True,
            timeout_seconds=35.0,
            scope_validator=_browser_scope,
            handler=_browser_handler,
            verifier=_browser_verifier,
            availability_check=_always_available,
        ),
    )
