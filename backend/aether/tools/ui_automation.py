"""Phase 1 Windows UI Automation (`windows.ui_automation`) with strict R2/R3/R4 security.

Provides a clean platform abstraction (`UIAutomationAdapter`):
- ``WindowsUIAutomationAdapter``: lazy-imports ``uiautomation`` / ``pywinauto`` on Windows 11
  so importing this module on Linux never fails.
- ``LinuxFallbackUIAutomationAdapter``: returns honest, structured unsupported-platform
  diagnostics on Linux without faking live UI state.
- Fully injectable via ``ToolExecutionContext.ui_automation_adapter`` for deterministic tests.

Security invariants (enforced strictly outside the LLM):
- **R4 (unconditional block)**: hard denylist of sensitive windows (password managers,
  banking/financial windows, incognito/private browser windows, UAC & Windows login/lock/
  credential dialogs) checked against BOTH explicit arguments AND actual resolved/active
  window metadata before reading any tree/text or executing click/type.
- **R2**: reading Accessibility Tree (``read_tree`` / ``inspect_tree``) or text (``read_text``)
  from an allowed window, with mandatory secret masking on all extracted text and node values.
- **R3**: clicking elements (``click``) or typing text (``type_text``) — always requires
  explicit user confirmation with a structured action preview (never covered by a trusted
  session).
- Zero shell invocation or subprocess spawning anywhere in this module.
"""

from __future__ import annotations

import importlib
import os
import re
import unicodedata
from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from aether.config.logging_setup import REDACTED, redact_text
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolExecutionError,
    ToolSpec,
    VerificationOutcome,
)

# ---------------------------------------------------------------------------
# Sensitive window hard denylist (R4 — unconditionally blocked)
# ---------------------------------------------------------------------------

SensitiveWindowCategory = Literal[
    "password_manager",
    "banking_financial",
    "incognito_private",
    "uac_credentials",
]

SENSITIVE_PROCESS_DENYLIST: dict[SensitiveWindowCategory, frozenset[str]] = {
    "password_manager": frozenset(
        {
            "keepass.exe",
            "keepassxc.exe",
            "bitwarden.exe",
            "1password.exe",
            "1password-browser.exe",
            "lastpass.exe",
            "dashlane.exe",
            "nordpass.exe",
            "protonpass.exe",
            "proton pass.exe",
            "enpass.exe",
            "roboform.exe",
            "keeper.exe",
            "keeperpasswordmanager.exe",
            "passbolt.exe",
            "buttercup.exe",
            "padloc.exe",
            "pwsafe.exe",
            "passwordsafe.exe",
            "vaultwarden.exe",
            "stickypassword.exe",
        }
    ),
    "banking_financial": frozenset(
        {
            "mbank.exe",
            "ipko.exe",
            "pekao.exe",
            "ingbank.exe",
            "santander.exe",
            "millennium.exe",
            "alior.exe",
            "bnpparibas.exe",
            "revolut.exe",
            "paypal.exe",
            "ledger live.exe",
            "ledgerlive.exe",
            "trezorsuite.exe",
            "exodus.exe",
            "electrum.exe",
        }
    ),
    "incognito_private": frozenset(
        {
            "torbrowser.exe",
            "tor.exe",
            "incognito.exe",
            "inprivate.exe",
        }
    ),
    "uac_credentials": frozenset(
        {
            "consent.exe",
            "logonui.exe",
            "credentialuibroker.exe",
            "lockapp.exe",
            "winlogon.exe",
            "lsass.exe",
            "sechealthui.exe",
            "windowssecurity.exe",
            "smartscreen.exe",
        }
    ),
}

_NORMALIZED_PROCESS_TO_CATEGORY: dict[str, tuple[SensitiveWindowCategory, str]] = {}
for _cat, _names in SENSITIVE_PROCESS_DENYLIST.items():
    for _raw in _names:
        _lower = _raw.strip().lower()
        _stem = _lower.removesuffix(".exe")
        _NORMALIZED_PROCESS_TO_CATEGORY[_lower] = (_cat, _raw)
        if _stem:
            _NORMALIZED_PROCESS_TO_CATEGORY[_stem] = (_cat, _raw)

_SENSITIVE_TITLE_PATTERNS: tuple[tuple[SensitiveWindowCategory, str, re.Pattern[str]], ...] = (
    # Password managers
    (
        "password_manager",
        "password_manager_keyword",
        re.compile(
            r"(?i)(?:"
            r"\bkeepass(?:xc)?\b|\bbitwarden\b|\b1password\b|\blastpass\b|\bdashlane\b|"
            r"\bnordpass\b|\bproton\s*pass\b|\benpass\b|\broboform\b|\bvaultwarden\b|"
            r"\bpassword\s*manager\b|\bpassword\s*safe\b|\bkeeper\s*vault\b|\bsticky\s*password\b|"
            r"\bmenedzer\s+hasel\b|\bsejf\s+hasel\b"
            r")"
        ),
    ),
    # Banking & financial windows
    (
        "banking_financial",
        "banking_financial_keyword",
        re.compile(
            r"(?i)(?:"
            r"\bbank(?:ing|owosc|owy|u|iem|i)?\b|\bmbank\b|\bpko\b|\bipko\b|\bpekao(?:24)?\b|"
            r"\bing\b|\bsantander\b|\bmillennium\b|\balior\b|\bbnp\s*paribas\b|"
            r"\brevolut\b|\bpaypal\b|\bstripe\s+dashboard\b|dashboard\.stripe\.com|"
            r"\bvelobank\b|\bcredit\s+agricole\b|\bnest\s*bank\b|\bciti\s*handlowy\b|"
            r"\bserwis\s+transakcyjny\b|\blogowanie\s+do\s+banku\b|\bonline\s+banking\b|"
            r"\binternet\s+banking\b|\bmoje\s+ing\b|\bledger\s+live\b|\bmetamask\b"
            r")"
        ),
    ),
    # Incognito / Private browser windows & tabs
    (
        "incognito_private",
        "incognito_private_keyword",
        re.compile(
            r"(?i)(?:"
            r"\bincognito\b|\bin-?private\b|\bprivate\s+browsing\b|\bprivate\s+window\b|"
            r"\bprivate\s+tab\b|\btryb\s+prywatny\b|\bokno\s+prywatne\b|\bkarta\s+prywatna\b|"
            r"\bprzegladanie\s+prywatne\b|\bprywatne\b|\btor\s+browser\b"
            r")"
        ),
    ),
    # UAC, Windows login, lock screen, credential broker & security prompts
    (
        "uac_credentials",
        "uac_credentials_keyword",
        re.compile(
            r"(?i)(?:"
            r"\buser\s+account\s+control\b|\bkontrola\s+konta\s+uzytkownika\b|"
            r"\bwindows\s+security\b|\bzabezpieczenia\s+systemu\s+windows\b|"
            r"\bsign\s+in\s+to\s+windows\b|\bzaloguj\s+sie\s+do\s+systemu\s+windows\b|"
            r"\bwindows\s+logon\b|\blogowanie\s+do\s+systemu\s+windows\b|\bwindows\s+hello\b|"
            r"\benter\s+network\s+credentials\b|\bwprowadz\s+poswiadczenia\b|"
            r"\bposwiadczenia\s+systemu\s+windows\b|\bcredential\s+manager\b|"
            r"\bmenedzer\s+poswiadczen\b|\block\s+screen\b|\bekran\s+blokady\b|\buac\b|"
            r"\bconsent\.exe\b|\blogonui\.exe\b|\bcredentialuibroker\.exe\b|\blockapp\.exe\b"
            r")"
        ),
    ),
)

_CATEGORY_LABELS_PL: dict[SensitiveWindowCategory, str] = {
    "password_manager": "menedżer haseł",
    "banking_financial": "okno bankowe/finansowe",
    "incognito_private": "okno prywatne/incognito",
    "uac_credentials": "UAC / ekran logowania lub zabezpieczeń Windows",
}

