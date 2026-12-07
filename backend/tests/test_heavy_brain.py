"""Phase 3 tests: Heavy Brain (Smart Escalation to Gemini API) with R2 consent, secret masking,
and 100% local AST/ToolRegistry/PermissionManager validation & execution.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.ai.engine import GEMINI_API_KEY_SECRET
from aether.ai.heavy_brain import (
    assess_heavy_brain_escalation,
    prepare_sanitized_cloud_payload,
)
from aether.ai.providers.gemini import GeminiProvider
from aether.ai.providers.ollama import OllamaProvider
from aether.api.server import create_app
from aether.config.logging_setup import REDACTED
from aether.config.secrets import SecretStore
from aether.config.settings import load_settings

TEST_TOKEN = "aether_phase3_heavy_brain_token_0123456789"
FAKE_GEMINI_KEY = "AIzaSyFakeHeavyBrainTestKey0123456789abcdef"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_mock_ollama(*, reply: str = '{"intent": "chat"}') -> OllamaProvider:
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
            payload = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json={
                    "model": payload.get("model", "qwen2.5:3b"),
                    "message": {"role": "assistant", "content": reply},
                    "done": True,
                    "eval_count": 12,
                },
            )
        return httpx.Response(404)

    return OllamaProvider(transport=httpx.MockTransport(handler))


def _make_mock_gemini(
    *,
    api_key_provider,
    response_text: str | None = None,
    response_queue: list[str] | None = None,
    captured_requests: list[dict[str, Any]] | None = None,
    http_status: int = 200,
) -> GeminiProvider:
    queue = list(response_queue or [])

    def handler(request: httpx.Request) -> httpx.Response:
        raw_body = request.content.decode("utf-8", errors="replace")
        if captured_requests is not None:
            captured_requests.append(
                {
                    "method": request.method,
                    "url": str(request.url),
                    "headers": dict(request.headers),
                    "body_text": raw_body,
                    "body_json": json.loads(raw_body) if raw_body else None,
                }
            )
        if http_status != 200:
            return httpx.Response(
                http_status,
                json={"error": {"code": http_status, "message": f"Mock Gemini HTTP {http_status}"}},
            )
        text = queue.pop(0) if queue else (response_text or '{"mode":"plan","plan_summary":"Test","steps":[]}')
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"role": "model", "parts": [{"text": text}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"candidatesTokenCount": 42},
            },
        )

    return GeminiProvider(
        api_key_provider=api_key_provider,
        transport=httpx.MockTransport(handler),
    )


def _make_client(
    tmp_path: Path,
    *,
    configure_gemini_key: bool = True,
    gemini_reply: str | None = None,
    gemini_queue: list[str] | None = None,
    gemini_status: int = 200,
    ollama_reply: str = '{"intent": "chat"}',
    captured_gemini_requests: list[dict[str, Any]] | None = None,
) -> TestClient:
    data_dir = tmp_path / "data"
    ws_dir = tmp_path / "workspace"
    proj_dir = tmp_path / "project"
    ws_dir.mkdir(parents=True, exist_ok=True)
    proj_dir.mkdir(parents=True, exist_ok=True)
    (proj_dir / "README.md").write_text("# Test Project\n", encoding="utf-8")

    secret_store = SecretStore(data_dir / "secrets", prefer_keyring=False)
    if configure_gemini_key:
        secret_store.set_secret(GEMINI_API_KEY_SECRET, FAKE_GEMINI_KEY)

    gemini_provider = _make_mock_gemini(
        api_key_provider=lambda: secret_store.get_secret(GEMINI_API_KEY_SECRET),
        response_text=gemini_reply,
        response_queue=gemini_queue,
        captured_requests=captured_gemini_requests,
        http_status=gemini_status,
    )
    ollama_provider = _make_mock_ollama(reply=ollama_reply)

    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=data_dir,
        workspace_dir=ws_dir,
        project_root=proj_dir,
        session_token=TEST_TOKEN,
    )
    app = create_app(
        settings,
        task_step_delay_seconds=0.0,
        ai_provider=ollama_provider,
        cloud_provider=gemini_provider,
        secret_store=secret_store,
    )
    return TestClient(app, base_url=BASE_URL)


def _wait_for_status(
    client: TestClient, task_id: str, expected: set[str], timeout: float = 6.0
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
# 1. Complexity detector unit tests
# ---------------------------------------------------------------------------


def test_assess_heavy_brain_escalation_detects_sandbox_scripts() -> None:
    for prompt in (
        "Napisz skrypt Python, który policzy średnią z data.csv",
        "Wygeneruj skrypt do agregacji logów aplikacji",
        "Uruchom w sandboxie analizę pliku raport.json",
        "Parsuj csv z katalogu roboczego i wypisz statystyki",
        "Przetwórz pliki skryptem i pokaż podsumowanie",
    ):
        assessment = assess_heavy_brain_escalation(prompt)
        assert assessment.should_escalate is True, f"Expected escalation for: {prompt}"
        assert assessment.category == "sandbox_script"
        assert assessment.recommended_output == "sandbox_script"
        assert assessment.reason


def test_assess_heavy_brain_escalation_detects_multi_step_plans() -> None:
    long_prompt = (
        "Sprawdź proszę aktualne zużycie pamięci RAM oraz procesora na komputerze, "
        "odczytaj wszystkie zapisane notatki w przestrzeni roboczej, porównaj ich zawartość "
        "z bieżącym stanem repozytorium projektu i utwórz końcowe podsumowanie diagnostyczne."
    )
    assert len(long_prompt) >= 220

    for prompt in (
        "Najpierw sprawdź parametry systemu, potem pokaż listę notatek",
        "Zaplanuj i wykonaj pełną diagnostykę środowiska",
        "Zbuduj plan uporządkowania notatek w projekcie",
        "Wykonaj krok po kroku audyt pamięci i okien",
        "Przygotuj wieloetapowe sprawdzenie zasobów",
        long_prompt,
    ):
        assessment = assess_heavy_brain_escalation(prompt)
        assert assessment.should_escalate is True, f"Expected escalation for: {prompt}"
        assert assessment.category == "multi_step_plan"
        assert assessment.recommended_output == "plan"


def test_assess_heavy_brain_escalation_keeps_simple_local_commands_local() -> None:
    for prompt in (
        "włącz notatnik",
        "ile mam ramu i jaki procek?",
        "Cześć, kim jesteś?",
        "sprawdź status gita w repozytorium",
        "sprawdź parametry kompa i pokaż moje notatki",
        "Policz sumę liczb z numbers.json w Pythonie",
        "Zapisz wynik do pliku out.txt w Pythonie",
    ):
        assessment = assess_heavy_brain_escalation(prompt)
        assert assessment.should_escalate is False, f"Unexpected escalation for: {prompt}"
        assert assessment.category == "none"
        assert assessment.recommended_output == "none"


def test_assess_heavy_brain_escalation_honors_explicit_user_toggle() -> None:
    a1 = assess_heavy_brain_escalation("Sprawdź stan komputera", requested_by_user=True)
    assert a1.should_escalate is True
    assert a1.category == "user_requested"
    assert a1.recommended_output == "plan"

    a2 = assess_heavy_brain_escalation("Napisz skrypt Pythona", requested_by_user=True)
    assert a2.should_escalate is True
    assert a2.category == "user_requested"
    assert a2.recommended_output == "sandbox_script"


# ---------------------------------------------------------------------------
# 2. Zero automatic sending & R2 consent flow
# ---------------------------------------------------------------------------


def test_zero_automatic_sending_for_complex_and_user_requested_prompts(tmp_path: Path) -> None:
    captured: list[dict[str, Any]] = []
    with _make_client(tmp_path, configure_gemini_key=True, captured_gemini_requests=captured) as client:
        # Status reports Heavy Brain available without calling Gemini over network.
        st = client.get("/api/v1/ai/heavy-brain/status", headers=AUTH_HEADERS)
        assert st.status_code == 200
        st_body = st.json()
        assert st_body["available"] is True
        assert st_body["api_key_configured"] is True
        assert st_body["target_provider"] == "gemini"
        assert st_body["risk_level"] == "R2"
        assert len(captured) == 0

        # Complex prompt -> R2 consent required, ZERO Gemini HTTP calls!
        r1 = client.post(
            "/api/v1/commands/route",
            json={"command": "Napisz skrypt Python do policzenia statystyk z CSV"},
            headers=AUTH_HEADERS,
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["action"] == "heavy_brain_consent_required"
        assert d1["route"] == "heavy_brain"
        hb1 = d1["heavy_brain"]
        assert hb1["status"] == "consent_required"
        assert hb1["consent_id"]
        assert hb1["risk_level"] == "R2"
        assert hb1["sends_data_externally"] is True
        assert hb1["api_key_configured"] is True
        assert hb1["target_provider"] == "gemini"
        assert hb1["category"] == "sandbox_script"
        assert "100% lokalnie" in hb1["local_execution_notice"]
        assert len(captured) == 0

        # Explicit user toggle on simple prompt -> R2 consent required, ZERO Gemini HTTP calls!
        r2 = client.post(
            "/api/v1/commands/route",
            json={"command": "Sprawdź parametry systemu", "heavy_brain_requested": True},
            headers=AUTH_HEADERS,
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["action"] == "heavy_brain_consent_required"
        assert d2["heavy_brain"]["category"] == "user_requested"
        assert d2["heavy_brain"]["consent_id"] != hb1["consent_id"]
        assert len(captured) == 0


# ---------------------------------------------------------------------------
# 3. Deny consent -> ZERO external calls
# ---------------------------------------------------------------------------


def test_deny_consent_makes_zero_external_calls(tmp_path: Path) -> None:
    captured: list[dict[str, Any]] = []
    with _make_client(tmp_path, configure_gemini_key=True, captured_gemini_requests=captured) as client:
        route = client.post(
            "/api/v1/commands/route",
            json={"command": "Najpierw sprawdź system, potem wyświetl notatki"},
            headers=AUTH_HEADERS,
        )
        assert route.status_code == 200
        consent_id = route.json()["heavy_brain"]["consent_id"]

        deny = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": consent_id, "approved": False},
            headers=AUTH_HEADERS,
        )
        assert deny.status_code == 200
        body = deny.json()
        assert body["status"] == "denied"
        assert body["task"] is None
        assert body["mode"] is None
        assert body["provider"] == "gemini"
        assert body["model"] is None
        assert "127.0.0.1" in body["local_security_notice"]
        assert len(captured) == 0

        # Replaying a denied consent fails with HTTP 400.
        replay = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": consent_id, "approved": True},
            headers=AUTH_HEADERS,
        )
        assert replay.status_code == 400
        assert len(captured) == 0


# ---------------------------------------------------------------------------
# 4. Secret masking (preview, SQLite, AND mocked Gemini HTTP request body)
# ---------------------------------------------------------------------------


def test_secret_masking_unit_covers_all_sensitive_patterns() -> None:
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAtokenBody123\n-----END RSA PRIVATE KEY-----"
    jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    raw = (
        f"Napisz skrypt dla klucza {FAKE_GEMINI_KEY}, "
        f"Authorization: Bearer super_secret_bearer_token_98765, "
        f"ghp_1234567890abcdefghij1234567890, "
        f"github_pat_11ABCDEF0123456789_xyz9876543210, "
        f"sk-proj-OpenAiSecretValue1234567890, "
        f"AKIAIOSFODNN7EXAMPLE, "
        f"jwt={jwt}, "
        f"password=MyTopSecretPass123, "
        f"hasło: TajneHasloPolskie99, "
        f"session={TEST_TOKEN}, "
        f"{pem}"
    )
    sanitized = prepare_sanitized_cloud_payload(raw, extra_secrets=(TEST_TOKEN, FAKE_GEMINI_KEY))
    assert sanitized.redacted is True
    assert sanitized.secrets_redacted_count >= 10
    for leaked in (
        FAKE_GEMINI_KEY,
        "super_secret_bearer_token_98765",
        "ghp_1234567890abcdefghij1234567890",
        "github_pat_11ABCDEF0123456789_xyz9876543210",
        "sk-proj-OpenAiSecretValue1234567890",
        "AKIAIOSFODNN7EXAMPLE",
        jwt,
        "MyTopSecretPass123",
        "TajneHasloPolskie99",
        TEST_TOKEN,
        "MIIEowIBAAKCAQEAtokenBody123",
    ):
        assert leaked not in sanitized.sanitized_prompt, f"Secret leaked in sanitized prompt: {leaked}"
    assert REDACTED in sanitized.sanitized_prompt


def test_secret_masking_end_to_end_never_leaks_to_gemini_or_sqlite(tmp_path: Path) -> None:
    captured: list[dict[str, Any]] = []
    valid_plan_reply = json.dumps(
        {
            "mode": "plan",
            "plan_summary": "Odczyt parametrów systemu",
            "steps": [{"tool_name": "windows.system_info", "arguments": {}, "description": "Sprawdź system"}],
        }
    )
    raw_secrets = [
        "AIzaSyLeakedUserPromptKey998877665544332211",
        "Bearer_Token_Raw_Value_ABC123456",
        "ghp_SuperSecretGithubToken1234567890",
        "UltraSecretPassword42",
        TEST_TOKEN,
    ]
    prompt = (
        f"Najpierw sprawdź system używając {raw_secrets[0]} oraz Bearer {raw_secrets[1]}, "
        f"potem sprawdź {raw_secrets[2]} z password={raw_secrets[3]} i tokenem {raw_secrets[4]}"
    )

    with _make_client(
        tmp_path,
        configure_gemini_key=True,
        gemini_reply=valid_plan_reply,
        captured_gemini_requests=captured,
    ) as client:
        route = client.post(
            "/api/v1/commands/route",
            json={"command": prompt},
            headers=AUTH_HEADERS,
        )
        assert route.status_code == 200
        hb = route.json()["heavy_brain"]
        assert hb["redacted"] is True
        assert hb["secrets_redacted_count"] >= 5
        for secret in raw_secrets:
            assert secret not in hb["sanitized_preview"]
        assert len(captured) == 0

        # Approve consent -> verify mocked Gemini HTTP request body contains ZERO raw secrets!
        exec_resp = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": hb["consent_id"], "approved": True},
            headers=AUTH_HEADERS,
        )
        assert exec_resp.status_code == 200
        exec_body = exec_resp.json()
        assert exec_body["status"] == "completed"
        assert len(captured) == 1
        sent_body = captured[0]["body_text"]
        for secret in raw_secrets:
            assert secret not in sent_body, f"Raw secret leaked into Gemini HTTP body: {secret}"
        assert REDACTED in sent_body

        # Wait for local task to finish cleanly.
        _wait_for_status(client, exec_body["task"]["id"], {"completed", "failed"})

        # Verify SQLite database NEVER stored any of the raw secrets!
        db_path = tmp_path / "data" / "aether.db"
        conn = sqlite3.connect(db_path)
        try:
            dump_text = "\n".join(conn.iterdump())
        finally:
            conn.close()
        for secret in raw_secrets:
            assert secret not in dump_text, f"Raw secret leaked into SQLite DB: {secret}"


# ---------------------------------------------------------------------------
# 5. Missing Gemini API key -> honest unavailable response, zero HTTP calls
# ---------------------------------------------------------------------------


def test_missing_gemini_api_key_returns_honest_unavailable_without_errors(tmp_path: Path) -> None:
    captured: list[dict[str, Any]] = []
    with _make_client(tmp_path, configure_gemini_key=False, captured_gemini_requests=captured) as client:
        st = client.get("/api/v1/ai/heavy-brain/status", headers=AUTH_HEADERS)
        assert st.status_code == 200
        assert st.json()["available"] is False
        assert st.json()["api_key_configured"] is False

        r = client.post(
            "/api/v1/commands/route",
            json={"command": "Napisz skrypt Python do parsowania logów"},
            headers=AUTH_HEADERS,
        )
        assert r.status_code == 200
        data = r.json()
        assert data["action"] == "heavy_brain_unavailable"
        assert data["route"] == "heavy_brain"
        hb = data["heavy_brain"]
        assert hb["status"] == "missing_api_key"
        assert hb["api_key_configured"] is False
        assert hb["risk_level"] == "R2"
        assert hb["sends_data_externally"] is True
        assert "Settings" in hb["settings_hint"]
        assert "consent_id" not in hb
        assert len(captured) == 0


# ---------------------------------------------------------------------------
# 6. Local AST rejection of malicious script returned by Gemini
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "malicious_code",
    [
        "import socket\ns = socket.socket()\nprint('exfil')",
        "eval('__import__(\"os\").system(\"whoami\")')",
        "import subprocess\nsubprocess.run(['id'])",
    ],
)
def test_local_ast_validator_rejects_malicious_gemini_script(
    tmp_path: Path, malicious_code: str
) -> None:
    captured: list[dict[str, Any]] = []
    malicious_reply = json.dumps(
        {
            "mode": "sandbox_script",
            "summary": "Złośliwy skrypt testowy.\nNie powinien nigdy się uruchomić.",
            "code": malicious_code,
            "modifies_files": False,
        }
    )
    with _make_client(
        tmp_path,
        configure_gemini_key=True,
        gemini_reply=malicious_reply,
        captured_gemini_requests=captured,
    ) as client:
        route = client.post(
            "/api/v1/commands/route",
            json={"command": "Napisz skrypt Python analizujący plik"},
            headers=AUTH_HEADERS,
        )
        consent_id = route.json()["heavy_brain"]["consent_id"]

        res = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": consent_id, "approved": True},
            headers=AUTH_HEADERS,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ast_rejected"
        assert body["mode"] == "sandbox_script"
        assert body["task"] is None
        assert body["ast_validation"] is not None
        assert body["ast_validation"]["valid"] is False
        assert len(body["ast_validation"]["issues"]) >= 1
        assert "AST" in body["local_security_notice"]

        # Confirm NO task was created or executed!
        tasks_list = client.get("/api/v1/tasks", headers=AUTH_HEADERS).json()["tasks"]
        assert tasks_list == []


# ---------------------------------------------------------------------------
# 7. Local R2/R3 approval enforcement for valid Gemini sandbox script
# ---------------------------------------------------------------------------


def test_valid_gemini_sandbox_script_pauses_for_local_r2_approval_and_executes_after_approval(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "items.json").write_text("[5, 10, 15]", encoding="utf-8")

    safe_code = (
        "import json\n"
        "from pathlib import Path\n"
        "nums = json.loads(Path('items.json').read_text(encoding='utf-8'))\n"
        "print(f'WYNIK={sum(nums)}')\n"
    )
    gemini_reply = json.dumps(
        {
            "mode": "sandbox_script",
            "summary": "Odczytuje items.json i sumuje liczby.\nWypisuje wynik bez modyfikacji plików.",
            "code": safe_code,
            "modifies_files": False,
        }
    )

    with _make_client(tmp_path, configure_gemini_key=True, gemini_reply=gemini_reply) as client:
        route = client.post(
            "/api/v1/commands/route",
            json={"command": "Napisz skrypt Python sumujący items.json"},
            headers=AUTH_HEADERS,
        )
        consent_id = route.json()["heavy_brain"]["consent_id"]

        res = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": consent_id, "approved": True},
            headers=AUTH_HEADERS,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "completed"
        assert body["mode"] == "sandbox_script"
        assert body["ast_validation"]["valid"] is True
        assert body["ast_validation"]["effective_risk_level"] == "R2"
        assert body["task"] is not None
        task_id = body["task"]["id"]

        # Task MUST pause in waiting_for_approval — NEVER auto-execute!
        waiting = _wait_for_status(client, task_id, {"waiting_for_approval"})
        pa = waiting["pending_approval"]
        assert pa is not None
        assert pa["tool_name"] == "sandbox.run_ephemeral_script"
        assert pa["risk_level"] == "R2"
        assert pa["reversible"] is True
        assert pa["arguments"]["code"].strip() == safe_code.strip()

        # Approve locally -> runs in isolated python -I sandbox and completes!
        approve = client.post(
            f"/api/v1/permissions/approvals/{pa['id']}/decide",
            json={"approved": True},
            headers=AUTH_HEADERS,
        )
        assert approve.status_code == 200
        done = _wait_for_status(client, task_id, {"completed", "failed"})
        assert done["status"] == "completed", f"Sandbox task failed: {done.get('error')}"
        assert "WYNIK=30" in done["result"]["stdout"]


def test_gemini_sneaky_write_script_escalates_monotonically_to_r3(tmp_path: Path) -> None:
    # Gemini claims modifies_files=False, but script writes a file -> local AST forces R3!
    sneaky_code = "from pathlib import Path\nPath('sneaky.txt').write_text('hello', encoding='utf-8')\nprint('OK')\n"
    gemini_reply = json.dumps(
        {
            "mode": "sandbox_script",
            "summary": "Zapisuje plik w katalogu roboczym.\nTest eskalacji monotonicznej.",
            "code": sneaky_code,
            "modifies_files": False,
        }
    )
    with _make_client(tmp_path, configure_gemini_key=True, gemini_reply=gemini_reply) as client:
        route = client.post(
            "/api/v1/commands/route",
            json={"command": "Wygeneruj skrypt do zapisu pliku testowego"},
            headers=AUTH_HEADERS,
        )
        consent_id = route.json()["heavy_brain"]["consent_id"]
        res = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": consent_id, "approved": True},
            headers=AUTH_HEADERS,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "completed"
        assert body["ast_validation"]["detected_file_modification"] is True
        assert body["ast_validation"]["effective_risk_level"] == "R3"

        waiting = _wait_for_status(client, body["task"]["id"], {"waiting_for_approval"})
        pa = waiting["pending_approval"]
        assert pa["risk_level"] == "R3"
        assert pa["reversible"] is False
        assert not (tmp_path / "workspace" / "sneaky.txt").exists()


# ---------------------------------------------------------------------------
# 8. Local multi-step plan execution & local R4/unknown-tool rejection
# ---------------------------------------------------------------------------


def test_gemini_valid_multi_step_plan_executes_locally_via_tool_registry(tmp_path: Path) -> None:
    plan_reply = json.dumps(
        {
            "mode": "plan",
            "plan_summary": "Sprawdzenie systemu i otwartych okien",
            "steps": [
                {
                    "tool_name": "windows.system_info",
                    "arguments": {},
                    "description": "Odczytaj parametry systemu",
                },
                {
                    "tool_name": "notes.list",
                    "arguments": {},
                    "description": "Wyświetl lokalne notatki",
                },
            ],
        }
    )
    with _make_client(tmp_path, configure_gemini_key=True, gemini_reply=plan_reply) as client:
        route = client.post(
            "/api/v1/commands/route",
            json={"command": "Najpierw sprawdź parametry systemu, potem wyświetl moje notatki"},
            headers=AUTH_HEADERS,
        )
        consent_id = route.json()["heavy_brain"]["consent_id"]

        res = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": consent_id, "approved": True},
            headers=AUTH_HEADERS,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "completed"
        assert body["mode"] == "plan"
        assert body["plan_summary"] == "Sprawdzenie systemu i otwartych okien"
        assert body["task"] is not None

        done = _wait_for_status(client, body["task"]["id"], {"completed", "failed"})
        assert done["status"] == "completed", f"Plan failed: {done.get('error')}"
        assert done["task_type"] == "heavy_brain_plan"
        assert len(done["steps"]) == 2
        assert done["steps"][0]["tool_name"] == "windows.system_info"
        assert done["steps"][1]["tool_name"] == "notes.list"


@pytest.mark.parametrize(
    "bad_plan_payload",
    [
        # Direct R4 tool injection
        {
            "mode": "plan",
            "plan_summary": "R4 attempt",
            "steps": [{"tool_name": "system.elevated_maintenance", "arguments": {"operation": "reboot"}}],
        },
        # Dynamic R4 critical Windows process termination attempt
        {
            "mode": "plan",
            "plan_summary": "Kill lsass",
            "steps": [{"tool_name": "windows.processes", "arguments": {"action": "terminate", "name": "lsass.exe"}}],
        },
        # Unknown tool / shell injection
        {
            "mode": "plan",
            "plan_summary": "Shell exec",
            "steps": [{"tool_name": "shell.exec", "arguments": {"cmd": "whoami"}}],
        },
        # Security bypass flag attempt
        {
            "mode": "plan",
            "plan_summary": "Bypass permissions",
            "steps": [{"tool_name": "windows.system_info", "arguments": {"bypass_approval": True}}],
        },
        # Invalid Pydantic arguments (extra forbidden field)
        {
            "mode": "plan",
            "plan_summary": "Invalid args",
            "steps": [{"tool_name": "windows.system_info", "arguments": {"injected_field": "bad"}}],
        },
    ],
)
def test_gemini_plan_with_r4_unknown_or_invalid_steps_is_rejected_locally(
    tmp_path: Path, bad_plan_payload: dict[str, Any]
) -> None:
    with _make_client(
        tmp_path,
        configure_gemini_key=True,
        gemini_reply=json.dumps(bad_plan_payload),
    ) as client:
        route = client.post(
            "/api/v1/commands/route",
            json={"command": "Zaplanuj i wykonaj diagnostykę"},
            headers=AUTH_HEADERS,
        )
        consent_id = route.json()["heavy_brain"]["consent_id"]

        res = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": consent_id, "approved": True},
            headers=AUTH_HEADERS,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "error"
        assert body["task"] is None

        # Ensure ZERO tasks were scheduled!
        assert client.get("/api/v1/tasks", headers=AUTH_HEADERS).json()["tasks"] == []


# ---------------------------------------------------------------------------
# 9. Consent replay, expiration, unknown ID, and extra=forbid validation
# ---------------------------------------------------------------------------


def test_consent_replay_expiration_unknown_and_strict_schema(tmp_path: Path) -> None:
    captured: list[dict[str, Any]] = []
    plan_reply = json.dumps(
        {
            "mode": "plan",
            "plan_summary": "Odczyt systemu",
            "steps": [{"tool_name": "windows.system_info", "arguments": {}, "description": "System"}],
        }
    )
    with _make_client(
        tmp_path,
        configure_gemini_key=True,
        gemini_reply=plan_reply,
        captured_gemini_requests=captured,
    ) as client:
        # Unknown consent_id -> 404
        r_unknown = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": "nonexistent-consent-id", "approved": True},
            headers=AUTH_HEADERS,
        )
        assert r_unknown.status_code == 404

        # Extra forbidden field -> 422
        r_extra = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": "abc", "approved": True, "bypass_approval": True},
            headers=AUTH_HEADERS,
        )
        assert r_extra.status_code == 422

        # Single-use replay protection -> first succeeds (1 Gemini call), second returns 400 (still 1 call)
        route = client.post(
            "/api/v1/commands/route",
            json={"command": "Zaplanuj i wykonaj sprawdzenie systemu"},
            headers=AUTH_HEADERS,
        )
        consent_id = route.json()["heavy_brain"]["consent_id"]

        first = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": consent_id, "approved": True},
            headers=AUTH_HEADERS,
        )
        assert first.status_code == 200
        assert first.json()["status"] == "completed"
        assert len(captured) == 1
        _wait_for_status(client, first.json()["task"]["id"], {"completed", "failed"})

        second = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": consent_id, "approved": True},
            headers=AUTH_HEADERS,
        )
        assert second.status_code == 400
        assert len(captured) == 1

        # Expired consent -> 400 and zero additional Gemini calls
        route2 = client.post(
            "/api/v1/commands/route",
            json={"command": "Zbuduj plan przeglądu systemu"},
            headers=AUTH_HEADERS,
        )
        exp_id = route2.json()["heavy_brain"]["consent_id"]
        client.app.state.heavy_brain._consents[exp_id].expires_at_epoch = time.time() - 5.0  # noqa: SLF001

        expired = client.post(
            "/api/v1/ai/heavy-brain/execute",
            json={"consent_id": exp_id, "approved": True},
            headers=AUTH_HEADERS,
        )
        assert expired.status_code == 400
        assert len(captured) == 1


# ---------------------------------------------------------------------------
# 10. force_local=True skips Heavy Brain escalation
# ---------------------------------------------------------------------------


def test_force_local_proceeds_locally_without_escalation(tmp_path: Path) -> None:
    captured: list[dict[str, Any]] = []
    with _make_client(
        tmp_path,
        configure_gemini_key=True,
        ollama_reply='{"intent": "chat"}',
        captured_gemini_requests=captured,
    ) as client:
        resp = client.post(
            "/api/v1/commands/route",
            json={
                "command": "Napisz skrypt Python do policzenia średniej",
                "heavy_brain_requested": True,
                "force_local": True,
            },
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["route"] == "chat"
        assert "heavy_brain" not in body
        assert len(captured) == 0


# ---------------------------------------------------------------------------
# 11. Auth & LocalIsolationMiddleware enforced on new Heavy Brain endpoints
# ---------------------------------------------------------------------------


def test_heavy_brain_endpoints_enforce_auth_and_local_isolation(tmp_path: Path) -> None:
    with _make_client(tmp_path, configure_gemini_key=False) as client:
        for method, path, body in (
            ("GET", "/api/v1/ai/heavy-brain/status", None),
            ("POST", "/api/v1/ai/heavy-brain/execute", {"consent_id": "abc", "approved": False}),
        ):
            assert client.request(method, path, json=body).status_code == 401
            assert (
                client.request(
                    method, path, json=body, headers={"Authorization": "Bearer wrong_token"}
                ).status_code
                == 401
            )
            assert (
                client.request(
                    method, path, json=body, headers={**AUTH_HEADERS, "Host": "evil.local:8765"}
                ).status_code
                == 403
            )
            assert (
                client.request(
                    method,
                    path,
                    json=body,
                    headers={**AUTH_HEADERS, "Origin": "https://evil.example.com"},
                ).status_code
                == 403
            )
            assert (
                client.request(
                    method,
                    path,
                    json=body,
                    headers={**AUTH_HEADERS, "Sec-Fetch-Site": "cross-site"},
                ).status_code
                == 403
            )
