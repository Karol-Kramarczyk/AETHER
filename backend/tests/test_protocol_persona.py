"""The "Protocol" manner: prompt in both languages, instant switching, reports of tools and short speech."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aether.ai.prompts.system import DEFAULT_PERSONA_MODE, PERSONA_MODES, build_chat_system_prompt
from aether.ai.protocol import ReportSplitter, refusal, spoken_report, styled_result, tidy, tool_report
from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.core.backup import _SETTINGS
from aether.tools.pc.system import PcSystem

TOKEN = "aether_protocol_test_token_0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
TABLE = "| Proces | RAM |\n|---|---|\n" + "".join(f"| app{number}.exe | {number} MB |\n" for number in range(12))


class Screen(PcSystem):
    def display_off(self) -> bool:
        return True


@pytest.fixture
def client(tmp_path: Path) -> Any:
    settings = load_settings(data_dir=tmp_path / "data", session_token=TOKEN)
    app = create_app(settings, pc_system=Screen(), task_step_delay_seconds=0.0)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers=HEADERS) as made:
        yield made


def test_protocol_is_the_default() -> None:
    assert DEFAULT_PERSONA_MODE == "protocol" and set(PERSONA_MODES) == {"protocol", "concise", "natural"}
    assert build_chat_system_prompt() == build_chat_system_prompt(persona_mode="protocol")


@pytest.mark.parametrize(
    ("language", "phrases"),
    [
        ("pl", ["Przyjęto.", "Wykonano.", "Analiza zakończona.", "Odmowa. Operacja narusza politykę R4.",
                "Wymagana autoryzacja R2.", "Procesor: 11%. Pamięć: 54%. Brak anomalii.", "wykrzykniki", "emotikony",
                "„Oczywiście!”", "„Jasne!”", "„Chętnie pomogę!”", "„Świetne pytanie!”", "„Daj znać, jeśli czegoś potrzebujesz!”"]),
        ("en", ["Acknowledged.", "Executed.", "Analysis complete.", "Denied. Operation violates R4 policy.",
                "R2 authorization required.", "exclamation marks", "emoji"]),
    ],
)  # fmt: skip
def test_the_prompt_has_the_whole_manner_in_both_languages(language: str, phrases: list[str]) -> None:
    prompt = build_chat_system_prompt(language=language)
    assert [phrase for phrase in phrases if phrase not in prompt] == []


def test_every_manner_has_the_same_safety_rules() -> None:
    prompts = {mode: build_chat_system_prompt(persona_mode=mode) for mode in PERSONA_MODES}
    assert len(set(prompts.values())) == 3
    rule = "nigdy nie próbuj omijać wymaganych zgód"
    assert all(rule in prompt for prompt in prompts.values())
    assert "Protokół" not in prompts["natural"] and "Protokół" not in prompts["concise"]


def test_protocol_has_the_last_word_over_personas_and_modes() -> None:
    prompt = build_chat_system_prompt(persona="nauczyciel", chat_mode="roast_code")
    plain = build_chat_system_prompt(persona="nauczyciel", chat_mode="roast_code", persona_mode="natural")
    assert "ma pierwszeństwo przed tonem persony i trybu rozmowy" in prompt and "pierwszeństwo przed tonem" not in plain


def test_the_mode_is_switched_at_once_and_kept_in_sqlite(client: TestClient) -> None:
    engine = client.app.state.ai_engine  # type: ignore[attr-defined]
    assert client.get("/api/v1/ai/status").json()["persona_mode"] == "protocol"
    for mode in ("concise", "natural", "protocol"):
        answer = client.post("/api/v1/ai/config", json={"persona_mode": mode})
        assert answer.status_code == 200 and answer.json()["persona_mode"] == mode
        assert engine.get_persona_mode() == mode
        assert client.app.state.store.get_setting("ai.persona_mode", "") == mode  # type: ignore[attr-defined]
        assert ("Protokół" in engine_prompt(engine)) is (mode == "protocol")
    assert client.post("/api/v1/ai/config", json={"persona_mode": "zart"}).status_code == 422
    client.app.state.store.set_setting("ai.persona_mode", "uszkodzona")  # type: ignore[attr-defined]
    assert engine.get_persona_mode() == "protocol"
    assert _SETTINGS["ai.persona_mode"]("natural") and not _SETTINGS["ai.persona_mode"]("inne")


def engine_prompt(engine: Any) -> str:
    return build_chat_system_prompt(persona_mode=engine.get_persona_mode())


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Oczywiście! Port 3000 jest wolny!", "Port 3000 jest wolny."),
        ("Jasne! Chętnie pomogę! Wykonano 😀", "Wykonano"),
        ("Świetne pytanie! to zależy.", "To zależy."),
        ("Sure! Done!!! Let me know if you need anything else!", "Done."),
        ("Wynik: 4. Daj znać, jeśli czegoś potrzebujesz!", "Wynik: 4."),
        ("Użyj `a != b!` tutaj!", "Użyj `a != b!` tutaj."),
        ("```js\nif (!ok) alert('Hej!');\n```", "```js\nif (!ok) alert('Hej!');\n```"),
        ("Naprawdę?!", "Naprawdę?"),
        ("Oczywiście istnieją wyjątki.", "Oczywiście istnieją wyjątki."),
    ],
)
def test_eager_words_are_removed_and_code_is_not_touched(raw: str, clean: str) -> None:
    assert tidy(raw) == clean


def test_reports_of_tools_start_with_a_status() -> None:
    assert tool_report("Zminimalizowano okno: Spotify!", changed=True) == "Wykonano. Zminimalizowano okno: Spotify."
    assert tool_report("Procesor: 11%.", changed=False) == "Procesor: 11%."
    assert refusal("Zablokowano (R4): proces systemowy.").startswith("Odmowa. Operacja narusza politykę R4.")
    assert refusal("Podaj numer portu.") == "Podaj numer portu."
    assert styled_result({"summary": "Gotowe!", "count": 1}, changed=True) == {"summary": "Wykonano. Gotowe.", "count": 1}
    assert styled_result(None, changed=True) is None


def sentences(text: str) -> int:
    return len(re.findall(r"[.?!](?:\s|$)", text))


@pytest.mark.parametrize("english", [False, True])
def test_long_answers_are_spoken_as_a_short_report(english: bool) -> None:
    lead = "Analysis complete. " if english else "Analiza zakończona. "
    code = "```python\n" + "print('x')\n" * 30 + "```"
    items = "".join(f"- **punkt** {number}\n" for number in range(8))
    for body in (TABLE, code, items, f"{TABLE}\n{items}\n{code}"):
        spoken = spoken_report(f"{lead}\n\n{body}", english=english)
        assert spoken.startswith(lead.strip())
        assert not re.search(r"[|`*#]|---|print|app3", spoken), spoken
        assert len(spoken) < 90 and sentences(spoken) <= 3
        assert ("screen" in spoken) is english and ("ekranie" in spoken) is not english


def test_an_ordinary_answer_is_spoken_whole() -> None:
    text = "Pierwsze zdanie. Drugie zdanie. Trzecie zdanie."
    assert spoken_report(text, english=False) == text


def test_streamed_speech_gives_the_same_report() -> None:
    text = f"Analiza zakończona. Wynik poniżej.\n\n{TABLE}\nKoniec tabeli i dalsze uwagi."
    whole = spoken_report(text, english=False)
    for size in (1, 3, 17):
        splitter = ReportSplitter(english=False)
        parts = [part for at in range(0, len(text), size) for part in splitter.push(text[at : at + size])]
        assert " ".join([*parts, *splitter.flush()]) == whole


def test_only_answers_are_shortened_by_the_speech_endpoint(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    spoken: list[str] = []
    engine = client.app.state.voice_engine  # type: ignore[attr-defined]
    monkeypatch.setattr(engine, "speak", lambda text, **_kwargs: spoken.append(text) or {"text": text})
    text = f"Analiza zakończona.\n\n{TABLE}"
    client.post("/api/v1/voice/speak", json={"text": text, "reply": True})
    client.post("/api/v1/voice/speak", json={"text": text})
    client.post("/api/v1/ai/config", json={"persona_mode": "natural"})
    client.post("/api/v1/voice/speak", json={"text": text, "reply": True})
    assert spoken[0] == "Analiza zakończona. Pozycje: 12. Szczegóły na ekranie."
    assert spoken[1:] == [text, text]


def run(client: TestClient, command: str) -> dict[str, Any]:
    task = client.post("/api/v1/tasks", json={"command": command}).json()["task"]
    deadline = time.monotonic() + 8
    while task["status"] not in {"completed", "failed", "cancelled"} and time.monotonic() < deadline:
        time.sleep(0.02)
        task = client.app.state.task_manager.get_task(task["id"])  # type: ignore[attr-defined]
    return task


def test_task_reports_follow_the_mode(client: TestClient) -> None:
    formal = run(client, "wyłącz ekran")
    client.post("/api/v1/ai/config", json={"persona_mode": "natural"})
    natural = run(client, "turn off the screen")
    assert formal["status"] == natural["status"] == "completed", (formal, natural)
    assert formal["result"]["summary"] == "Wykonano. Ekrany wygaszone. Ruch myszy je włączy."
    assert natural["result"]["summary"] == "Ekrany wygaszone. Ruch myszy je włączy."


def test_a_hard_stop_is_reported_in_the_same_manner(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    row = {"port": 445, "process": "System", "pid": 4, "addresses": "0.0.0.0", "protected": "proces systemowy"}
    monkeypatch.setattr("aether.plugins.host.dev_ports.list_ports", lambda port=None: {"ports": [row]})
    refused = run(client, "zwolnij port 445")
    assert refused["status"] == "failed"
    assert refused["error"].startswith("Odmowa. Operacja narusza politykę R4."), refused["error"]
