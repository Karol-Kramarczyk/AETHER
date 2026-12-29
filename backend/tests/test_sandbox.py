"""Phase 1 tests: Ephemeral Python Sandbox (AST validator, runtime confinement, dynamic R2/R3 risk, isolation, and API approval flow)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from aether.ai.intent import build_intent_system_prompt
from aether.ai.providers.gemini import GeminiProvider
from aether.api.server import create_app
from aether.config.logging_setup import REDACTED
from aether.config.settings import load_settings
from aether.core.permissions.manager import (
    PermissionDecisionKind,
    PermissionDeniedError,
    PermissionManager,
)
from aether.database.sqlite_store import SQLiteStore
from aether.sandbox.models import RunEphemeralScriptArgs, normalize_two_line_summary
from aether.sandbox.runner import (
    MAX_SANDBOX_OUTPUT_BYTES,
    build_sanitized_sandbox_env,
    execute_ephemeral_script,
)
from aether.sandbox.validator import validate_ephemeral_script
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import (
    RiskLevel,
    ScopeAssessment,
    ToolExecutionContext,
    ToolScopeViolationError,
    ToolSpec,
    VerificationOutcome,
)
from aether.tools.registry import ToolRegistry

TEST_TOKEN = "aether_phase1_sandbox_test_token_0123456789"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_ctx(tmp_path: Path, registry: ToolRegistry) -> ToolExecutionContext:
    ws = tmp_path / "workspace"
    notes = tmp_path / "workspace_notes"
    ws.mkdir(parents=True, exist_ok=True)
    notes.mkdir(parents=True, exist_ok=True)
    ctx_holder: dict[str, ToolExecutionContext] = {}
    ctx = ToolExecutionContext(
        workspace_notes_dir=notes,
        workspace_dir=ws,
        allowed_read_roots=(ws, notes),
        allowed_write_roots=(ws, notes),
        host="127.0.0.1",
        port=8765,
        diagnostics_provider=lambda: {"database": {"exists": True}, "tools": []},
        registry_summary_provider=lambda: registry.list_tools(ctx_holder["ctx"]),
    )
    ctx_holder["ctx"] = ctx
    return ctx


def _make_mock_ollama(reply_map: dict[str, str]) -> GeminiProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={"models": [{"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]}]},
            )
        if ":generateContent" in request.url.path:
            payload = json.loads(request.content.decode("utf-8"))
            contents = payload.get("contents") or []
            user_text = ""
            if contents and isinstance(contents[-1], dict):
                parts = contents[-1].get("parts") or []
                if parts and isinstance(parts[0], dict):
                    user_text = str(parts[0].get("text") or "")
            reply = reply_map.get(user_text, '{"intent": "chat"}')
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": reply}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"candidatesTokenCount": 32},
                },
            )
        return httpx.Response(404, json={"error": {"code": 404, "message": "not found"}})

    return GeminiProvider(
        api_key_provider=lambda: "AIzaSySandboxTestKey0123456789abcdefgh",
        transport=httpx.MockTransport(handler),
        retry_delays=(0.0,),
    )


def _wait_for_status(
    client: TestClient, task_id: str, expected: set[str], timeout: float = 8.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        last = resp.json()["task"]
        if last["status"] in expected:
            return last
        time.sleep(0.02)
    raise AssertionError(f"Task {task_id} did not reach {expected}; last={last.get('status')}")


# ---------------------------------------------------------------------------
# 1. Static AST Validator Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "expected_code"),
    [
        ("import subprocess\nsubprocess.run(['ls'])", "FORBIDDEN_IMPORT"),
        ("import ctypes\nprint(ctypes)", "FORBIDDEN_IMPORT"),
        ("import importlib\nimportlib.import_module('os')", "FORBIDDEN_IMPORT"),
        ("import sys\nprint(sys.modules)", "FORBIDDEN_IMPORT"),
        ("import builtins\nprint(builtins)", "FORBIDDEN_IMPORT"),
        ("import inspect\nprint(inspect.stack())", "FORBIDDEN_IMPORT"),
        ("import socket\nsocket.socket()", "FORBIDDEN_NETWORK_IMPORT"),
        ("import requests\nrequests.get('http://example.com')", "FORBIDDEN_NETWORK_IMPORT"),
        ("import urllib.request\nurllib.request.urlopen('http://x')", "FORBIDDEN_NETWORK_IMPORT"),
        ("import http.client\nprint(http.client)", "FORBIDDEN_NETWORK_IMPORT"),
        ("import httpx\nprint(httpx)", "FORBIDDEN_NETWORK_IMPORT"),
        ("import urllib3\nprint(urllib3)", "FORBIDDEN_NETWORK_IMPORT"),
        ("import aether.config.secrets", "FORBIDDEN_INTERNAL_IMPORT"),
        ("from aether.core.permissions import manager", "FORBIDDEN_INTERNAL_IMPORT"),
        ("import os as o\no.system('whoami')", "FORBIDDEN_CALL"),
        ("import os as _o\n_o.popen('id')", "FORBIDDEN_CALL"),
        ("import os as _o\nprint(_o.environ)", "FORBIDDEN_ENV_ACCESS"),
        ("import os as _o\nprint(_o.getenv('AETHER_SESSION_TOKEN'))", "FORBIDDEN_ENV_ACCESS"),
        ("from os import system as run_it\nrun_it('id')", "FORBIDDEN_IMPORT_SYMBOL"),
        ("from os import environ\nprint(environ)", "FORBIDDEN_IMPORT_SYMBOL"),
        ("from os import *", "FORBIDDEN_WILDCARD_IMPORT"),
        ("import shutil as sh\nsh.rmtree('dir')", "FORBIDDEN_CALL"),
        ("eval('1 + 1')", "FORBIDDEN_BUILTIN"),
        ("exec('x = 1')", "FORBIDDEN_BUILTIN"),
        ("compile('1', '<x>', 'eval')", "FORBIDDEN_BUILTIN"),
        ("__import__('os')", "FORBIDDEN_BUILTIN"),
        ("f = eval\nf('2')", "FORBIDDEN_BUILTIN"),
        ("getattr((), '__class__')", "FORBIDDEN_BUILTIN"),
        ("globals()", "FORBIDDEN_BUILTIN"),
        ("locals()", "FORBIDDEN_BUILTIN"),
        ("vars()", "FORBIDDEN_BUILTIN"),
        ("input('prompt')", "FORBIDDEN_BUILTIN"),
        ("().__class__.__bases__[0].__subclasses__()", "FORBIDDEN_DUNDER_ACCESS"),
        ("x = (lambda: 1).__globals__", "FORBIDDEN_DUNDER_ACCESS"),
        ("open('../secret.txt').read()", "STATIC_PATH_ESCAPE"),
        ("open('/etc/passwd').read()", "STATIC_PATH_ESCAPE"),
        ("from pathlib import Path\nPath('C:\\\\Windows\\\\win.ini').read_text()", "STATIC_PATH_ESCAPE"),
        ("p = '../outside.txt'\nopen(p).read()", "STATIC_PATH_ESCAPE"),
        ("from pathlib import Path\nPath('.') / '../secret.txt'", "STATIC_PATH_ESCAPE"),
        ("open('.env').read()", "STATIC_SECRET_FILE_ACCESS"),
    ],
)
def test_ast_validator_blocks_unsafe_constructs(code: str, expected_code: str) -> None:
    result = validate_ephemeral_script(code)
    assert result.valid is False
    codes = {issue.code for issue in result.issues}
    assert expected_code in codes, f"Expected {expected_code} in {codes} for code:\n{code}"


def test_ast_validator_allows_safe_read_only_and_escalates_writes_monotonically() -> None:
    ro = validate_ephemeral_script(
        "import json\nfrom pathlib import Path\ndata = Path('sample.json').read_text(encoding='utf-8')\nprint(len(data))\n",
        modifies_files=False,
    )
    assert ro.valid is True
    assert ro.detected_file_modification is False
    assert ro.effective_risk_level == RiskLevel.R2

    # Explicitly declared write -> R3 even if AST sees no file write.
    declared_w = validate_ephemeral_script("print(2 + 2)", modifies_files=True)
    assert declared_w.valid is True
    assert declared_w.detected_file_modification is False
    assert declared_w.effective_risk_level == RiskLevel.R3

    # AST detects write even when AI claims modifies_files=False -> monotonic R3 escalation!
    write_snippets = [
        "open('out.txt', 'w').write('hi')",
        "open('out.txt', mode='a').write('hi')",
        "m = 'w'\nopen('out.txt', m).write('hi')",
        "from pathlib import Path\nPath('out.txt').write_text('hi', encoding='utf-8')",
        "from pathlib import Path\nPath('sub').mkdir(exist_ok=True)",
        "from pathlib import Path\nPath('old.txt').unlink()",
        "import os as _o\n_o.mkdir('sub')",
        "import os as _o\n_o.rename('a.txt', 'b.txt')",
        "import shutil as sh\nsh.copy('a.txt', 'b.txt')",
    ]
    for snippet in write_snippets:
        res = validate_ephemeral_script(snippet, modifies_files=False)
        assert res.valid is True, f"Snippet unexpectedly rejected: {res.issues}"
        assert res.detected_file_modification is True, f"Failed to detect write in:\n{snippet}"
        assert res.effective_risk_level == RiskLevel.R3


def test_args_model_timeout_clamping_and_two_line_summary() -> None:
    low = RunEphemeralScriptArgs(code="print(1)", summary="Policz wynik w Pythonie.", timeout_seconds=0)
    assert low.timeout_seconds == 1
    assert len(low.summary.splitlines()) == 2

    high = RunEphemeralScriptArgs(
        code="print(1)",
        summary="Linia pierwsza.\nLinia druga.\nLinia trzecia.",
        timeout_seconds=120,
    )
    assert high.timeout_seconds == 30
    lines = high.summary.splitlines()
    assert len(lines) == 2
    assert lines[0] == "Linia pierwsza."
    assert "Linia druga." in lines[1] and "Linia trzecia." in lines[1]

    two = normalize_two_line_summary("Krok 1\nKrok 2")
    assert two == "Krok 1\nKrok 2"


# ---------------------------------------------------------------------------
# 2. Runtime Confinement & Isolation Tests
# ---------------------------------------------------------------------------


def test_runtime_confinement_blocks_computed_path_and_symlink_escapes(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside_secret.txt"
    outside.write_text("TOP_SECRET_OUTSIDE_CONTENT", encoding="utf-8")

    # Computed absolute path escape (bypasses static literal checks via chr(47)).
    computed_code = (
        f"p = {repr(str(outside))}\n"
        "print(open(p).read())\n"
    )
    res_computed = execute_ephemeral_script(computed_code, allowed_root=workspace, allow_write=False)
    assert res_computed.ok is False
    assert "PermissionError" in res_computed.stderr
    assert "TOP_SECRET_OUTSIDE_CONTENT" not in res_computed.stdout

    # Also test chr(47) + 'etc/passwd' construction explicitly.
    etc_code = "open(chr(47) + 'etc' + chr(47) + 'passwd').read()"
    res_etc = execute_ephemeral_script(etc_code, allowed_root=workspace, allow_write=False)
    assert res_etc.ok is False
    assert "PermissionError" in res_etc.stderr

    # Symlink escape inside workspace pointing to file outside workspace.
    link_path = workspace / "escape_link.txt"
    try:
        os.symlink(outside, link_path)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows wymaga Trybu dewelopera lub uprawnień administratora do tworzenia symlinków")
        raise

    res_sym_open = execute_ephemeral_script(
        "print(open('escape_link.txt').read())",
        allowed_root=workspace,
        allow_write=False,
    )
    assert res_sym_open.ok is False
    assert "PermissionError" in res_sym_open.stderr
    assert "TOP_SECRET_OUTSIDE_CONTENT" not in res_sym_open.stdout

    res_sym_pathlib = execute_ephemeral_script(
        "from pathlib import Path\nprint(Path('escape_link.txt').read_text())",
        allowed_root=workspace,
        allow_write=False,
    )
    assert res_sym_pathlib.ok is False
    assert "PermissionError" in res_sym_pathlib.stderr

    # Even in R3 write mode, writing through a symlink escaping workspace MUST fail!
    res_sym_write = execute_ephemeral_script(
        "open('escape_link.txt', 'w').write('PWNED')",
        allowed_root=workspace,
        allow_write=True,
    )
    assert res_sym_write.ok is False
    assert "PermissionError" in res_sym_write.stderr
    assert outside.read_text(encoding="utf-8") == "TOP_SECRET_OUTSIDE_CONTENT"


def test_runtime_confinement_blocks_writes_in_readonly_r2_mode_and_allows_in_r3_mode(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    existing = workspace / "data.txt"
    existing.write_text("hello sandbox", encoding="utf-8")

    # Read works in R2 read-only mode.
    read_res = execute_ephemeral_script(
        "from pathlib import Path\nprint(Path('data.txt').read_text(encoding='utf-8').upper())",
        allowed_root=workspace,
        allow_write=False,
    )
    assert read_res.ok is True
    assert read_res.exit_code == 0
    assert read_res.stdout.strip() == "HELLO SANDBOX"

    # Write attempts in R2 read-only mode must raise PermissionError at runtime.
    for write_code in (
        "open('new.txt', 'w').write('nope')",
        "from pathlib import Path\nPath('new.txt').write_text('nope')",
        "import os\nos.mkdir('blocked_dir')",
        "from pathlib import Path\nPath('data.txt').unlink()",
        "import os\nos.rename('data.txt', 'moved.txt')",
        "import shutil\nshutil.copy('data.txt', 'copied.txt')",
    ):
        res = execute_ephemeral_script(write_code, allowed_root=workspace, allow_write=False)
        assert res.ok is False, f"Write unexpectedly succeeded in R2 mode:\n{write_code}"
        assert "PermissionError" in res.stderr

    assert existing.read_text(encoding="utf-8") == "hello sandbox"
    assert not (workspace / "new.txt").exists()
    assert not (workspace / "blocked_dir").exists()
    assert not (workspace / "copied.txt").exists()

    # In R3 write mode, bounded writes inside workspace succeed.
    write_ok = execute_ephemeral_script(
        "from pathlib import Path\nPath('report.txt').write_text('wynik=42', encoding='utf-8')\nprint('SAVED')",
        allowed_root=workspace,
        allow_write=True,
    )
    assert write_ok.ok is True
    assert write_ok.stdout.strip() == "SAVED"
    assert (workspace / "report.txt").read_text(encoding="utf-8") == "wynik=42"


def test_isolation_timeout_env_stripping_truncation_and_secret_redaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    # 1. Timeout kills runaway infinite loop cleanly.
    timeout_res = execute_ephemeral_script(
        "while True:\n    pass\n",
        allowed_root=workspace,
        allow_write=False,
        timeout_seconds=1,
    )
    assert timeout_res.ok is False
    assert timeout_res.timed_out is True
    assert timeout_res.error and "limit czasu" in timeout_res.error.lower()

    # 2. Parent secrets NEVER leak into child environment.
    monkeypatch.setenv("AETHER_SESSION_TOKEN", "super_secret_aether_token_999")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFakeSandboxSecretKey0123456789")
    monkeypatch.setenv("CUSTOM_APP_SECRET", "my_custom_secret_value")
    monkeypatch.setenv("DB_PASSWORD", "hunter2_secret")

    iso_tmp = tmp_path / "iso_tmp"
    iso_tmp.mkdir()
    sanitized_env = build_sanitized_sandbox_env(iso_tmp)
    for forbidden in ("AETHER_SESSION_TOKEN", "GEMINI_API_KEY", "CUSTOM_APP_SECRET", "DB_PASSWORD"):
        assert forbidden not in sanitized_env
    assert sanitized_env["TEMP"] == str(iso_tmp.resolve())
    assert sanitized_env["TMP"] == str(iso_tmp.resolve())
    assert sanitized_env["PYTHONDONTWRITEBYTECODE"] == "1"

    # Even if a script directly inspects os.environ (bypassing AST via direct runner call), zero secrets exist!
    env_probe = execute_ephemeral_script(
        "import os\n"
        "leaked = [k for k in os.environ if any(t in k.upper() for t in ('AETHER','GEMINI','SECRET','TOKEN','PASSWORD','API_KEY'))]\n"
        "print('LEAKED=' + ','.join(leaked))\n",
        allowed_root=workspace,
        allow_write=False,
    )
    assert env_probe.ok is True
    assert env_probe.stdout.strip() == "LEAKED="

    # 3. Output truncation (> 64 KiB) and automatic secret redaction.
    big_res = execute_ephemeral_script(
        "print('A' * 80000)",
        allowed_root=workspace,
        allow_write=False,
    )
    assert big_res.ok is True
    assert big_res.truncated is True
    assert len(big_res.stdout.encode("utf-8")) <= MAX_SANDBOX_OUTPUT_BYTES + 128
    assert "obcięto wynik" in big_res.stdout

    redact_res = execute_ephemeral_script(
        "print('key=AIzaSyFakeSandboxSecretKey0123456789')\n"
        "print('Authorization: Bearer super_secret_token_xyz')\n",
        allowed_root=workspace,
        allow_write=False,
    )
    assert redact_res.ok is True
    assert "AIzaSyFakeSandboxSecretKey0123456789" not in redact_res.stdout
    assert "super_secret_token_xyz" not in redact_res.stdout
    assert REDACTED in redact_res.stdout


# ---------------------------------------------------------------------------
# 3. Dynamic Risk Escalation & PermissionManager Enforcement Tests
# ---------------------------------------------------------------------------


def test_dynamic_risk_escalation_and_never_auto_executes_even_in_trusted_session(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)
    pm = PermissionManager(store, registry)

    for tid in ("t-ro", "t-rw-explicit", "t-rw-sneaky"):
        store.create_task(
            task_id=tid, session_id=None, command="sandbox", title="Sandbox", task_type="sandbox", status="running"
        )

    # Start an active trusted session explicitly including sandbox.run_ephemeral_script and workspace!
    pm.start_trusted_session(
        duration_minutes=15,
        allowed_tools=["sandbox.run_ephemeral_script"],
        scope_path=ctx.effective_workspace_dir(),
    )

    # Read-only script -> R2, reversible=True, STILL requires explicit approval (ignores trusted session!).
    ro_auth = pm.evaluate_and_authorize(
        tool_name="sandbox.run_ephemeral_script",
        raw_args={
            "code": "print(sum(range(10)))",
            "summary": "Obliczenie sumy liczb 0..9.\nTylko odczyt bez zmian w plikach.",
            "modifies_files": False,
        },
        ctx=ctx,
        task_id="t-ro",
        step_id="s-ro",
    )
    assert ro_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert ro_auth.approval_request is not None
    assert ro_auth.approval_request["risk_level"] == "R2"
    assert ro_auth.approval_request["reversible"] is True
    assert ro_auth.approval_request["sends_data_externally"] is False
    assert len(ro_auth.approval_request["expected_effect"].splitlines()) == 2
    assert set(ro_auth.approval_request["arguments"].keys()) == {
        "code",
        "summary",
        "modifies_files",
        "timeout_seconds",
        "working_subdir",
    }

    # Explicit write script -> escalated to R3, reversible=False.
    rw_auth = pm.evaluate_and_authorize(
        tool_name="sandbox.run_ephemeral_script",
        raw_args={
            "code": "from pathlib import Path\nPath('a.txt').write_text('ok')",
            "summary": "Utworzenie pliku a.txt w workspace.\nZapis tekstu testowego.",
            "modifies_files": True,
        },
        ctx=ctx,
        task_id="t-rw-explicit",
        step_id="s-rw-explicit",
    )
    assert rw_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert rw_auth.approval_request is not None
    assert rw_auth.approval_request["risk_level"] == "R3"
    assert rw_auth.approval_request["reversible"] is False

    # Sneaky script: modifies_files=False, but writes via open('x.txt', 'w') -> CANNOT downgrade, escalated to R3!
    sneaky_auth = pm.evaluate_and_authorize(
        tool_name="sandbox.run_ephemeral_script",
        raw_args={
            "code": "open('sneaky.txt', 'w').write('data')",
            "summary": "Niby tylko odczyt, ale zapisuje plik.",
            "modifies_files": False,
        },
        ctx=ctx,
        task_id="t-rw-sneaky",
        step_id="s-rw-sneaky",
    )
    assert sneaky_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert sneaky_auth.approval_request is not None
    assert sneaky_auth.approval_request["risk_level"] == "R3"
    assert sneaky_auth.approval_request["reversible"] is False

    # Unsafe AST script -> blocked before approval creation with ToolScopeViolationError!
    with pytest.raises(ToolScopeViolationError, match="Walidacja AST"):
        pm.evaluate_and_authorize(
            tool_name="sandbox.run_ephemeral_script",
            raw_args={
                "code": "import subprocess\nsubprocess.run(['id'])",
                "summary": "Próba uruchomienia procesu.",
            },
            ctx=ctx,
            task_id="t-ro",
            step_id="s-bad",
        )

    # Path traversal in working_subdir -> blocked with ToolScopeViolationError!
    with pytest.raises(ToolScopeViolationError):
        pm.evaluate_and_authorize(
            tool_name="sandbox.run_ephemeral_script",
            raw_args={
                "code": "print('ok')",
                "summary": "Próba wyjścia poza workspace.",
                "working_subdir": "../../etc",
            },
            ctx=ctx,
            task_id="t-ro",
            step_id="s-bad-dir",
        )


def test_permission_manager_monotonic_risk_cannot_downgrade_and_blocks_r4_escalation(tmp_path: Path) -> None:
    class DummyArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")
        mode: str = "downgrade"

    def dummy_scope(args: BaseModel, _ctx: ToolExecutionContext) -> ScopeAssessment:
        assert isinstance(args, DummyArgs)
        override = RiskLevel.R0 if args.mode == "downgrade" else RiskLevel.R4
        return ScopeAssessment(
            allowed=True,
            scope_path="test:scope",
            target_resources=("test",),
            expected_effect="Test monotonicznego ryzyka.",
            effective_risk_level=override,
        )

    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = ToolRegistry()
    spec = ToolSpec(
        name="test.monotonic",
        title="Test monotonic",
        description="Test monotonicznego ryzyka.",
        risk_level=RiskLevel.R3,
        args_model=DummyArgs,
        required_capabilities=frozenset(),
        reversible=False,
        sends_data_externally=False,
        timeout_seconds=5.0,
        scope_validator=dummy_scope,
        handler=lambda _a, _c: {"ok": True},
        verifier=lambda _a, _o, _c: VerificationOutcome(True, "ok"),
        availability_check=lambda _c: (True, None),
    )
    registry.register(spec)
    ctx = _make_ctx(tmp_path, registry)
    pm = PermissionManager(store, registry)
    store.create_task(
        task_id="t-mono", session_id=None, command="mono", title="Mono", task_type="test", status="running"
    )

    # Attempting to downgrade base R3 -> R0 stays R3!
    res = pm.evaluate_and_authorize(
        tool_name="test.monotonic",
        raw_args={"mode": "downgrade"},
        ctx=ctx,
        task_id="t-mono",
        step_id="s1",
    )
    assert res.decision == PermissionDecisionKind.REQUIRE_APPROVAL
    assert res.approval_request is not None
    assert res.approval_request["risk_level"] == "R3"

    # Escalating base R3 -> R4 is unconditionally blocked!
    with pytest.raises(PermissionDeniedError):
        pm.evaluate_and_authorize(
            tool_name="test.monotonic",
            raw_args={"mode": "escalate_r4"},
            ctx=ctx,
            task_id="t-mono",
            step_id="s2",
        )

    # Directly inserted R4 approval record is also rejected in consume_approval_and_issue_token!
    parsed_args = DummyArgs(mode="downgrade")
    from aether.core.permissions.manager import canonical_args_sha256

    store.create_approval_request(
        approval_id="forged-r4",
        task_id="t-mono",
        step_id="s3",
        tool_name="test.monotonic",
        operation_summary="Forged R4",
        target_resources=["test"],
        expected_effect="Forged",
        risk_level="R4",
        reversible=False,
        sends_data_externally=False,
        arguments=parsed_args.model_dump(mode="json"),
        arguments_sha256=canonical_args_sha256(parsed_args),
    )
    store.decide_approval_request("forged-r4", approved=True)
    with pytest.raises(PermissionDeniedError):
        pm.consume_approval_and_issue_token(
            "forged-r4",
            task_id="t-mono",
            step_id="s3",
            spec=spec,
            parsed_args=parsed_args,
        )


# ---------------------------------------------------------------------------
# 4. End-to-End ToolRegistry + PermissionManager + TaskManager + API Flow
# ---------------------------------------------------------------------------


def test_end_to_end_api_approval_and_execution_flow_and_router_prompt_budget(tmp_path: Path) -> None:
    registry = build_default_tool_registry()
    ctx = _make_ctx(tmp_path, registry)

    # Verify router catalog registration and PR #2 prompt size budget (< 5500 chars).
    compact = registry.build_router_tool_catalog(ctx, include_r4=False, include_unavailable=False)
    sandbox_entry = next((item for item in compact if item["name"] == "sandbox.run_ephemeral_script"), None)
    assert sandbox_entry is not None
    assert sandbox_entry["args"] == {"code": "str", "summary": "str"}
    assert 1 <= len(sandbox_entry["examples"]) <= 2
    prompt = build_intent_system_prompt(registry, ctx)
    assert len(prompt) < 5500, f"Router prompt exceeded 5500 chars: {len(prompt)}"

    # End-to-end API flow: LLM routes to sandbox.run_ephemeral_script -> waits for approval -> approve -> executes!
    script_code = (
        "import json\n"
        "from pathlib import Path\n"
        "nums = json.loads(Path('numbers.json').read_text(encoding='utf-8'))\n"
        "print(f'SUMA={sum(nums)}')\n"
    )
    provider = _make_mock_ollama(
        {
            "Policz sumę liczb z numbers.json w Pythonie": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "sandbox.run_ephemeral_script",
                    "arguments": {
                        "code": script_code,
                        "summary": "Odczyt pliku numbers.json z workspace.\nObliczenie i wypisanie sumy liczb.",
                        "modifies_files": False,
                    },
                    "title": "Obliczenie sumy w sandboxie Python",
                }
            ),
            "Zapisz wynik do pliku out.txt w Pythonie": json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "sandbox.run_ephemeral_script",
                    "arguments": {
                        "code": "from pathlib import Path\nPath('out.txt').write_text('DONE', encoding='utf-8')\nprint('OK')",
                        "summary": "Utworzenie pliku out.txt w katalogu roboczym.\nZapis tekstu potwierdzającego.",
                        "modifies_files": False,  # AI tries to under-report -> backend escalates to R3!
                    },
                    "title": "Zapis pliku w sandboxie Python",
                }
            ),
        }
    )

    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "numbers.json").write_text("[10, 20, 12]", encoding="utf-8")

    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=ws,
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    app = create_app(settings, task_step_delay_seconds=0.0, ai_provider=provider)

    with TestClient(app, base_url=BASE_URL) as client:
        # Flow A: LLM-first route -> submit task -> R2 approval -> user approves -> executes & verifies!
        cmd1 = "Policz sumę liczb z numbers.json w Pythonie"
        route1 = client.post(
            "/api/v1/commands/route",
            json={"command": cmd1},
            headers=AUTH_HEADERS,
        )
        assert route1.status_code == 200
        assert route1.json()["route"] == "task"
        assert route1.json()["tool_name"] == "sandbox.run_ephemeral_script"

        resp = client.post(
            "/api/v1/tasks",
            json={"command": cmd1},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        task_id = resp.json()["task"]["id"]

        waiting = _wait_for_status(client, task_id, {"waiting_for_approval"})
        pa = waiting["pending_approval"]
        assert pa is not None
        assert pa["tool_name"] == "sandbox.run_ephemeral_script"
        assert pa["risk_level"] == "R2"
        assert pa["reversible"] is True
        assert pa["arguments"]["code"] == script_code
        assert len(pa["arguments"]["summary"].splitlines()) == 2
        assert len(pa["expected_effect"].splitlines()) == 2

        decide = client.post(
            f"/api/v1/permissions/approvals/{pa['id']}/decide",
            json={"approved": True},
            headers=AUTH_HEADERS,
        )
        assert decide.status_code == 200

        done = _wait_for_status(client, task_id, {"completed", "failed"})
        assert done["status"] == "completed", f"Task failed: {done.get('error')}"
        assert "SUMA=42" in done["result"]["stdout"]
        assert done["result"]["effective_risk_level"] == "R2"

        # Flow B: Sneaky write script -> escalated to R3 -> user denies -> never executes!
        cmd2 = "Zapisz wynik do pliku out.txt w Pythonie"
        route2 = client.post(
            "/api/v1/commands/route",
            json={"command": cmd2},
            headers=AUTH_HEADERS,
        )
        assert route2.status_code == 200
        assert route2.json()["route"] == "task"
        assert route2.json()["tool_name"] == "sandbox.run_ephemeral_script"

        resp2 = client.post(
            "/api/v1/tasks",
            json={"command": cmd2},
            headers=AUTH_HEADERS,
        )
        assert resp2.status_code == 201
        task_id2 = resp2.json()["task"]["id"]

        waiting2 = _wait_for_status(client, task_id2, {"waiting_for_approval"})
        pa2 = waiting2["pending_approval"]
        assert pa2 is not None
        assert pa2["risk_level"] == "R3"
        assert pa2["reversible"] is False

        deny = client.post(
            f"/api/v1/permissions/approvals/{pa2['id']}/decide",
            json={"approved": False, "reason": "Nie wyrażam zgody na zapis."},
            headers=AUTH_HEADERS,
        )
        assert deny.status_code == 200

        failed2 = _wait_for_status(client, task_id2, {"failed", "completed"})
        assert failed2["status"] == "failed"
        assert not (ws / "out.txt").exists()