_EXTRA_UI_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), REDACTED),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), REDACTED),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), REDACTED),
    (
        re.compile(r"(?i)(has[łl]o|pin|cvv)(\s*[:=]\s*)['\"]?[^\s,'\";]+['\"]?"),
        rf"\1\2{REDACTED}",
    ),
)

_ALLOWED_SELECTOR_KEYS = frozenset({"name", "automation_id", "control_type", "type", "class_name"})

# Bidirectional PL/EN window title & executable process aliases for Windows 11 UI Automation.
# Sensitive R4 denylist is ALWAYS enforced before and after alias matching.
_WINDOW_APP_ALIAS_GROUPS: tuple[tuple[frozenset[str], frozenset[str]], ...] = (
    (
        frozenset({"notatnik", "notatnika", "notatniku", "notepad"}),
        frozenset({"notepad.exe"}),
    ),
    (
        frozenset({"kalkulator", "kalkulatora", "kalkulatorze", "calculator", "calc"}),
        frozenset({"calc.exe", "calculatorapp.exe"}),
    ),
    (
        frozenset({"eksplorator", "eksploratora", "eksplorator plikow", "eksploratora plikow", "file explorer", "explorer"}),
        frozenset({"explorer.exe"}),
    ),
    (
        frozenset({"ustawienia", "ustawien", "ustawieniach", "settings", "system settings"}),
        frozenset({"systemsettings.exe"}),
    ),
    (
        frozenset({"terminal", "terminala", "windows terminal", "konsola", "powershell", "wiersz polecenia", "command prompt"}),
        frozenset({"windowsterminal.exe", "wt.exe", "powershell.exe", "pwsh.exe", "cmd.exe"}),
    ),
    (
        frozenset({"vs code", "vscode", "visual studio code"}),
        frozenset({"code.exe"}),
    ),
)

_WINDOW_TITLE_PREFIX_RE = re.compile(
    r"^(?:w\s+oknie|okno|okna|oknie|aplikacj[aei]|program(?:u|ie)?)\s+",
    re.IGNORECASE,
)


def _fold_polish_ascii(text: str) -> str:
    """Fold Unicode diacritics (including Polish ł/Ł) to ASCII for reliable denylist matching."""
    replaced = text.replace("ł", "l").replace("Ł", "L")
    normalized = unicodedata.normalize("NFKD", replaced)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _expand_window_query_aliases(raw_query: str) -> tuple[frozenset[str], frozenset[str]]:
    """Expand a Polish/English window title or process query into canonical title needles & process names."""
    folded = _fold_polish_ascii(raw_query).strip().lower()
    cleaned = _WINDOW_TITLE_PREFIX_RE.sub("", folded).strip()
    base = cleaned or folded
    proc_cand = normalize_ui_process_name(base)
    proc_exe = proc_cand if proc_cand.endswith(".exe") else f"{proc_cand}.exe"

    title_needles: set[str] = {base}
    if folded and folded != base:
        title_needles.add(folded)
    proc_needles: set[str] = set()
    if proc_cand.endswith(".exe"):
        proc_needles.add(proc_cand)
        stem = proc_cand.removesuffix(".exe")
        if stem:
            title_needles.add(stem)

    for title_aliases, proc_aliases in _WINDOW_APP_ALIAS_GROUPS:
        if (
            base in title_aliases
            or proc_cand in proc_aliases
            or proc_exe in proc_aliases
            or any(alias in base for alias in title_aliases if len(alias) >= 5)
        ):
            title_needles.update(title_aliases)
            proc_needles.update(proc_aliases)

    return frozenset(t for t in title_needles if t), frozenset(proc_needles)


def matches_ui_window(
    info: WindowInfo,
    *,
    window_title: str | None = None,
    process_name: str | None = None,
) -> tuple[bool, int]:
    """Match a resolved WindowInfo against optional PL/EN title and/or process filters.

    Returns ``(matched, score)`` where higher score means a more exact match.
    """
    c_title = _fold_polish_ascii(info.title or "").strip().lower()
    c_proc = normalize_ui_process_name(info.process_name or "")
    c_proc_stem = c_proc.removesuffix(".exe")

    score = 0
    if process_name and process_name.strip():
        _, allowed_procs = _expand_window_query_aliases(process_name)
        raw_proc = normalize_ui_process_name(process_name)
        raw_stem = raw_proc.removesuffix(".exe")
        proc_ok = (
            c_proc == raw_proc
            or (bool(c_proc_stem) and c_proc_stem == raw_stem)
            or c_proc in allowed_procs
            or (bool(c_proc_stem) and f"{c_proc_stem}.exe" in allowed_procs)
        )
        if not proc_ok:
            return False, 0
        score += 3 if c_proc == raw_proc else 2

    if window_title and window_title.strip():
        raw_folded = _fold_polish_ascii(window_title).strip().lower()
        title_aliases, proc_aliases = _expand_window_query_aliases(window_title)

        if raw_folded and c_title == raw_folded:
            score += 6
        elif raw_folded and raw_folded in c_title:
            score += 5
        elif any(alias in c_title for alias in title_aliases):
            score += 4
        elif c_proc and (
            c_proc in proc_aliases
            or (bool(c_proc_stem) and f"{c_proc_stem}.exe" in proc_aliases)
        ):
            # Matches Polish/English apps by executable name (e.g. Windows 11 tabbed Notepad.exe).
            score += 3
        else:
            return False, 0

    return True, score


def _disable_uia_file_logging(auto: Any) -> None:
    """Prevent the third-party `uiautomation` package from creating `@AutomationLog.txt` on disk."""
    logger_obj = getattr(auto, "Logger", None)
    set_log_file = getattr(logger_obj, "SetLogFile", None)
    if callable(set_log_file):
        try:
            set_log_file("")
        except Exception:
            pass


def normalize_ui_process_name(name: str) -> str:
    """Normalize a process name or full executable path to a lowercase basename."""
    cleaned = name.strip().replace("\\", "/")
    base = cleaned.rsplit("/", 1)[-1]
    return base.strip().lower()


def redact_ui_text(text: str) -> tuple[str, bool]:
    """Mask secrets in UI-extracted text or typing previews using core ``redact_text`` + extra patterns."""
    masked = redact_text(text)
    for pattern, replacement in _EXTRA_UI_SECRET_PATTERNS:
        masked = pattern.sub(replacement, masked)
    # Guarantee idempotence with core redact_text.
    masked = redact_text(masked)
    return masked, (masked != text)


_UIA_SENDKEYS_SPECIAL_RE = re.compile(r"[{}]")


def escape_uia_sendkeys_text(text: str) -> str:
    """Escape `{` and `}` for ``uiautomation.SendKeys`` so literal text can never inject OS hotkeys."""
    return _UIA_SENDKEYS_SPECIAL_RE.sub(
        lambda m: "{{}" if m.group(0) == "{" else "{}}",
        text,
    )


def _redact_element_meta(element: dict[str, Any] | None) -> tuple[dict[str, Any] | None, bool]:
    """Redact all string values inside an element metadata dictionary."""
    if not isinstance(element, dict):
        return None, False
    sanitized: dict[str, Any] = {}
    any_redacted = False
    for key, val in element.items():
        if isinstance(val, str):
            masked, changed = redact_ui_text(val)
            sanitized[key] = masked
            any_redacted = any_redacted or changed
        else:
            sanitized[key] = val
    return sanitized, any_redacted


def _safe_import(module_name: str) -> Any | None:
    """Import an optional platform library without ever raising."""
    try:
        return importlib.import_module(module_name)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Structured Pydantic models
# ---------------------------------------------------------------------------


class SensitiveWindowMatch(BaseModel):
    """Result of checking window metadata against the hard R4 sensitive-window denylist."""

    model_config = ConfigDict(extra="forbid")

    blocked: bool = False
    category: SensitiveWindowCategory | None = None
    matched_rule: str | None = None
    reason: str | None = None


