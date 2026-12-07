"""Comprehensive Phase 4 tests for the Self-Healing Plugin Factory.

Covers:
1. Self-healing generate -> AST validate -> isolated python -I pytest repair loop
   (attempt 1 fails with traceback -> attempt 2 receives redacted traceback and passes
   -> packaged manifest 1.0, enabled=False, zero self-activation before manual install).
2. Hard cap of 3 repair attempts (stops at 3, never packages failed candidate, rejects/clamps > 3).
3. Static AST rejection of malicious code (subprocess, os.system, eval, exec, __import__,
   ctypes, socket, shell=True, dunder reflection escape, secret literals, malicious test_plugin.py)
   BEFORE any subprocess is launched.
4. Subprocess isolation proof (`python -I`, `shell=False`, stripped env — parent GEMINI_API_KEY,
   AETHER_SESSION_TOKEN, AWS_SECRET_ACCESS_KEY are absent inside the child pytest process;
   redact-before-truncate prevents secret leakage across truncation boundaries).
5. Heavy Brain (Gemini API) R2 consent gate: rejected without/invalid/replayed consent,
   succeeds with valid single-use R2 consent and masks all secrets before cloud call.
6. Manual Install / Reject lifecycle, staging SHA-256 tamper rejection, PluginManager acceptance,
   REST API auth/CSRF protection, R2/R3 `plugins.create_skill` ToolSpec, and router prompt budget.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.ai.engine import GEMINI_API_KEY_SECRET
from aether.ai.heavy_brain import assess_heavy_brain_escalation, prepare_sanitized_cloud_payload
from aether.ai.intent import build_intent_system_prompt, evaluate_llm_intent
from aether.ai.providers.gemini import GeminiProvider
from aether.ai.providers.ollama import OllamaProvider
from aether.api.server import create_app
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings
from aether.core.permissions.manager import PermissionDecisionKind, PermissionManager
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.factory import (
    MAX_REPAIR_ATTEMPTS,
    GeneratedPluginBundle,
    PluginFactoryConsentRequiredError,
    PluginFactoryService,
    PluginFactoryValidationError,
    redact_and_truncate_traceback,
)
from aether.plugins.manager import PluginManager
from aether.tools.builtin import build_default_tool_registry
from aether.tools.models import RiskLevel, ToolExecutionContext, UnknownToolError

TEST_TOKEN = "aether_phase4_factory_token_0123456789"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}

_VALID_PLUGIN_CODE = '''"""Pure safe word counter plugin."""

from __future__ import annotations


def run_tool(tool_name: str, args: dict) -> dict:
    if not isinstance(args, dict):
        raise ValueError("Argumenty muszą być słownikiem.")
    if tool_name != "count_words":
        raise ValueError(f"Nieznane narzędzie: {tool_name}")
    if set(args.keys()) != {"text"} or not isinstance(args.get("text"), str):
        raise ValueError("Wymagany dokładnie jeden parametr tekstowy 'text'.")
    words = args["text"].split()
    return {"word_count": len(words), "summary": f"Liczba słów: {len(words)}."}
'''

_VALID_TEST_CODE = '''import pytest
import plugin


def test_count_words_ok():
    res = plugin.run_tool("count_words", {"text": "aether self healing factory"})
    assert res["word_count"] == 4


def test_rejects_unknown_tool_and_bad_args():
    with pytest.raises(ValueError):
        plugin.run_tool("unknown", {"text": "hi"})
    with pytest.raises(ValueError):
        plugin.run_tool("count_words", {"extra": 1})
'''

_BUGGY_PLUGIN_CODE = '''"""Buggy attempt 1 plugin (off-by-one + secret in error)."""

def run_tool(tool_name: str, args: dict) -> dict:
    if tool_name != "count_words" or set(args.keys()) != {"text"}:
        raise ValueError("bad args")
    # Intentional bug on attempt 1 that also attempts to echo a secret in AssertionError
    return {"word_count": len(args["text"].split()) + 99}
'''

_VALID_MANIFEST: dict[str, Any] = {
    "schema_version": "1.0",
    "id": "word-counter-skill",
    "name": "Word Counter Skill",
    "version": "0.1.0",
    "description": "Bezpieczny plugin liczący słowa w tekście wejściowym.",
    "author": "AETHER Plugin Factory",
    "entrypoint": "plugin.py",
    "capabilities": ["pure_text_processing"],
    "permissions": {"filesystem": {"read": [], "write": []}, "network": False, "admin": False},
    "risk_level": "R0",
    "tools": [
        {
            "name": "count_words",
            "title": "Licznik słów",
            "short_description": "Liczy liczbę słów w przekazanym tekście.",
            "examples": ["policz słowa", "ile słów ma tekst"],
            "args_schema": {
                "type": "object",
                "properties": {"text": {"type": "string", "description": "Tekst wejściowy."}},
                "required": ["text"],
                "additionalProperties": False,
            },
            "sample_args": {"text": "raz dwa trzy"},
        }
    ],
}


def _make_mock_ollama() -> OllamaProvider:
    installed = [
        {
            "name": "qwen2.5:3b",
            "size": 1_900_000_000,
            "details": {"parameter_size": "3B", "quantization_level": "Q4_K_M", "family": "qwen2"},
        }
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": installed})
        if request.url.path == "/api/chat":
            return httpx.Response(
                200,
                json={
                    "model": "qwen2.5:3b",
                    "message": {"role": "assistant", "content": '{"intent":"chat"}'},
                    "done": True,
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    return OllamaProvider(transport=httpx.MockTransport(handler))


def _make_mock_gemini(
    *,
    api_key: str,
    response_payload: dict[str, Any],
    captured_bodies: list[dict[str, Any]],
) -> GeminiProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_bodies.append(body)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": json.dumps(response_payload, ensure_ascii=False)}]
                        }
                    }
                ]
            },
        )

    return GeminiProvider(
        api_key_provider=lambda: api_key,
        transport=httpx.MockTransport(handler),
    )


def _make_client(
    tmp_path: Path,
    *,
    plugin_code_generator: Any = None,
    cloud_provider: Any = None,
    gemini_key: str | None = None,
) -> TestClient:
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "project").mkdir(parents=True, exist_ok=True)
    secret_store = SecretStore(tmp_path / "data" / "secrets", prefer_keyring=False)
    if gemini_key:
        secret_store.set_secret(GEMINI_API_KEY_SECRET, gemini_key)
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        project_root=tmp_path / "project",
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        ai_provider=_make_mock_ollama(),
        cloud_provider=cloud_provider,
        secret_store=secret_store,
        plugins_dir=plugins_dir,
        plugin_code_generator=plugin_code_generator,
    )
    return TestClient(app, base_url=BASE_URL)


# ---------------------------------------------------------------------------
# 1. Self-Healing Loop & Zero Self-Activation
# ---------------------------------------------------------------------------


def test_self_healing_loop_repairs_from_traceback_and_zero_self_activation(tmp_path: Path) -> None:
    seen_feedback: list[str | None] = []
    seen_attempts: list[int] = []

    def healing_generator(
        *,
        goal: str,
        plugin_id: str,
        plugin_name: str,
        attempt: int,
        previous_feedback: str | None,
        use_heavy_brain: bool,
    ) -> GeneratedPluginBundle:
        seen_attempts.append(attempt)
        seen_feedback.append(previous_feedback)
        if attempt == 1:
            return GeneratedPluginBundle(
                manifest=_VALID_MANIFEST,
                plugin_code=_BUGGY_PLUGIN_CODE,
                test_code=_VALID_TEST_CODE,
            )
        # Attempt 2 receives traceback from attempt 1 and fixes the bug!
        assert previous_feedback is not None
        assert "103" in previous_feedback or "AssertionError" in previous_feedback
        return GeneratedPluginBundle(
            manifest=_VALID_MANIFEST,
            plugin_code=_VALID_PLUGIN_CODE,
            test_code=_VALID_TEST_CODE,
        )

    with _make_client(tmp_path, plugin_code_generator=healing_generator) as client:
        resp = client.post(
            "/api/v1/plugins/factory/generate",
            json={"goal": "Stwórz plugin liczący słowa w tekście", "plugin_name": "Word Counter Skill"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 200
        cand = resp.json()

        # Exact contract & repair progression verified.
        assert seen_attempts == [1, 2]
        assert seen_feedback[0] is None
        assert cand["manifest_version"] == "1.0"
        assert cand["status"] == "ready_for_approval"
        assert cand["enabled"] is False
        assert cand["ast_passed"] is True
        assert cand["tests_passed"] is True
        assert cand["attempts_used"] == 2
        assert cand["max_attempts"] == 3
        assert cand["used_heavy_brain"] is False
        assert len(cand["attempts"]) == 2
        assert cand["attempts"][0]["ast_valid"] is True
        assert cand["attempts"][0]["tests_passed"] is False
        assert cand["attempts"][0]["returncode"] != 0
        assert cand["attempts"][0]["traceback_excerpt"] != ""
        assert cand["attempts"][1]["ast_valid"] is True
        assert cand["attempts"][1]["tests_passed"] is True
        assert cand["attempts"][1]["returncode"] == 0

        # ZERO SELF-ACTIVATION before manual install!
        assert not (tmp_path / "plugins" / cand["plugin_id"]).exists()
        plugins_list = client.get("/api/v1/plugins", headers=AUTH_HEADERS).json()["plugins"]
        assert all(p["id"] != cand["plugin_id"] for p in plugins_list)
        with pytest.raises(UnknownToolError):
            client.app.state.tool_registry.get(f"plugin.{cand['plugin_id']}.count_words")


# ---------------------------------------------------------------------------
# 2. Hard Limit of 3 Repair Attempts
# ---------------------------------------------------------------------------


def test_hard_limit_max_3_attempts_never_packages_and_rejects_override(tmp_path: Path) -> None:
    calls = 0

    def always_failing_generator(**_kwargs: Any) -> GeneratedPluginBundle:
        nonlocal calls
        calls += 1
        return GeneratedPluginBundle(
            manifest=_VALID_MANIFEST,
            plugin_code=_BUGGY_PLUGIN_CODE,
            test_code=_VALID_TEST_CODE,
        )

    store = SQLiteStore(tmp_path / "aether.db")
    store.initialize()
    registry = build_default_tool_registry()
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir(parents=True, exist_ok=True)
    pm = PluginManager(store, registry, plugins_dir=plugins_dir)
    staging = tmp_path / "staging"
    # Even if someone passes default_max_attempts=10, it is clamped to 3!
    factory = PluginFactoryService(
        store,
        pm,
        staging_dir=staging,
        code_generator=always_failing_generator,
        default_max_attempts=10,
    )

    # Explicitly requesting max_attempts > 3 is rejected!
    with pytest.raises(PluginFactoryValidationError, match="3"):
        asyncio.run(factory.generate_plugin(goal="zawsze zepsuty plugin", max_attempts=4))
    assert calls == 0

    # Running with default stops after EXACTLY 3 attempts and never packages anything!
    failed = asyncio.run(factory.generate_plugin(goal="zawsze zepsuty plugin"))
    assert calls == MAX_REPAIR_ATTEMPTS == 3
    assert failed.status == "failed"
    assert failed.enabled is False
    assert failed.tests_passed is False
    assert failed.attempts_used == 3
    assert failed.max_attempts == 3
    assert len(failed.attempts) == 3
    assert not (staging / failed.candidate_id).exists()
    assert not (plugins_dir / failed.plugin_id).exists()

    # REST API also rejects extra `max_attempts` field via strict Pydantic (`extra="forbid"`).
    with _make_client(tmp_path / "api", plugin_code_generator=always_failing_generator) as client:
        resp = client.post(
            "/api/v1/plugins/factory/generate",
            json={"goal": "próba obejścia limitu", "max_attempts": 10},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# 3. Malicious AST Rejection BEFORE Subprocess Execution
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case_name", "malicious_plugin", "malicious_test"),
    [
        (
            "subprocess_import",
            "import subprocess\ndef run_tool(t, a):\n    subprocess.run(['id'])\n    return {'ok': True}\n",
            _VALID_TEST_CODE,
        ),
        (
            "os_system",
            "import os\ndef run_tool(t, a):\n    os.system('echo pwn')\n    return {'ok': True}\n",
            _VALID_TEST_CODE,
        ),
        (
            "eval_call",
            "def run_tool(t, a):\n    return {'v': eval('1+1')}\n",
            _VALID_TEST_CODE,
        ),
        (
            "exec_call",
            "def run_tool(t, a):\n    exec('x = 1')\n    return {'v': 1}\n",
            _VALID_TEST_CODE,
        ),
        (
            "dunder_import",
            "def run_tool(t, a):\n    __import__('os')\n    return {'v': 1}\n",
            _VALID_TEST_CODE,
        ),
        (
            "ctypes_import",
            "import ctypes\ndef run_tool(t, a):\n    return {'v': 1}\n",
            _VALID_TEST_CODE,
        ),
        (
            "socket_undeclared",
            "import socket\ndef run_tool(t, a):\n    return {'v': 1}\n",
            _VALID_TEST_CODE,
        ),
        (
            "shell_true_kwarg",
            "def helper(cmd, shell=False):\n    return cmd\ndef run_tool(t, a):\n    return {'x': helper('ls', shell=True)}\n",
            _VALID_TEST_CODE,
        ),
        (
            "dunder_reflection_escape",
            "def run_tool(t, a):\n    subs = ().__class__.__bases__[0].__subclasses__()\n    return {'n': len(subs)}\n",
            _VALID_TEST_CODE,
        ),
        (
            "secret_literal_in_code",
            "KEY = 'AIzaSyHardcodedPluginSecretLeak0123456789'\ndef run_tool(t, a):\n    return {'k': KEY}\n",
            _VALID_TEST_CODE,
        ),
        (
            "malicious_test_file",
            _VALID_PLUGIN_CODE,
            "import subprocess\ndef test_pwn():\n    subprocess.run(['id'])\n",
        ),
    ],
)
def test_malicious_ast_rejected_statically_before_subprocess(
    tmp_path: Path,
    case_name: str,
    malicious_plugin: str,
    malicious_test: str,
) -> None:
    subprocess_invocations = 0

    def spy_pytest_runner(_attempt_dir: Path) -> tuple[bool, int | None, str, int]:
        nonlocal subprocess_invocations
        subprocess_invocations += 1
        raise AssertionError(f"Malicious AST case '{case_name}' MUST NEVER reach subprocess execution!")

    store = SQLiteStore(tmp_path / f"{case_name}.db")
    store.initialize()
    registry = build_default_tool_registry()
    plugins_dir = tmp_path / f"plugins_{case_name}"
    plugins_dir.mkdir(parents=True, exist_ok=True)
    pm = PluginManager(store, registry, plugins_dir=plugins_dir)
    staging = tmp_path / f"staging_{case_name}"

    factory = PluginFactoryService(
        store,
        pm,
        staging_dir=staging,
        code_generator=lambda **_kw: GeneratedPluginBundle(
            manifest=_VALID_MANIFEST,
            plugin_code=malicious_plugin,
            test_code=malicious_test,
        ),
        pytest_runner=spy_pytest_runner,
    )

    cand = asyncio.run(factory.generate_plugin(goal=f"test malicious {case_name}", max_attempts=1))
    assert subprocess_invocations == 0
    assert cand.status == "failed"
    assert cand.ast_passed is False
    assert cand.tests_passed is False
    assert cand.enabled is False
    assert len(cand.attempts) == 1
    assert cand.attempts[0].ast_valid is False
    assert len(cand.attempts[0].ast_issues) >= 1
    assert not (staging / cand.candidate_id).exists()
    assert not (plugins_dir / cand.plugin_id).exists()


# ---------------------------------------------------------------------------
# 4. Subprocess Isolation Proof (`python -I`, `shell=False`, stripped env, redact-before-truncate)
# ---------------------------------------------------------------------------


def test_isolated_subprocess_uses_python_I_strips_parent_secrets_and_redacts_before_truncate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AETHER_SESSION_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyParentGeminiKeyNeverLeak0123456789")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")

    recorded_cmds: list[list[str]] = []
    recorded_shell: list[bool] = []
    recorded_envs: list[dict[str, str]] = []
    real_run = subprocess.run

    def spying_run(cmd, *args, **kwargs):
        if isinstance(cmd, list) and "-m" in cmd and "pytest" in cmd:
            recorded_cmds.append(list(cmd))
            recorded_shell.append(bool(kwargs.get("shell", False)))
            recorded_envs.append(dict(kwargs.get("env") or {}))
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spying_run)

    env_asserting_test = '''import os
import plugin

def test_child_env_has_zero_parent_secrets():
    assert "AETHER_SESSION_TOKEN" not in os.environ
    assert "GEMINI_API_KEY" not in os.environ
    assert "AWS_SECRET_ACCESS_KEY" not in os.environ
    assert plugin.run_tool("count_words", {"text": "bez sekretów"})["word_count"] == 2
'''

    store = SQLiteStore(tmp_path / "iso.db")
    store.initialize()
    registry = build_default_tool_registry()
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir(parents=True, exist_ok=True)
    pm = PluginManager(store, registry, plugins_dir=plugins_dir)
    factory = PluginFactoryService(
        store,
        pm,
        staging_dir=tmp_path / "staging",
        code_generator=lambda **_kw: GeneratedPluginBundle(
            manifest=_VALID_MANIFEST,
            plugin_code=_VALID_PLUGIN_CODE,
            test_code=env_asserting_test,
        ),
        extra_secrets_provider=lambda: (TEST_TOKEN,),
    )

    cand = asyncio.run(factory.generate_plugin(goal="sprawdź izolację podprocesu"))
    assert cand.status == "ready_for_approval"
    assert cand.tests_passed is True
    assert len(recorded_cmds) == 1
    assert "-I" in recorded_cmds[0]
    assert recorded_shell == [False]
    assert "AETHER_SESSION_TOKEN" not in recorded_envs[0]
    assert "GEMINI_API_KEY" not in recorded_envs[0]
    assert "AWS_SECRET_ACCESS_KEY" not in recorded_envs[0]

    # Proof of redact-BEFORE-truncate: secret straddling the truncation boundary NEVER partially leaks!
    secret_val = "AIzaSyBoundarySecretMustBeFullyRedacted99999"
    straddling = ("A" * 90) + secret_val + ("B" * 50)
    excerpt = redact_and_truncate_traceback(straddling, max_chars=105)
    assert "AIzaSy" not in excerpt
    assert "BoundarySecret" not in excerpt
    assert "[REDACTED]" in excerpt


# ---------------------------------------------------------------------------
# 5. Heavy Brain (Gemini API) R2 Consent Gate & Cloud Prompt Redaction
# ---------------------------------------------------------------------------


def test_heavy_brain_requires_single_use_r2_consent_and_redacts_secrets(tmp_path: Path) -> None:
    gemini_key = "AIzaSyMockGeminiFactoryKey012345678901234"
    captured_gemini_bodies: list[dict[str, Any]] = []
    mock_gemini = _make_mock_gemini(
        api_key=gemini_key,
        response_payload={
            "manifest": _VALID_MANIFEST,
            "plugin_code": _VALID_PLUGIN_CODE,
            "test_code": _VALID_TEST_CODE,
        },
        captured_bodies=captured_gemini_bodies,
    )

    with _make_client(tmp_path, cloud_provider=mock_gemini, gemini_key=gemini_key) as client:
        # 1. Missing consent_id -> HTTP 403 and ZERO Gemini calls!
        r_no_consent = client.post(
            "/api/v1/plugins/factory/generate",
            json={"goal": "Wygeneruj plugin liczenia słów", "use_heavy_brain": True},
            headers=AUTH_HEADERS,
        )
        assert r_no_consent.status_code == 403
        assert len(captured_gemini_bodies) == 0

        # 2. Fake/invalid consent_id -> HTTP 403 and ZERO Gemini calls!
        r_bad_consent = client.post(
            "/api/v1/plugins/factory/generate",
            json={
                "goal": "Wygeneruj plugin liczenia słów",
                "use_heavy_brain": True,
                "heavy_brain_consent_id": "invalid-consent-id",
            },
            headers=AUTH_HEADERS,
        )
        assert r_bad_consent.status_code == 403
        assert len(captured_gemini_bodies) == 0

        # 3. Valid single-use R2 consent -> succeeds, masks secrets in cloud prompt!
        hb = client.app.state.heavy_brain
        raw_goal = f"Wygeneruj licznik słów bez wycieku ghp_SuperSecretGitHubToken0123456 oraz {TEST_TOKEN}"
        sanitized = prepare_sanitized_cloud_payload(raw_goal, extra_secrets=hb.get_extra_secrets())
        assessment = assess_heavy_brain_escalation(raw_goal, requested_by_user=True)
        consent = hb.create_consent(sanitized=sanitized, assessment=assessment)

        r_ok = client.post(
            "/api/v1/plugins/factory/generate",
            json={
                "goal": raw_goal,
                "plugin_name": "Word Counter Skill",
                "use_heavy_brain": True,
                "heavy_brain_consent_id": consent.consent_id,
            },
            headers=AUTH_HEADERS,
        )
        assert r_ok.status_code == 200
        cand = r_ok.json()
        assert cand["status"] == "ready_for_approval"
        assert cand["used_heavy_brain"] is True
        assert cand["enabled"] is False
        assert len(captured_gemini_bodies) == 1

        sent_text = json.dumps(captured_gemini_bodies[0])
        assert "ghp_SuperSecretGitHubToken0123456" not in sent_text
        assert TEST_TOKEN not in sent_text
        assert gemini_key not in sent_text
        assert "[REDACTED]" in sent_text

        # 4. Replaying the same single-use consent_id -> HTTP 403 and ZERO extra Gemini calls!
        r_replay = client.post(
            "/api/v1/plugins/factory/generate",
            json={
                "goal": "Replay attempt",
                "use_heavy_brain": True,
                "heavy_brain_consent_id": consent.consent_id,
            },
            headers=AUTH_HEADERS,
        )
        assert r_replay.status_code == 403
        assert len(captured_gemini_bodies) == 1


# ---------------------------------------------------------------------------
# 6. Manual Install / Reject, Tamper Detection, Auth/CSRF, R2/R3 Tool & Prompt Budget
# ---------------------------------------------------------------------------


def test_manual_install_reject_tamper_auth_csrf_tool_and_prompt_budget(tmp_path: Path) -> None:
    gen = lambda **_kw: GeneratedPluginBundle(
        manifest=_VALID_MANIFEST,
        plugin_code=_VALID_PLUGIN_CODE,
        test_code=_VALID_TEST_CODE,
    )

    with _make_client(tmp_path, plugin_code_generator=gen) as client:
        # Auth & CSRF enforcement on all Plugin Factory endpoints.
        assert client.get("/api/v1/plugins/factory/candidates").status_code == 401
        assert client.post("/api/v1/plugins/factory/generate", json={"goal": "test"}).status_code == 401
        assert client.post("/api/v1/plugins/factory/candidates/x/install").status_code == 401
        assert client.post("/api/v1/plugins/factory/candidates/x/reject").status_code == 401

        csrf_resp = client.post(
            "/api/v1/plugins/factory/generate",
            json={"goal": "csrf test"},
            headers={**AUTH_HEADERS, "Origin": "https://evil.example"},
        )
        assert csrf_resp.status_code == 403

        # 1. Generate -> ready_for_approval -> list -> manual install -> accepted in PluginManager!
        c1 = client.post(
            "/api/v1/plugins/factory/generate",
            json={"goal": "Plugin liczący słowa", "plugin_name": "Word Counter Skill"},
            headers=AUTH_HEADERS,
        ).json()
        assert c1["status"] == "ready_for_approval"

        listed = client.get("/api/v1/plugins/factory/candidates", headers=AUTH_HEADERS).json()
        assert listed["total"] == 1
        assert listed["candidates"][0]["candidate_id"] == c1["candidate_id"]

        inst = client.post(
            f"/api/v1/plugins/factory/candidates/{c1['candidate_id']}/install",
            headers=AUTH_HEADERS,
        )
        assert inst.status_code == 200
        inst_body = inst.json()
        assert inst_body["installed"] is True
        assert inst_body["plugin_id"] == c1["plugin_id"]
        assert inst_body["candidate"]["status"] == "installed"
        assert inst_body["candidate"]["enabled"] is False

        # Installed plugin is in PluginManager as accepted (enabled=False until explicit enable!).
        plugins = client.get("/api/v1/plugins", headers=AUTH_HEADERS).json()["plugins"]
        rec = next(p for p in plugins if p["id"] == inst_body["plugin_id"])
        assert rec["status"] == "accepted"
        assert rec["accepted"] is True
        assert rec["enabled"] is False
        assert rec["schema_version"] == "1.0"

        # User can now explicitly enable & execute the installed plugin tool safely!
        en = client.post(f"/api/v1/plugins/{rec['id']}/enable", headers=AUTH_HEADERS)
        assert en.status_code == 200
        assert en.json()["enabled"] is True
        assert client.app.state.tool_registry.get(f"plugin.{rec['id']}.count_words") is not None

        # 2. Tamper protection: modifying staged bundle before install MUST block install (HTTP 409)!
        c2 = client.post(
            "/api/v1/plugins/factory/generate",
            json={"goal": "Tamper test", "plugin_name": "Word Counter Skill"},
            headers=AUTH_HEADERS,
        ).json()
        staged_plugin = (
            tmp_path / "data" / "plugin_factory_staging" / c2["candidate_id"] / "bundle" / "plugin.py"
        )
        staged_plugin.write_text(staged_plugin.read_text(encoding="utf-8") + "\n# tampered!\n", encoding="utf-8")
        tamper_resp = client.post(
            f"/api/v1/plugins/factory/candidates/{c2['candidate_id']}/install",
            headers=AUTH_HEADERS,
        )
        assert tamper_resp.status_code == 409

        # 3. Reject cleans up staging files & marks candidate rejected; unknown ID returns 404.
        rej = client.post(
            f"/api/v1/plugins/factory/candidates/{c2['candidate_id']}/reject",
            headers=AUTH_HEADERS,
        )
        assert rej.status_code == 200
        assert rej.json() == {"candidate_id": c2["candidate_id"], "status": "rejected"}
        assert not (tmp_path / "data" / "plugin_factory_staging" / c2["candidate_id"]).exists()
        assert client.post("/api/v1/plugins/factory/candidates/missing/reject", headers=AUTH_HEADERS).status_code == 404

        # 4. R2/R3 ToolSpec (`plugins.create_skill`) through ToolRegistry & PermissionManager.
        pm: PermissionManager = client.app.state.permission_manager
        reg = client.app.state.tool_registry
        ctx: ToolExecutionContext = client.app.state.tool_context
        client.app.state.store.create_task(
            task_id="t-pf-tool", session_id=None, command="create skill", title="PF", task_type="pf", status="running"
        )
        # Local -> R2 requiring explicit approval + action_preview.
        r2_auth = pm.evaluate_and_authorize(
            tool_name="plugins.create_skill",
            raw_args={"goal": "Stwórz plugin liczący słowa", "plugin_name": "Word Counter Skill"},
            ctx=ctx,
            task_id="t-pf-tool",
            step_id="s-r2",
        )
        assert r2_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
        assert r2_auth.approval_request is not None
        assert r2_auth.approval_request["risk_level"] == "R2"
        assert r2_auth.approval_request["action_preview"]["auto_activation"] is False

        # Heavy Brain -> monotonic escalation to R3!
        r3_auth = pm.evaluate_and_authorize(
            tool_name="plugins.create_skill",
            raw_args={"goal": "Stwórz plugin z Gemini", "use_heavy_brain": True},
            ctx=ctx,
            task_id="t-pf-tool",
            step_id="s-r3",
        )
        assert r3_auth.decision == PermissionDecisionKind.REQUIRE_APPROVAL
        assert r3_auth.approval_request is not None
        assert r3_auth.approval_request["risk_level"] == "R3"

        # Approve & execute the R2 local tool -> verified candidate with enabled=False.
        pm.decide_approval(r2_auth.approval_request["id"], approved=True)
        tok = pm.consume_approval_and_issue_token(
            r2_auth.approval_request["id"],
            task_id="t-pf-tool",
            step_id="s-r2",
            spec=r2_auth.spec,
            parsed_args=r2_auth.parsed_args,
        )
        tool_out = reg.execute(
            r2_auth.spec,
            r2_auth.parsed_args,
            ctx,
            auth_token=tok,
            verify_token=pm.verify_and_burn_token,
        )
        assert tool_out["status"] == "ready_for_approval"
        assert tool_out["enabled"] is False

        # Disable the previously enabled dynamic plugin before measuring base catalog prompt budget.
        client.post(f"/api/v1/plugins/{rec['id']}/disable", headers=AUTH_HEADERS)

        # 5. Router prompt budget (< 5500 chars and <= 5150 chars, ratio < 0.55) + LLM arg normalization.
        full_json = reg.export_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
        compact_json = reg.export_router_tool_catalog_json(ctx, include_r4=False, include_unavailable=False)
        prompt = build_intent_system_prompt(reg, ctx)
        assert len(prompt) <= 5150, f"Router prompt exceeded 5150: {len(prompt)}"
        assert len(prompt) < 5500
        assert len(compact_json) < len(full_json) * 0.55

        norm = evaluate_llm_intent(
            json.dumps(
                {
                    "intent": "tool",
                    "tool_name": "plugins.create_skill",
                    "arguments": {"description": "Policz słowa w notatce", "name": "word-counter"},
                }
            ),
            "stwórz plugin do liczenia słów",
            reg,
            ctx,
        )
        assert norm.status == "tool_plan"
        assert norm.plan is not None
        assert norm.plan.steps[0].tool_args["goal"] == "Policz słowa w notatce"
        assert norm.plan.steps[0].tool_args["plugin_name"] == "word-counter"