class WindowInfo(BaseModel):
    """Metadata describing a resolved or active OS window."""

    model_config = ConfigDict(extra="forbid")

    title: str = ""
    process_name: str = ""
    pid: int | None = None
    class_name: str | None = None
    hwnd: int | None = None
    is_active: bool = False


class UINode(BaseModel):
    """Structured Accessibility Tree node."""

    model_config = ConfigDict(extra="forbid")

    control_type: str
    name: str = ""
    automation_id: str | None = None
    class_name: str | None = None
    value: str | None = None
    is_enabled: bool = True
    is_offscreen: bool = False
    bounding_rect: dict[str, int] | None = None
    children: list[UINode] = Field(default_factory=list)


UINode.model_rebuild()


class ElementSelector(BaseModel):
    """Validated UI element selector derived from explicit args and/or selector expression."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    automation_id: str | None = None
    control_type: str | None = None
    class_name: str | None = None
    raw_selector: str | None = None

    def is_empty(self) -> bool:
        return not any((self.name, self.automation_id, self.control_type, self.class_name))

    def describe(self) -> str:
        parts: list[str] = []
        if self.control_type:
            parts.append(f"type:{self.control_type}")
        if self.name:
            parts.append(f"name:{self.name}")
        if self.automation_id:
            parts.append(f"automation_id:{self.automation_id}")
        if self.class_name:
            parts.append(f"class_name:{self.class_name}")
        return "; ".join(parts) if parts else "(aktywne pole okna)"


class UIActionPreview(BaseModel):
    """Structured pre-execution preview shown to the user before R2/R3 confirmation."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["read_tree", "inspect_tree", "read_text", "click", "type_text"]
    target_window: str
    target_process: str | None = None
    element_selector: str | None = None
    element_name: str | None = None
    masked_text_preview: str | None = None
    text_length: int | None = None
    submit_enter: bool = False
    risk_level: Literal["R2", "R3", "R4"]
    reversible: bool
    effect_summary: str


class UIAutomationArgs(BaseModel):
    """Strict Pydantic input schema for ``windows.ui_automation``."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["read_tree", "inspect_tree", "read_text", "click", "type_text"] = Field(
        ...,
        description="Akcja UI Automation: read_tree, inspect_tree, read_text, click lub type_text.",
        json_schema_extra={"router_hint": "read_tree|read_text|click|type_text"},
    )
    window_title: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="Opcjonalny fragment tytułu okna (puste = aktywne okno).",
    )
    process_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Opcjonalna nazwa procesu docelowego (np. WindowsTerminal.exe, Code.exe).",
    )
    element_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="Nazwa lub etykieta docelowego elementu UI.",
    )
    element_selector: str | None = Field(
        default=None,
        min_length=1,
        max_length=240,
        description="Opcjonalny selektor elementu, np. 'type:Button;name:OK' lub 'automation_id:btnRun'.",
    )
    automation_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=160,
        description="Opcjonalny identyfikator AutomationId kontrolki UIA.",
    )
    control_type: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="Opcjonalny typ kontrolki UIA (np. Button, Edit, Text, Document).",
    )
    text: str | None = Field(
        default=None,
        max_length=4000,
        description="Tekst do wpisania w elemencie (wymagany dla akcji type_text).",
    )
    submit_enter: bool = Field(
        default=False,
        description="Czy po wpisaniu tekstu nacisnąć Enter (tylko dla type_text).",
    )
    max_depth: int = Field(
        default=3,
        ge=1,
        le=6,
        description="Maksymalna głębokość drzewa dostępności dla read_tree/inspect_tree (1–6).",
    )
    max_nodes: int = Field(
        default=80,
        ge=1,
        le=200,
        description="Maksymalna liczba węzłów drzewa dostępności dla read_tree/inspect_tree (1–200).",
    )


class UIAutomationResult(BaseModel):
    """Structured output returned by ``windows.ui_automation``."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["read_tree", "inspect_tree", "read_text", "click", "type_text"]
    platform: str
    supported: bool
    window: WindowInfo | None = None
    tree: UINode | None = None
    node_count: int = 0
    truncated: bool = False
    text: str | None = None
    redacted: bool = False
    clicked: bool = False
    typed: bool = False
    element: dict[str, Any] | None = None
    preview: UIActionPreview | None = None
    message: str | None = None
    summary: str


# ---------------------------------------------------------------------------
# Sensitive window classification & selector parsing helpers
# ---------------------------------------------------------------------------


def classify_sensitive_window(
    *,
    window_title: str | None = None,
    process_name: str | None = None,
) -> SensitiveWindowMatch:
    """Return a match if ``window_title`` or ``process_name`` hits the R4 sensitive-window denylist."""
    if process_name and process_name.strip():
        norm_proc = normalize_ui_process_name(process_name)
        folded_proc = _fold_polish_ascii(norm_proc)
        for candidate in (norm_proc, norm_proc.removesuffix(".exe"), folded_proc, folded_proc.removesuffix(".exe")):
            hit = _NORMALIZED_PROCESS_TO_CATEGORY.get(candidate)
            if hit is not None:
                cat, rule = hit
                label = _CATEGORY_LABELS_PL[cat]
                return SensitiveWindowMatch(
                    blocked=True,
                    category=cat,
                    matched_rule=f"process:{rule}",
                    reason=(
                        f"Dostęp UI Automation do wrażliwego okna ({label}: proces '{process_name.strip()}') "
                        "jest bezwzględnie zablokowany na poziomie R4."
                    ),
                )
        for cat, rule_name, pattern in _SENSITIVE_TITLE_PATTERNS:
            if pattern.search(folded_proc):
                label = _CATEGORY_LABELS_PL[cat]
                return SensitiveWindowMatch(
                    blocked=True,
                    category=cat,
                    matched_rule=f"process_pattern:{rule_name}",
                    reason=(
                        f"Dostęp UI Automation do wrażliwego okna ({label}: proces '{process_name.strip()}') "
                        "jest bezwzględnie zablokowany na poziomie R4."
                    ),
                )

    if window_title and window_title.strip():
        raw_title = window_title.strip()
        folded_title = _fold_polish_ascii(raw_title)
        lowered_title = folded_title.lower()

        # Also check exact process name placed directly in title.
        norm_as_proc = normalize_ui_process_name(lowered_title)
        hit = _NORMALIZED_PROCESS_TO_CATEGORY.get(norm_as_proc)
        if hit is not None:
            cat, rule = hit
            label = _CATEGORY_LABELS_PL[cat]
            return SensitiveWindowMatch(
                blocked=True,
                category=cat,
                matched_rule=f"title_process:{rule}",
                reason=(
                    f"Dostęp UI Automation do wrażliwego okna ({label}: '{raw_title}') "
                    "jest bezwzględnie zablokowany na poziomie R4."
                ),
            )

        for cat, rule_name, pattern in _SENSITIVE_TITLE_PATTERNS:
            if pattern.search(folded_title):
                label = _CATEGORY_LABELS_PL[cat]
                return SensitiveWindowMatch(
                    blocked=True,
                    category=cat,
                    matched_rule=f"title:{rule_name}",
                    reason=(
                        f"Dostęp UI Automation do wrażliwego okna ({label}: '{raw_title}') "
                        "jest bezwzględnie zablokowany na poziomie R4."
                    ),
                )

    return SensitiveWindowMatch(blocked=False)


def assert_window_allowed(
    *,
    window_title: str | None = None,
    process_name: str | None = None,
) -> None:
    """Defense-in-depth guard raising ``ToolExecutionError`` if a window is R4-denylisted."""
    match = classify_sensitive_window(window_title=window_title, process_name=process_name)
    if match.blocked:
        raise ToolExecutionError(f"Zablokowano (R4): {match.reason}")


def parse_element_selector(
    *,
    element_name: str | None = None,
    element_selector: str | None = None,
    automation_id: str | None = None,
    control_type: str | None = None,
) -> tuple[ElementSelector | None, str | None]:
    """Parse and validate a structured UI element selector.

    Returns ``(selector, error_message)``.
    """
    parsed: dict[str, str | None] = {
        "name": element_name.strip() if element_name and element_name.strip() else None,
        "automation_id": automation_id.strip() if automation_id and automation_id.strip() else None,
        "control_type": control_type.strip() if control_type and control_type.strip() else None,
        "class_name": None,
        "raw_selector": element_selector.strip() if element_selector and element_selector.strip() else None,
    }

    if element_selector is not None:
        raw = element_selector.strip()
        if not raw:
            return None, "Selektor 'element_selector' nie może być pusty."
        parts = [p.strip() for p in raw.split(";") if p.strip()]
        if not parts:
            return None, "Selektor 'element_selector' nie zawiera poprawnych kryteriów."
        for part in parts:
            if ":" not in part:
                return (
                    None,
                    f"Nieprawidłowy segment selektora '{part}'. Użyj formatu 'klucz:wartość' "
                    "(dozwolone klucze: name, automation_id, control_type, type, class_name).",
                )
            key_raw, val_raw = part.split(":", 1)
            key = key_raw.strip().lower()
            val = val_raw.strip()
            if key not in _ALLOWED_SELECTOR_KEYS:
                return (
                    None,
                    f"Nieobsługiwany klucz selektora '{key}'. Dozwolone: "
                    "name, automation_id, control_type, type, class_name.",
                )
            if not val:
                return None, f"Pusta wartość dla klucza selektora '{key}'."
            canonical_key = "control_type" if key == "type" else key
            if parsed[canonical_key] is None:
                parsed[canonical_key] = val

    return ElementSelector(**parsed), None


def redact_ui_node(node: UINode) -> tuple[UINode, bool]:
    """Recursively redact secrets in a UINode Accessibility Tree."""
    any_redacted = False
    masked_name, r_name = redact_ui_text(node.name)
    any_redacted = any_redacted or r_name

    masked_value: str | None = node.value
    if node.value is not None:
        masked_value, r_val = redact_ui_text(node.value)
        any_redacted = any_redacted or r_val

    masked_children: list[UINode] = []
    for child in node.children:
        sanitized_child, r_child = redact_ui_node(child)
        any_redacted = any_redacted or r_child
        masked_children.append(sanitized_child)

    return (
        UINode(
            control_type=node.control_type,
            name=masked_name,
            automation_id=node.automation_id,
            class_name=node.class_name,
            value=masked_value,
            is_enabled=node.is_enabled,
            is_offscreen=node.is_offscreen,
            bounding_rect=node.bounding_rect,
            children=masked_children,
        ),
        any_redacted,
    )


def _count_ui_nodes(node: UINode | None) -> int:
    if node is None:
        return 0
    return 1 + sum(_count_ui_nodes(ch) for ch in node.children)


def _node_has_unredacted_secret(node_dict: dict[str, Any]) -> bool:
    name = node_dict.get("name")
    if isinstance(name, str) and redact_ui_text(name)[0] != name:
        return True
    val = node_dict.get("value")
    if isinstance(val, str) and redact_ui_text(val)[0] != val:
        return True
    for child in node_dict.get("children") or []:
        if isinstance(child, dict) and _node_has_unredacted_secret(child):
            return True
    return False


# ---------------------------------------------------------------------------
# Platform Abstraction Layer
# ---------------------------------------------------------------------------


class UIAutomationAdapter(ABC):
    """Abstract platform adapter for Windows UI Automation operations."""

    @property
    @abstractmethod
    def platform_name(self) -> str:
        """Canonical platform identifier (e.g. 'windows' or 'linux')."""

    @abstractmethod
    def resolve_target_window(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
    ) -> WindowInfo | None:
        """Resolve the active foreground window or matching top-level window metadata."""

    @abstractmethod
    def read_tree(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        max_depth: int = 3,
        max_nodes: int = 80,
    ) -> dict[str, Any]:
        """Read a bounded Accessibility Tree snapshot from the target window."""

    @abstractmethod
    def read_text(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector | None = None,
    ) -> dict[str, Any]:
        """Extract visible text from the target window or a matched UI element."""

    @abstractmethod
    def click_element(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector,
    ) -> dict[str, Any]:
        """Invoke or click a matched UI element inside the target window."""

    @abstractmethod
    def type_text(
        self,
        *,
        text: str,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector | None = None,
        submit_enter: bool = False,
    ) -> dict[str, Any]:
        """Focus the target element/window and enter ``text``."""


class WindowsUIAutomationAdapter(UIAutomationAdapter):
    """Windows 11 UI Automation adapter supporting ``uiautomation`` and ``pywinauto`` via lazy imports."""

    @property
    def platform_name(self) -> str:
        return "windows"

    @staticmethod
    def _process_name_for_pid(pid: int | None) -> str:
        if pid is None or pid <= 0:
            return ""
        psutil = _safe_import("psutil")
        if psutil is not None:
            try:
                return str(psutil.Process(pid).name() or "")
            except Exception:
                return ""
        return ""

    @staticmethod
    def _bounding_rect_dict(control: Any) -> dict[str, int] | None:
        rect = getattr(control, "BoundingRectangle", None)
        if rect is None:
            return None
        try:
            return {
                "left": int(rect.left),
                "top": int(rect.top),
                "right": int(rect.right),
                "bottom": int(rect.bottom),
            }
        except Exception:
            return None

    def _window_info_from_uia_control(self, control: Any, *, is_active: bool = False) -> WindowInfo:
        pid = getattr(control, "ProcessId", None)
        pid_int = int(pid) if isinstance(pid, int) and pid > 0 else None
        hwnd = getattr(control, "NativeWindowHandle", None)
        hwnd_int = int(hwnd) if isinstance(hwnd, int) and hwnd > 0 else None
        return WindowInfo(
            title=str(getattr(control, "Name", "") or ""),
            process_name=self._process_name_for_pid(pid_int),
            pid=pid_int,
            class_name=str(getattr(control, "ClassName", "") or "") or None,
            hwnd=hwnd_int,
            is_active=is_active,
        )

    def _find_uia_window(
        self,
        auto: Any,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
    ) -> tuple[Any, WindowInfo]:
        if not window_title and not process_name:
            fg = auto.GetForegroundControl()
            if fg is None:
                raise ToolExecutionError("Nie udało się odczytać aktywnego okna systemu Windows.")
            top = fg
            try:
                parent = top.GetTopLevelControl()
                if parent is not None:
                    top = parent
            except Exception:
                pass
            return top, self._window_info_from_uia_control(top, is_active=True)

        root = auto.GetRootControl()
        children = list(root.GetChildren() or [])

        best_match: tuple[Any, WindowInfo] | None = None
        best_score = -1
        for child in children:
            info = self._window_info_from_uia_control(child, is_active=False)
            matched, score = matches_ui_window(
                info,
                window_title=window_title,
                process_name=process_name,
            )
            if matched and score > best_score:
                best_match = (child, info)
                best_score = score
                if score >= 8:
                    break

        if best_match is None:
            desc = window_title or process_name or "(aktywne)"
            raise ToolExecutionError(f"Nie znaleziono okna pasującego do '{desc}'.")
        return best_match

    def _matches_selector_uia(self, control: Any, selector: ElementSelector) -> bool:
        c_name = str(getattr(control, "Name", "") or "")
        c_auto_id = str(getattr(control, "AutomationId", "") or "")
        c_type = str(getattr(control, "ControlTypeName", "") or "")
        c_class = str(getattr(control, "ClassName", "") or "")

        if selector.control_type:
            want = selector.control_type.strip().lower()
            got = c_type.strip().lower()
            if want != got and f"{want}control" != got:
                return False
        if selector.automation_id:
            if c_auto_id.strip().lower() != selector.automation_id.strip().lower():
                return False
        if selector.class_name:
            if selector.class_name.strip().lower() not in c_class.strip().lower():
                return False
        if selector.name:
            if selector.name.strip().lower() not in c_name.strip().lower():
                return False
        return True

    def _find_element_uia(
        self,
        window_control: Any,
        selector: ElementSelector,
        *,
        max_depth: int = 8,
        max_nodes: int = 600,
    ) -> Any:
        queue: list[tuple[Any, int]] = [(window_control, 0)]
        scanned = 0
        while queue and scanned < max_nodes:
            ctrl, depth = queue.pop(0)
            scanned += 1
            if depth > 0 and self._matches_selector_uia(ctrl, selector):
                return ctrl
            if depth < max_depth:
                try:
                    for child in ctrl.GetChildren() or []:
                        queue.append((child, depth + 1))
                except Exception:
                    continue
        raise ToolExecutionError(
            f"Nie znaleziono elementu UI pasującego do selektora '{selector.describe()}'."
        )

    def _extract_control_value_uia(self, control: Any) -> str | None:
        try:
            vp = control.GetValuePattern()
            if vp is not None and getattr(vp, "Value", None) is not None:
                return str(vp.Value)
        except Exception:
            pass
        try:
            tp = control.GetTextPattern()
            if tp is not None:
                doc = getattr(tp, "DocumentRange", None)
                if doc is not None:
                    txt = doc.GetText(-1)
                    if txt:
                        return str(txt)
        except Exception:
            pass
        return None

    def _build_tree_uia(
        self,
        control: Any,
        *,
        max_depth: int,
        max_nodes: int,
    ) -> tuple[UINode, int, bool]:
        count = 0
        truncated = False

        def _walk(ctrl: Any, depth: int) -> UINode:
            nonlocal count, truncated
            count += 1
            raw_type = str(getattr(ctrl, "ControlTypeName", "Control") or "Control")
            clean_type = raw_type.removesuffix("Control") if raw_type.endswith("Control") else raw_type
            children_nodes: list[UINode] = []
            if depth < max_depth:
                try:
                    raw_children = list(ctrl.GetChildren() or [])
                except Exception:
                    raw_children = []
                for child in raw_children:
                    if count >= max_nodes:
                        truncated = True
                        break
                    children_nodes.append(_walk(child, depth + 1))
            return UINode(
                control_type=clean_type or "Control",
                name=str(getattr(ctrl, "Name", "") or ""),
                automation_id=str(getattr(ctrl, "AutomationId", "") or "") or None,
                class_name=str(getattr(ctrl, "ClassName", "") or "") or None,
                value=self._extract_control_value_uia(ctrl),
                is_enabled=bool(getattr(ctrl, "IsEnabled", True)),
                is_offscreen=bool(getattr(ctrl, "IsOffscreen", False)),
                bounding_rect=self._bounding_rect_dict(ctrl),
                children=children_nodes,
            )

        tree = _walk(control, 0)
        return tree, count, truncated

    def _missing_dependency_response(self, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "platform": self.platform_name,
            "supported": False,
            "window": None,
            "message": (
                "Brak wymaganej biblioteki UI Automation dla Windows 11. "
                "Zainstaluj opcjonalnie pakiet `uiautomation` lub `pywinauto` w środowisku `.venv`."
            ),
        }
        if extra:
            payload.update(extra)
        return payload

    def resolve_target_window(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
    ) -> WindowInfo | None:
        auto = _safe_import("uiautomation")
        if auto is not None:
            _disable_uia_file_logging(auto)
            try:
                initializer = getattr(auto, "UIAutomationInitializerInThread", None)
                if callable(initializer):
                    with initializer():
                        _ctrl, info = self._find_uia_window(
                            auto,
                            window_title=window_title,
                            process_name=process_name,
                        )
                        return info
                _ctrl, info = self._find_uia_window(
                    auto,
                    window_title=window_title,
                    process_name=process_name,
                )
                return info
            except Exception:
                return None

        pywinauto = _safe_import("pywinauto")
        if pywinauto is not None:
            try:
                desktop = pywinauto.Desktop(backend="uia")
                windows = desktop.windows()
                best_info: WindowInfo | None = None
                best_score = -1
                for win in windows:
                    w_title = str(win.window_text() or "")
                    pid = int(win.process_id()) if hasattr(win, "process_id") else None
                    w_proc = self._process_name_for_pid(pid)
                    info = WindowInfo(title=w_title, process_name=w_proc, pid=pid, is_active=False)
                    if not window_title and not process_name:
                        return WindowInfo(title=w_title, process_name=w_proc, pid=pid, is_active=True)
                    matched, score = matches_ui_window(
                        info,
                        window_title=window_title,
                        process_name=process_name,
                    )
                    if matched and score > best_score:
                        best_info = info
                        best_score = score
                return best_info
            except Exception:
                return None
        return None

    def read_tree(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        max_depth: int = 3,
        max_nodes: int = 80,
    ) -> dict[str, Any]:
        assert_window_allowed(window_title=window_title, process_name=process_name)
        auto = _safe_import("uiautomation")
        if auto is None:
            return self._missing_dependency_response(extra={"tree": None, "node_count": 0, "truncated": False})
        _disable_uia_file_logging(auto)

        with auto.UIAutomationInitializerInThread():
            ctrl, info = self._find_uia_window(auto, window_title=window_title, process_name=process_name)
            assert_window_allowed(window_title=info.title, process_name=info.process_name)
            tree, count, truncated = self._build_tree_uia(ctrl, max_depth=max_depth, max_nodes=max_nodes)
            return {
                "platform": self.platform_name,
                "supported": True,
                "window": info.model_dump(),
                "tree": tree.model_dump(),
                "node_count": count,
                "truncated": truncated,
                "message": None,
            }

    def read_text(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector | None = None,
    ) -> dict[str, Any]:
        assert_window_allowed(window_title=window_title, process_name=process_name)
        auto = _safe_import("uiautomation")
        if auto is None:
            return self._missing_dependency_response(extra={"text": "", "element": None})
        _disable_uia_file_logging(auto)

        with auto.UIAutomationInitializerInThread():
            ctrl, info = self._find_uia_window(auto, window_title=window_title, process_name=process_name)
            assert_window_allowed(window_title=info.title, process_name=info.process_name)

            target_ctrl = ctrl
            element_meta: dict[str, Any] | None = None
            if selector is not None and not selector.is_empty():
                target_ctrl = self._find_element_uia(ctrl, selector)
                element_meta = {
                    "name": str(getattr(target_ctrl, "Name", "") or ""),
                    "automation_id": str(getattr(target_ctrl, "AutomationId", "") or "") or None,
                    "control_type": str(getattr(target_ctrl, "ControlTypeName", "") or ""),
                }

            direct = self._extract_control_value_uia(target_ctrl)
            chunks: list[str] = []
            if direct:
                chunks.append(direct)
            else:
                tree, _cnt, _trunc = self._build_tree_uia(target_ctrl, max_depth=4, max_nodes=120)

                def _collect(node: UINode) -> None:
                    if node.value and node.value.strip():
                        chunks.append(node.value.strip())
                    elif node.name and node.name.strip() and node.control_type in {"Text", "Edit", "Document", "Terminal", "ListItem"}:
                        chunks.append(node.name.strip())
                    for ch in node.children:
                        _collect(ch)

                _collect(tree)

            text = "\n".join(chunks)
            return {
                "platform": self.platform_name,
                "supported": True,
                "window": info.model_dump(),
                "text": text,
                "element": element_meta,
                "message": None,
            }

    def click_element(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector,
    ) -> dict[str, Any]:
        assert_window_allowed(window_title=window_title, process_name=process_name)
        auto = _safe_import("uiautomation")
        if auto is None:
            return self._missing_dependency_response(extra={"clicked": False, "element": None})
        _disable_uia_file_logging(auto)

        with auto.UIAutomationInitializerInThread():
            ctrl, info = self._find_uia_window(auto, window_title=window_title, process_name=process_name)
            assert_window_allowed(window_title=info.title, process_name=info.process_name)
            el = self._find_element_uia(ctrl, selector)
            if not bool(getattr(el, "IsEnabled", True)):
                raise ToolExecutionError(
                    f"Element UI '{selector.describe()}' jest nieaktywny (disabled)."
                )
            invoked = False
            try:
                inv = el.GetInvokePattern()
                if inv is not None:
                    inv.Invoke()
                    invoked = True
            except Exception:
                invoked = False
            if not invoked:
                el.Click()
            return {
                "platform": self.platform_name,
                "supported": True,
                "window": info.model_dump(),
                "clicked": True,
                "element": {
                    "name": str(getattr(el, "Name", "") or ""),
                    "automation_id": str(getattr(el, "AutomationId", "") or "") or None,
                    "control_type": str(getattr(el, "ControlTypeName", "") or ""),
                },
                "message": None,
            }

    def type_text(
        self,
        *,
        text: str,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector | None = None,
        submit_enter: bool = False,
    ) -> dict[str, Any]:
        assert_window_allowed(window_title=window_title, process_name=process_name)
        auto = _safe_import("uiautomation")
        if auto is None:
            return self._missing_dependency_response(extra={"typed": False, "element": None})
        _disable_uia_file_logging(auto)

        with auto.UIAutomationInitializerInThread():
            ctrl, info = self._find_uia_window(auto, window_title=window_title, process_name=process_name)
            assert_window_allowed(window_title=info.title, process_name=info.process_name)
            target = ctrl
            element_meta: dict[str, Any] | None = None
            if selector is not None and not selector.is_empty():
                target = self._find_element_uia(ctrl, selector)
                if not bool(getattr(target, "IsEnabled", True)):
                    raise ToolExecutionError(
                        f"Element UI '{selector.describe()}' jest nieaktywny (disabled)."
                    )
                element_meta = {
                    "name": str(getattr(target, "Name", "") or ""),
                    "automation_id": str(getattr(target, "AutomationId", "") or "") or None,
                    "control_type": str(getattr(target, "ControlTypeName", "") or ""),
                }

            try:
                target.SetFocus()
            except Exception:
                pass

            written_via_value = False
            if not submit_enter:
                try:
                    vp = target.GetValuePattern()
                    if vp is not None and not getattr(vp, "IsReadOnly", False):
                        vp.SetValue(text)
                        written_via_value = True
                except Exception:
                    written_via_value = False

            if not written_via_value:
                target.SendKeys(escape_uia_sendkeys_text(text), waitTime=0.02)
                if submit_enter:
                    target.SendKeys("{Enter}", waitTime=0.02)

            return {
                "platform": self.platform_name,
                "supported": True,
                "window": info.model_dump(),
                "typed": True,
                "element": element_meta,
                "message": None,
            }


class LinuxFallbackUIAutomationAdapter(UIAutomationAdapter):
    """Honest, safe fallback adapter for Linux/non-Windows environments (never fakes live UI state)."""

    @property
    def platform_name(self) -> str:
        return "linux"

    def resolve_target_window(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
    ) -> WindowInfo | None:
        _ = (window_title, process_name)
        return None

    def read_tree(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        max_depth: int = 3,
        max_nodes: int = 80,
    ) -> dict[str, Any]:
        _ = (max_depth, max_nodes)
        assert_window_allowed(window_title=window_title, process_name=process_name)
        return {
            "platform": self.platform_name,
            "supported": False,
            "window": None,
            "tree": None,
            "node_count": 0,
            "truncated": False,
            "message": (
                "Odczyt drzewa dostępności (Windows UI Automation) wymaga systemu Windows 11; "
                "w środowisku Linux działa bezpieczny tryb diagnostyczny bez symulowania okien."
            ),
        }

    def read_text(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector | None = None,
    ) -> dict[str, Any]:
        _ = selector
        assert_window_allowed(window_title=window_title, process_name=process_name)
        return {
            "platform": self.platform_name,
            "supported": False,
            "window": None,
            "text": "",
            "element": None,
            "message": (
                "Odczyt tekstu okna (Windows UI Automation) wymaga systemu Windows 11; "
                "na platformie Linux dostępny jest wyłącznie bezpieczny fallback."
            ),
        }

    def click_element(
        self,
        *,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector,
    ) -> dict[str, Any]:
        _ = selector
        assert_window_allowed(window_title=window_title, process_name=process_name)
        return {
            "platform": self.platform_name,
            "supported": False,
            "window": None,
            "clicked": False,
            "element": None,
            "message": (
                "Klikanie elementów UI (Windows UI Automation) nie jest obsługiwane na platformie Linux "
                "(funkcja wymaga Windows 11)."
            ),
        }

    def type_text(
        self,
        *,
        text: str,
        window_title: str | None = None,
        process_name: str | None = None,
        selector: ElementSelector | None = None,
        submit_enter: bool = False,
    ) -> dict[str, Any]:
        _ = (text, selector, submit_enter)
        assert_window_allowed(window_title=window_title, process_name=process_name)
        return {
            "platform": self.platform_name,
            "supported": False,
            "window": None,
            "typed": False,
            "element": None,
            "message": (
                "Wpisywanie tekstu do elementów UI (Windows UI Automation) nie jest obsługiwane na platformie Linux "
                "(funkcja wymaga Windows 11)."
            ),
        }


def resolve_ui_automation_adapter(ctx: ToolExecutionContext) -> UIAutomationAdapter:
    """Return injected UI Automation adapter from ``ctx`` or OS-appropriate default adapter."""
    if ctx.ui_automation_adapter is not None:
        return ctx.ui_automation_adapter
    if os.name == "nt":
        return WindowsUIAutomationAdapter()
    return LinuxFallbackUIAutomationAdapter()


def _always_available(_ctx: ToolExecutionContext) -> tuple[bool, str | None]:
    return True, None


# ---------------------------------------------------------------------------
# ToolSpec scope validator, handler, and independent verifier
# ---------------------------------------------------------------------------


def _build_action_preview(
    args: UIAutomationArgs,
    *,
    resolved_window: WindowInfo | None,
    selector: ElementSelector,
    risk_level: Literal["R2", "R3", "R4"],
) -> UIActionPreview:
    win_label = (
        (resolved_window.title if resolved_window and resolved_window.title else None)
        or (args.window_title.strip() if args.window_title else None)
        or (args.process_name.strip() if args.process_name else None)
        or "(aktywne okno)"
    )
    proc_label = (
        (resolved_window.process_name if resolved_window and resolved_window.process_name else None)
        or (args.process_name.strip() if args.process_name else None)
    )
    sel_desc = selector.describe() if not selector.is_empty() else None
    el_name = selector.name or args.element_name

    masked_preview: str | None = None
    text_len: int | None = None
    if args.action == "type_text" and args.text is not None:
        # Always redact the FULL text BEFORE truncating so secrets straddling index 120
        # can never be cut below their regex length and leak a partial secret prefix.
        full_masked, _ = redact_ui_text(args.text)
        if len(full_masked) > 120:
            masked_snippet = f"{full_masked[:120].rstrip()} ..."
        else:
            masked_snippet = full_masked
        masked_preview, _ = redact_ui_text(masked_snippet)
        text_len = len(args.text)

    if args.action in ("read_tree", "inspect_tree"):
        effect = f"Odczyt drzewa dostępności (R2, tylko odczyt) dla okna '{win_label}'."
        reversible = True
    elif args.action == "read_text":
        el_part = f" (element: {sel_desc})" if sel_desc else ""
        effect = (
            f"Odczyt tekstu (R2, z maskowaniem sekretów) z okna '{win_label}'{el_part}."
        )
        reversible = True
    elif args.action == "click":
        effect = (
            f"Kliknięcie elementu '{sel_desc or el_name}' w oknie '{win_label}' "
            "(akcja interaktywna R3 — nieodwracalna, wymaga wyraźnej zgody)."
        )
        reversible = False
    else:  # type_text
        enter_part = " + Enter" if args.submit_enter else ""
        el_part = f" w elemencie '{sel_desc}'" if sel_desc else " w aktywnym polu okna"
        effect = (
            f"Wpisanie tekstu ({text_len} znaków{enter_part}){el_part} "
            f"w oknie '{win_label}' (akcja interaktywna R3 — nieodwracalna, wymaga wyraźnej zgody) "
            f"| podgląd: {masked_preview}"
        )
        reversible = False

    return UIActionPreview(
        action=args.action,
        target_window=win_label,
        target_process=proc_label,
        element_selector=sel_desc,
        element_name=el_name,
        masked_text_preview=masked_preview,
        text_length=text_len,
        submit_enter=bool(args.submit_enter) if args.action == "type_text" else False,
        risk_level=risk_level,
        reversible=reversible,
        effect_summary=effect,
    )


def _check_sensitive_for_request(
    args: UIAutomationArgs,
    adapter: UIAutomationAdapter,
) -> tuple[SensitiveWindowMatch, WindowInfo | None]:
    """Check BOTH explicitly requested window metadata AND actual resolved/active window."""
    explicit_hit = classify_sensitive_window(
        window_title=args.window_title,
        process_name=args.process_name,
    )
    if explicit_hit.blocked:
        return explicit_hit, None

    try:
        resolved = adapter.resolve_target_window(
            window_title=args.window_title.strip() if args.window_title else None,
            process_name=args.process_name.strip() if args.process_name else None,
        )
    except Exception:
        resolved = None

    if resolved is not None:
        resolved_hit = classify_sensitive_window(
            window_title=resolved.title,
            process_name=resolved.process_name,
        )
        if resolved_hit.blocked:
            return resolved_hit, resolved

    return SensitiveWindowMatch(blocked=False), resolved


def _ui_automation_scope(args: BaseModel, ctx: ToolExecutionContext) -> ScopeAssessment:
    assert isinstance(args, UIAutomationArgs)

    selector, selector_err = parse_element_selector(
        element_name=args.element_name,
        element_selector=args.element_selector,
        automation_id=args.automation_id,
        control_type=args.control_type,
    )
    if selector_err is not None or selector is None:
        return ScopeAssessment(
            allowed=False,
            scope_path="windows:ui_automation",
            target_resources=("ui_automation",),
            expected_effect="Nieprawidłowy selektor elementu UI.",
            denial_reason=selector_err or "Nieprawidłowy selektor elementu UI.",
        )

    if args.action == "click" and selector.is_empty():
        return ScopeAssessment(
            allowed=False,
            scope_path="windows:ui_automation:interact",
            target_resources=(args.window_title or args.process_name or "active_window",),
            expected_effect="Brak wskazanego elementu UI do kliknięcia.",
            denial_reason=(
                "Akcja 'click' wymaga podania elementu docelowego ('element_name', "
                "'element_selector' lub 'automation_id')."
            ),
        )

    if args.action == "type_text" and (args.text is None or len(args.text) == 0):
        return ScopeAssessment(
            allowed=False,
            scope_path="windows:ui_automation:interact",
            target_resources=(args.window_title or args.process_name or "active_window",),
            expected_effect="Brak tekstu do wpisania w elemencie UI.",
            denial_reason="Akcja 'type_text' wymaga niepustego parametru 'text'.",
        )

    adapter = resolve_ui_automation_adapter(ctx)
    sensitive_match, resolved_window = _check_sensitive_for_request(args, adapter)
    if sensitive_match.blocked:
        target_label = (
            (resolved_window.title if resolved_window and resolved_window.title else None)
            or (resolved_window.process_name if resolved_window and resolved_window.process_name else None)
            or (args.window_title or args.process_name or "active_window")
        )
        # allowed=True + effective_risk_level=R4 ensures PermissionManager unconditionally
        # blocks at R4, logs `blocked_r4` in security_events, and never creates an approval.
        return ScopeAssessment(
            allowed=True,
            scope_path="windows:ui_automation:sensitive",
            target_resources=(target_label,),
            expected_effect=f"ZABLOKOWANA (R4): {sensitive_match.reason}",
            effective_risk_level=RiskLevel.R4,
            reversible_override=False,
            sends_data_externally_override=False,
            require_explicit_approval=True,
        )

    is_interactive = args.action in ("click", "type_text")
    effective_risk: RiskLevel = RiskLevel.R3 if is_interactive else RiskLevel.R2
    preview = _build_action_preview(
        args,
        resolved_window=resolved_window,
        selector=selector,
        risk_level="R3" if is_interactive else "R2",
    )
    resources = [f"window:{preview.target_window}"]
    if preview.target_process:
        resources.append(f"process:{preview.target_process}")
    if preview.element_selector:
        resources.append(f"element:{preview.element_selector}")

    return ScopeAssessment(
        allowed=True,
        scope_path="windows:ui_automation:interact" if is_interactive else "windows:ui_automation:read",
        target_resources=tuple(resources),
        expected_effect=preview.effect_summary,
        effective_risk_level=effective_risk,
        reversible_override=(not is_interactive),
        sends_data_externally_override=False,
        require_explicit_approval=is_interactive,
        action_preview=preview.model_dump(),
    )


def _ui_automation_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, UIAutomationArgs)

    selector, selector_err = parse_element_selector(
        element_name=args.element_name,
        element_selector=args.element_selector,
        automation_id=args.automation_id,
        control_type=args.control_type,
    )
    if selector_err is not None or selector is None:
        raise ToolExecutionError(selector_err or "Nieprawidłowy selektor elementu UI.")

    adapter = resolve_ui_automation_adapter(ctx)

    # Defense-in-depth Layer 2: check BOTH explicit args AND resolved/active window right before execution
    # (prevents TOCTOU window switching after approval).
    sensitive_match, resolved_window = _check_sensitive_for_request(args, adapter)
    if sensitive_match.blocked:
        raise ToolExecutionError(f"Zablokowano (R4): {sensitive_match.reason}")

    win_title_arg = args.window_title.strip() if args.window_title else None
    proc_name_arg = args.process_name.strip() if args.process_name else None

    if args.action in ("read_tree", "inspect_tree"):
        raw = adapter.read_tree(
            window_title=win_title_arg,
            process_name=proc_name_arg,
            max_depth=args.max_depth,
            max_nodes=args.max_nodes,
        )
    elif args.action == "read_text":
        raw = adapter.read_text(
            window_title=win_title_arg,
            process_name=proc_name_arg,
            selector=selector if not selector.is_empty() else None,
        )
    elif args.action == "click":
        if selector.is_empty():
            raise ToolExecutionError("Akcja 'click' wymaga wskazania elementu UI.")
        raw = adapter.click_element(
            window_title=win_title_arg,
            process_name=proc_name_arg,
            selector=selector,
        )
    else:  # type_text
        if not args.text:
            raise ToolExecutionError("Akcja 'type_text' wymaga niepustego tekstu.")
        raw = adapter.type_text(
            text=args.text,
            window_title=win_title_arg,
            process_name=proc_name_arg,
            selector=selector if not selector.is_empty() else None,
            submit_enter=args.submit_enter,
        )

    # Defense-in-depth Layer 3: validate actual returned window metadata BEFORE exposing any data.
    returned_win_raw = raw.get("window")
    returned_win: WindowInfo | None = None
    if isinstance(returned_win_raw, WindowInfo):
        returned_win = returned_win_raw
    elif isinstance(returned_win_raw, dict):
        returned_win = WindowInfo.model_validate(returned_win_raw)

    if returned_win is not None:
        assert_window_allowed(
            window_title=returned_win.title,
            process_name=returned_win.process_name,
        )

    raw_tree = raw.get("tree")
    sanitized_tree: UINode | None = None
    redacted = False
    node_count = 0
    if raw_tree is not None:
        tree_model = raw_tree if isinstance(raw_tree, UINode) else UINode.model_validate(raw_tree)
        if tree_model.control_type.lower() == "window" and tree_model.name:
            assert_window_allowed(window_title=tree_model.name)
        sanitized_tree, tree_redacted = redact_ui_node(tree_model)
        redacted = redacted or tree_redacted
        node_count = int(raw.get("node_count") or _count_ui_nodes(sanitized_tree))

    masked_text: str | None = None
    if raw.get("text") is not None:
        masked_text, text_redacted = redact_ui_text(str(raw.get("text") or ""))
        redacted = redacted or text_redacted

    sanitized_element, el_redacted = _redact_element_meta(
        raw.get("element") if isinstance(raw.get("element"), dict) else None
    )
    redacted = redacted or el_redacted

    is_interactive = args.action in ("click", "type_text")
    preview = _build_action_preview(
        args,
        resolved_window=returned_win or resolved_window,
        selector=selector,
        risk_level="R3" if is_interactive else "R2",
    )

    supported = bool(raw.get("supported"))
    platform_name = str(raw.get("platform") or adapter.platform_name)
    message = str(raw["message"]) if raw.get("message") else None

    if not supported:
        summary = message or "Windows UI Automation nie jest obsługiwane w tym środowisku."
    elif args.action in ("read_tree", "inspect_tree"):
        red_suffix = " (wykryte sekrety zostały zamaskowane)" if redacted else ""
        summary = (
            f"Odczytano drzewo dostępności okna '{preview.target_window}' "
            f"({node_count} węzłów){red_suffix}."
        )
    elif args.action == "read_text":
        red_suffix = " (wykryte sekrety zostały zamaskowane)" if redacted else ""
        text_len = len(masked_text or "")
        summary = f"Odczytano tekst z okna '{preview.target_window}' ({text_len} znaków){red_suffix}."
    elif args.action == "click":
        summary = f"Kliknięto element '{selector.describe()}' w oknie '{preview.target_window}'."
    else:
        summary = (
            f"Wpisano tekst ({preview.text_length} znaków) "
            f"w oknie '{preview.target_window}' | podgląd: {preview.masked_text_preview}"
        )
    summary, _ = redact_ui_text(summary)

    result = UIAutomationResult(
        action=args.action,
        platform=platform_name,
        supported=supported,
        window=returned_win,
        tree=sanitized_tree,
        node_count=node_count,
        truncated=bool(raw.get("truncated", False)),
        text=masked_text,
        redacted=redacted,
        clicked=bool(raw.get("clicked", False)) if supported else False,
        typed=bool(raw.get("typed", False)) if supported else False,
        element=sanitized_element,
        preview=preview,
        message=message,
        summary=summary,
    )
    return result.model_dump()


def _ui_automation_verifier(
    args: BaseModel, output: dict[str, Any], _ctx: ToolExecutionContext
) -> VerificationOutcome:
    assert isinstance(args, UIAutomationArgs)
    if "supported" not in output or "platform" not in output:
        return VerificationOutcome(False, "Brak metadanych platformy w wyniku UI Automation.")

    # Verify returned window is never sensitive.
    win = output.get("window")
    if isinstance(win, dict):
        hit = classify_sensitive_window(
            window_title=win.get("title"),
            process_name=win.get("process_name"),
        )
        if hit.blocked:
            return VerificationOutcome(False, f"Wykryto niedozwolone wrażliwe okno R4 w wyniku: {hit.category}.")

    # Verify zero unredacted secrets leaked into text, tree, element, summary, or preview.
    text_val = output.get("text")
    if isinstance(text_val, str) and redact_ui_text(text_val)[0] != text_val:
        return VerificationOutcome(False, "Wykryto niezamaskowany sekret w odczytanym tekście UI.")

    summary_val = str(output.get("summary") or "")
    if redact_ui_text(summary_val)[0] != summary_val:
        return VerificationOutcome(False, "Wykryto niezamaskowany sekret w podsumowaniu UI Automation.")

    preview_val = output.get("preview")
    if isinstance(preview_val, dict):
        p_text = preview_val.get("masked_text_preview")
        if isinstance(p_text, str) and redact_ui_text(p_text)[0] != p_text:
            return VerificationOutcome(False, "Wykryto niezamaskowany sekret w podglądzie wpisywania.")

    element_val = output.get("element")
    if isinstance(element_val, dict):
        for el_field_val in element_val.values():
            if isinstance(el_field_val, str) and redact_ui_text(el_field_val)[0] != el_field_val:
                return VerificationOutcome(False, "Wykryto niezamaskowany sekret w metadanych elementu UI.")

    tree_val = output.get("tree")
    if isinstance(tree_val, dict) and _node_has_unredacted_secret(tree_val):
        return VerificationOutcome(False, "Wykryto niezamaskowany sekret w drzewie dostępności UI.")

    if not output["supported"]:
        if output.get("clicked") is True or output.get("typed") is True:
            return VerificationOutcome(
                False, "Nieprawidłowy stan fallbacku: oznaczono interakcję UI jako wykonaną."
            )
        return VerificationOutcome(True, "Zweryfikowano jawny fallback UI Automation dla nieobsługiwanej platformy.")

    if args.action in ("read_tree", "inspect_tree"):
        if not isinstance(tree_val, dict):
            return VerificationOutcome(False, "Nie zwrócono drzewa dostępności UI.")
        return VerificationOutcome(True, "Odczyt drzewa dostępności UI i maskowanie sekretów zweryfikowane.")

    if args.action == "read_text":
        if not isinstance(text_val, str):
            return VerificationOutcome(False, "Nie zwrócono tekstu z okna UI.")
        return VerificationOutcome(True, "Odczyt tekstu okna UI i maskowanie sekretów zweryfikowane.")

    if args.action == "click":
        if output.get("clicked") is not True:
            return VerificationOutcome(False, "Nie potwierdzono kliknięcia elementu UI.")
        return VerificationOutcome(True, "Kliknięcie elementu UI zweryfikowane.")

    if output.get("typed") is not True:
        return VerificationOutcome(False, "Nie potwierdzono wpisania tekstu do elementu UI.")
    return VerificationOutcome(True, "Wpisanie tekstu do elementu UI zweryfikowane.")


def build_ui_automation_tools() -> tuple[ToolSpec, ...]:
    """Return Phase 1 Windows UI Automation ToolSpec for registration in ToolRegistry."""
    return (
        ToolSpec(
            name="windows.ui_automation",
            title="Windows UI Automation (drzewo UI, odczyt, kliknięcie, wpisywanie)",
            description=(
                "Odczytuje drzewo dostępności (Accessibility Tree) i tekst dozwolonych okien (R2) "
                "oraz klika lub wpisuje tekst w elementach UI po jawnej zgodzie R3 z podglądem; "
                "twardo blokuje wrażliwe okna (menedżery haseł, banki, incognito, UAC) na poziomie R4."
            ),
            short_description="UI okien: tekst, drzewo, klik",
            examples=(
                "odczytaj tekst z okna Notatnika",
                "kliknij przycisk w oknie",
                "odczytaj błąd z terminala",
                "wpisz tekst w oknie notatnika",
            ),
            tags=(
                "ui",
                "uia",
                "automation",
                "okno",
                "okna",
                "otwarte okno",
                "odczytaj tekst",
                "przeczytaj",
                "zawartosc",
                "tekst",
                "notatnik",
                "notepad",
                "kalkulator",
                "eksplorator",
                "ustawienia",
                "przycisk",
                "kontrolka",
                "pole",
                "kliknij",
                "nacisnij",
                "wpisz",
                "drzewo ui",
            ),
            risk_level=RiskLevel.R2,
            args_model=UIAutomationArgs,
            required_capabilities=frozenset({"windows_ui_automation"}),
            reversible=True,
            sends_data_externally=False,
            timeout_seconds=12.0,
            scope_validator=_ui_automation_scope,
            handler=_ui_automation_handler,
            verifier=_ui_automation_verifier,
            availability_check=_always_available,
        ),
    )
