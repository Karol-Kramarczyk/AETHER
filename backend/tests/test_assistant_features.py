"""Own files, OCR to the clipboard, voice notes, notifications, window rules, statistics, search and backups."""

from __future__ import annotations

import base64
import io
import json
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from aether.ai.providers.base import GenerateResult
from aether.api.server import create_app
from aether.computer.backend import Window
from aether.config.settings import load_settings
from aether.core.knowledge import HIDDEN_LINE, KnowledgeBase, KnowledgeError, chunk_lines
from aether.core.window_context import WindowContext
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.models import PluginTestReport
from aether.vision.capture import ScreenCaptureResult
from aether.voice.controller import VoiceEngine
from aether.voice.models import STTResult, VoiceEngineCapability
from test_builtin_plugins import ROOT, Hub
from test_computer_control import CODE, HEADERS, KEEPASS, NOTEPAD, TOKEN, FakeDesktop

SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


class Gemini:
    """Remembers what would be sent."""

    def __init__(self) -> None:
        self.sent: list[Any] = []

    async def generate(self, messages: Any, *, model: str, options: Any = None) -> GenerateResult:
        self.sent.append(messages)
        return GenerateResult(model=model, content="Odpowiedź [plan.md:3]", done=True, eval_count=1)

    async def close(self) -> None: ...


class Microphone:
    device_available = True
    active = False
    released = True

    def set_consumer(self, consumer: Any) -> None:
        self.push = consumer

    def availability_reason(self) -> None:
        return None

    def start(self) -> bool:
        self.active, self.released = True, False
        return True

    def stop(self) -> None:
        self.active = False

    def release(self) -> None:
        self.active, self.released = False, True


class Speech:
    name = "test"
    text = "kup filament jutro"

    def __init__(self) -> None:
        self.heard: list[bytes] = []

    def capability(self) -> VoiceEngineCapability:
        return VoiceEngineCapability(name="test", available=True, reason=None)

    def transcribe(self, audio: bytes, **_options: Any) -> STTResult:
        self.heard.append(audio)
        return STTResult(transcript=self.text, language="pl", confidence=1.0, engine="test")


class Local:
    """A tiny Ollama."""

    running = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1" and request.url.port == 11434
        if not self.running:
            raise httpx.ConnectError("brak")
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "duzy", "size": 9}, {"name": "maly", "size": 1}, {"name": "nomic-embed", "size": 0}]})
        return httpx.Response(200, json={"message": {"content": f"lokalnie: {json.loads(request.content)['messages'][-1]['content']}"}})


class Home(Hub):
    gemini: Gemini
    microphone: Microphone
    speech: Speech
    local: Local

    def call(self, method: str, path: str, expected: int = 200, **json_body: Any) -> dict[str, Any]:
        options = {"json": json_body} if json_body else {}
        response = self.client.request(method, f"/api/v1{path}", headers=HEADERS, **options)
        assert response.status_code == expected, response.text
        return response.json()

    def database(self) -> bytes:
        folder = self.app.state.settings.db_path.parent
        return b"".join(path.read_bytes() for path in folder.rglob("*") if path.is_file())


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Home]:
    monkeypatch.setattr(
        "aether.plugins.manager.run_isolated_tests",
        lambda _dir, _manifest, sha: PluginTestReport(passed=True, ran_at="", sha256=sha, duration_ms=0),
    )
    monkeypatch.setattr("aether.core.window_context.POLL_SECONDS", 3600)
    monkeypatch.setattr("aether.api.assistant.now_playing", lambda: {"available": True, "title": "Utwór", "artist": "Ktoś", "playing": True})
    settings = load_settings(data_dir=tmp_path / "data", workspace_dir=tmp_path / "ws", session_token=TOKEN)
    store = SQLiteStore(settings.db_path)
    store.initialize()
    microphone, speech, gemini, local = Microphone(), Speech(), Gemini(), Local()
    app = create_app(
        settings,
        computer_backend=FakeDesktop(),
        ai_provider=gemini,
        plugins_dir=ROOT / "plugins",
        voice_engine=VoiceEngine(store, audio_input=microphone, stt_engine=speech),
        local_model_transport=httpx.MockTransport(local),
        task_step_delay_seconds=0.0,
    )
    monkeypatch.setattr(app.state.ai_engine, "is_api_key_configured", lambda: True)
    with TestClient(app, base_url="http://127.0.0.1:8765") as http:
        rig = Home(http, app.state.tool_context.computer.backend, app)
        rig.gemini, rig.microphone, rig.speech, rig.local = gemini, microphone, speech, local
        yield rig


@pytest.fixture
def docs(tmp_path: Path) -> Path:
    folder = tmp_path / "Dokumenty"
    (folder / "node_modules").mkdir(parents=True)
    (folder / ".ssh").mkdir()
    for name, text in {
        "plan.md": f"# Plan\n\nDrukarka stoi w garażu przy oknie.\ntoken={SECRET}\n", "main.py": "def uruchom():\n    return 'serwer'\n",
        "hasła.txt": "drukarka hasło", ".env": "DRUKARKA=1", "klucz.md": "-----BEGIN RSA PRIVATE KEY-----\ndrukarka",
        "zdjecie.png": "drukarka", ".ssh/config.txt": "drukarka", "node_modules/paczka.ts": "drukarka",
    }.items():  # fmt: skip
        (folder / name).write_text(text, encoding="utf-8")
    return folder


# -- own files -----------------------------------------------------------------------------------


@pytest.fixture
def base(tmp_path: Path) -> KnowledgeBase:
    store = SQLiteStore(tmp_path / "kb.db")
    store.initialize()
    return KnowledgeBase(store)


def test_index_skips_secret_files_and_masks_secret_lines(base: KnowledgeBase, docs: Path) -> None:
    base.set_folders([str(docs)])
    status = base.refresh()
    assert status["error"] is None and status["folders"][0]["files"] == 3  # plan.md, main.py and an empty klucz.md
    found = base.search("gdzie jest drukarka?")
    assert [item["label"] for item in found] == ["plan.md:3"]
    assert HIDDEN_LINE in found[0]["text"] and SECRET not in found[0]["text"]
    assert base.search("drukarki")[0]["label"] == "plan.md:3", "other endings of the word match too"
    assert base.search("uruchom serwer")[0]["path"].endswith("main.py")
    assert SECRET.encode() not in base._store.db_path.read_bytes()
    assert base.search("") == [] and base.search('" OR *') == []


def test_index_follows_changes_and_removed_folders(base: KnowledgeBase, docs: Path) -> None:
    base.set_folders([str(docs)])
    base.refresh()
    plan = docs / "plan.md"
    plan.write_text("Drukarka jest teraz w piwnicy.", encoding="utf-8")
    os.utime(plan, ns=(1, 1))
    assert "piwnicy" in base.search("drukarka")[0]["text"], "a changed file is read again before it is shown"
    (docs / "nowy.txt").write_text("rower w komórce", encoding="utf-8")
    assert base.search("rower") == []
    base.refresh()
    assert base.search("rower")[0]["label"] == "nowy.txt:1"
    plan.unlink()
    assert base.search("drukarka") == []
    base.set_folders([])
    assert base.search("rower") == [] and base.status()["files"] == 0


def test_forbidden_folders(base: KnowledgeBase, docs: Path) -> None:
    for folder in (os.environ.get("SystemRoot", "C:/Windows"), str(docs / ".ssh"), str(Path.home()), Path.home().anchor, "dokumenty",
                   os.environ.get("APPDATA", "C:/Users/Test/AppData/Roaming"), r"\\serwer\pliki"):  # fmt: skip
        with pytest.raises(KnowledgeError):
            base.set_folders([folder])
    assert base.folders() == []


def test_long_lines_are_cut_but_a_key_is_judged_whole() -> None:
    chunks = chunk_lines("\n".join(f"wiersz {n}" for n in range(100)) + "\n" + "x " * 2000 + SECRET)
    assert chunks[0][0] == 1 and chunks[1][0] == 41
    assert SECRET[:12] not in json.dumps(chunks)


def test_question_sends_only_approved_fragments(home: Home, docs: Path) -> None:
    home.call("PUT", "/knowledge/folders", folders=[str(docs)])
    home.app.state.knowledge._thread.join(10)
    task = home.call("POST", "/knowledge/ask", 201, question="Gdzie stoi drukarka?")["task"]
    approval = home.decide()
    assert approval["risk_level"] == "R2" and "plan.md:3" in approval["expected_effect"] and not home.gemini.sent
    done = home.wait(task["id"], "completed", "failed")
    assert "plan.md:3" in done["result"]["content"] and done["result"]["sources"][0]["line"] == 3
    sent = "".join(message.content for message in home.gemini.sent[0])
    assert "garażu" in sent and SECRET not in sent and HIDDEN_LINE in sent

    task = home.call("POST", "/knowledge/ask", 201, question="drukarka")["task"]
    home.decide(False)
    home.wait(task["id"], "cancelled", "failed")
    assert len(home.gemini.sent) == 1
    assert "nic na ten temat" in home.call("POST", "/knowledge/ask", 422, question="kosmonauta")["detail"]
    home.call("PUT", "/knowledge/folders", 422, folders=[str(home.app.state.settings.data_dir)])


def test_notes_join_the_search_only_while_their_plugin_is_on(home: Home) -> None:
    home.app.state.host_services.notes.save("Rower oddać do serwisu")
    assert home.call("GET", "/knowledge/search?q=rower")["fragments"] == []
    home.enable("notes-quickpad")
    assert home.call("GET", "/knowledge/search?q=rower")["fragments"][0]["kind"] == "note"


# -- dropped images and code ---------------------------------------------------------------------


def picture_bytes(kind: str = "PNG") -> str:
    image_module = pytest.importorskip("PIL.Image")
    output = io.BytesIO()
    exif = image_module.Exif()
    exif[0x010F] = "TajnyAparat"
    image_module.new("RGB", (40, 30), "white").save(output, kind, exif=exif)
    return base64.b64encode(output.getvalue()).decode()


def test_image_is_read_locally_and_sent_only_with_consent(home: Home, monkeypatch: pytest.MonkeyPatch) -> None:
    text = ["Faktura 12"]
    monkeypatch.setattr(
        home.app.state.vision_service, "read_text",
        lambda _image: {"available": True, "reason": None, "raw_text": text[0], "text": text[0]},
    )  # fmt: skip
    image = home.call("POST", "/documents/extract", filename="zrzut.webp", content_base64=picture_bytes("WEBP"))
    assert (image["kind"], image["width"]) == ("image", 40)
    path = f"/documents/{image['document_id']}"
    assert home.call("POST", f"{path}/ocr")["text"] == "Faktura 12"
    home.call("POST", f"{path}/ask", 403, action="explain")
    assert not home.gemini.sent
    home.call("POST", f"{path}/ask", action="explain", consent_cloud=True)
    sent = home.gemini.sent[0][-1].images[0][1]
    assert sent.startswith(b"\x89PNG") and b"TajnyAparat" not in sent
    text[0] = f"klucz {SECRET}"
    assert "nie wyślę" in home.call("POST", f"{path}/ask", 403, action="explain", consent_cloud=True)["detail"]
    assert len(home.gemini.sent) == 1
    home.call("POST", "/documents/extract", 422, filename="x.png", content_base64=base64.b64encode(b"to nie obraz").decode())


def test_code_has_its_own_actions(home: Home) -> None:
    code = base64.b64encode(f"let a = 1; // token={SECRET}".encode()).decode()
    file = home.call("POST", "/documents/extract", filename="app.ts", content_base64=code)
    assert file["kind"] == "code" and file["secrets_masked"]
    for action in ("explain", "find_bugs", "simplify", "summarize"):
        home.call("POST", f"/documents/{file['document_id']}/ask", action=action, consent_cloud=True)
    assert SECRET not in str(home.gemini.sent) and len(home.gemini.sent) == 4


# -- /ocr ----------------------------------------------------------------------------------------


def test_ocr_goes_straight_to_the_clipboard_and_stays_offline(home: Home, monkeypatch: pytest.MonkeyPatch) -> None:
    picker = home.app.state.region_picker
    monkeypatch.setattr(picker, "_choose", lambda: (100, 100, 200, 200))
    picker._capture = lambda _rect: base64.b64decode(picture_bytes())
    seen: list[dict[str, Any]] = []

    def analyze(**options: Any) -> dict[str, Any]:
        seen.append(options)
        assert isinstance(picker.picture(options["target"].removeprefix("region:")), ScreenCaptureResult)
        return {"ocr_text": "Tekst z ekranu"}

    monkeypatch.setattr(home.app.state.vision_service, "analyze_sync_for_tool", analyze)
    assert home.call("POST", "/vision/region/clipboard") == {"cancelled": False, "text": "Tekst z ekranu", "copied": True}
    assert home.desktop.board.text == "Tekst z ekranu" and seen[0]["mode"] == "ocr_only"
    assert not home.gemini.sent and picker._held == {}

    home.desktop.open = [KEEPASS]
    monkeypatch.setattr(picker, "_choose", lambda: (0, 0, 1000, 1000))
    assert "R4" in home.call("POST", "/vision/region/clipboard", 403)["detail"]
    assert home.desktop.board.text == "Tekst z ekranu"
    assert "R4" in home.call("GET", "/notifications")["items"][0]["text"]
    monkeypatch.setattr(picker, "_choose", lambda: None)
    assert home.call("POST", "/vision/region/clipboard")["cancelled"] is True


# -- voice note ----------------------------------------------------------------------------------


def until(check: Any, seconds: float = 5) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_voice_note_is_transcribed_from_memory(home: Home, tmp_path: Path) -> None:
    assert home.call("POST", "/voice/note/start")["state"] == "recording" and home.microphone.active
    home.call("POST", "/voice/note/start", 409)
    home.microphone.push(b"\x01\x00" * 16000)
    assert home.call("GET", "/voice/note")["seconds"] == 1.0
    home.call("POST", "/voice/note/stop")
    until(lambda: home.call("GET", "/voice/note")["state"] == "ready")
    assert home.call("GET", "/voice/note")["text"] == "kup filament jutro"
    assert home.speech.heard[0].startswith(b"RIFF") and home.microphone.released
    assert not [path for path in tmp_path.rglob("*") if path.suffix.lower() in {".wav", ".mp3", ".pcm", ".raw"}]
    assert "kup filament".encode() not in home.database()
    assert home.call("GET", "/voice/status")["last_transcript"] is None, "a note must never run as a command"
    assert home.call("DELETE", "/voice/note")["text"] == ""


def test_voice_note_ends_after_a_minute_and_kill_switch_drops_it(home: Home) -> None:
    home.call("POST", "/voice/note/start")
    for _ in range(62):
        home.microphone.push(b"\x01\x00" * 16000)
    until(lambda: home.call("GET", "/voice/note")["state"] == "ready")
    assert len(home.speech.heard[0]) <= 60 * 32000 + 100
    home.call("POST", "/voice/note/start")
    home.microphone.push(b"\x01\x00" * 16000)
    home.call("POST", "/system/kill-switch")
    assert home.call("GET", "/voice/note")["state"] == "idle" and home.microphone.released
    assert len(home.speech.heard) == 1


# -- notifications, Do Not Disturb, window rules, focus guard ------------------------------------

GAME = Window(20, "Gra", "game.exe", rect=(0, 0, 1920, 1080))


def look(home: Home, window: Window | None) -> dict[str, Any]:
    home.desktop.active = window
    home.app.state.window_context.poll()
    return home.call("GET", "/reminders")["dnd"]


def test_rules_follow_the_active_window(home: Home) -> None:
    rules = [
        {"process": "code", "title": "", "fullscreen": False, "dnd": False, "response_style": "short"},
        {"process": "", "title": "", "fullscreen": True, "dnd": True, "response_style": None},
        {"process": "", "title": "keepass", "fullscreen": False, "dnd": True, "response_style": None},
    ]
    assert home.call("PUT", "/context-rules", rules=rules)["rules"][0]["process"] == "code.exe"
    home.app.state.ai_engine.update_config(response_style="detailed")
    assert look(home, NOTEPAD) == {"active": False, "manual": False, "rule": None, "auto_fullscreen": False}
    assert look(home, GAME) == {"active": True, "manual": False, "rule": "pełny ekran", "auto_fullscreen": True}
    assert not look(home, CODE)["active"] and home.app.state.ai_engine.style_override() == "short"
    assert home.app.state.ai_engine.get_response_style() == "detailed", "the saved style stays"
    assert not look(home, KEEPASS)["active"], "a sensitive window never takes part in rules"
    assert home.app.state.ai_engine.style_override() is None
    assert home.call("PUT", "/notifications/dnd", enabled=True)["manual"] is True
    for wrong in ({"process": "", "title": "", "fullscreen": False, "dnd": True}, {"process": "a", "dnd": False}):
        home.call("PUT", "/context-rules", 422, rules=[wrong])


def test_titles_of_windows_are_not_stored(home: Home) -> None:
    home.call("PUT", "/context-rules", rules=[{"process": "", "title": "raport", "dnd": True}])
    look(home, Window(30, "Raport tajny-tytul-okna", "word.exe", rect=(0, 0, 10, 10)))
    assert home.app.state.window_context.quiet()
    assert b"tajny-tytul-okna" not in home.database()


def test_quiet_mode_mutes_the_voice_but_keeps_the_entry(home: Home, monkeypatch: pytest.MonkeyPatch) -> None:
    spoken: list[str] = []
    monkeypatch.setattr(home.app.state.voice_engine, "speak", lambda text, **_options: spoken.append(text))
    due = {"id": "1", "kind": "reminder", "text": f"zadzwonić, token={SECRET}", "late": False}
    home.app.state.reminder_service.on_due(due)
    assert len(spoken) == 1
    home.call("PUT", "/notifications/dnd", enabled=True)
    home.app.state.reminder_service.on_due(due | {"text": "wyjść z psem"})
    listed = home.call("GET", "/notifications")
    assert len(spoken) == 1 and [item["kind"] for item in listed["items"]] == ["timer", "timer"] and listed["unread"] == 2
    assert SECRET not in json.dumps(listed)
    # A cloud voice that failed is reported once, not for every sentence.
    for _ in range(3):
        home.app.state.voice_engine.tts_engine.on_fallback("Czyta głos lokalny.")
    assert [item["kind"] for item in home.call("GET", "/notifications")["items"]].count("voice") == 1
    assert home.call("POST", "/notifications/read")["unread"] == 0
    assert home.call("DELETE", "/notifications")["items"] == []


def test_focus_guard_only_reminds(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "a.db")
    store.initialize()
    desktop, label, now, told = FakeDesktop(), ["raport"], [0.0], []
    context = WindowContext(
        store, desktop, focus_label=lambda: label[0], distractors=lambda: ["steam.exe", "YouTube"], notify=told.append,
        clock=lambda: now[0],
    )  # fmt: skip

    def at(second: float, window: Window) -> int:
        now[0], desktop.active = second, window
        context.poll()
        return len(told)

    video = Window(8, "Koty - YouTube - Chrome", "chrome.exe", rect=(0, 0, 10, 10))
    assert at(0, NOTEPAD) == 0 and at(2, video) == 0 and at(4, NOTEPAD) == 0 and at(6, video) == 0
    assert at(13, video) == 1 and at(60, video) == 1, "one reminder, then a pause"
    assert at(140, video) == 2 and "raport" in context.alerts()[0]["text"]
    assert desktop.log == [], "nothing is closed or clicked"
    context.dismiss(context.alerts()[0]["id"])
    assert context.alerts() == []
    label[0] = None
    assert at(400, video) == 2


# -- widget and media ----------------------------------------------------------------------------


def test_widget_and_media_keys(home: Home) -> None:
    widget = home.call("GET", "/system/widget")
    assert widget["media"]["title"] == "Utwór" and 0 <= widget["ram_percent"] <= 100
    home.call("POST", "/system/media", action="next")
    assert any(event[0] == "key" for event in home.desktop.log)
    home.call("POST", "/system/media", 422, action="format")


def test_missing_winrt_is_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from aether.core import media_info

    monkeypatch.setattr(media_info, "installed", lambda: False)
    assert media_info.now_playing() == {"available": False, "title": None, "artist": None, "playing": None}
    monkeypatch.setattr(media_info, "installed", lambda: True)

    async def broken() -> dict[str, Any]:
        raise OSError("brak sesji")

    monkeypatch.setattr(media_info, "_read", broken)
    assert media_info.now_playing()["available"] is False


# -- comparison with a local model, search, statistics -------------------------------------------


def test_comparison_uses_only_the_local_model(home: Home) -> None:
    assert home.call("GET", "/ai/local")["models"] == ["maly", "duzy"]
    result = home.call("POST", "/ai/local/compare", question="co to jest RAG?")
    assert result["model"] == "maly" and result["answer"] == "lokalnie: co to jest RAG?" and not home.gemini.sent
    home.call("POST", "/ai/local/compare", 409, question="x", model="nieznany")
    home.local.running = False
    assert home.call("GET", "/ai/local")["models"] == []
    home.call("POST", "/ai/local/compare", 409, question="x")


def test_deep_search_looks_everywhere_that_is_switched_on(home: Home, docs: Path) -> None:
    home.call("PUT", "/knowledge/folders", folders=[str(docs)])
    home.app.state.knowledge._thread.join(10)
    store = home.app.state.store
    store.ensure_conversation("rozmowa-1", "O drukarce")
    store.add_message(message_id="m1", conversation_id="rozmowa-1", role="user", content="Jaka drukarka 3D jest dobra?")
    host = home.app.state.host_services
    host.notes.save("Drukarka: wymienić dyszę")
    host.cards.save("3D", "Drukarka FDM", "Topi filament")

    def kinds() -> list[str]:
        return [item["kind"] for item in home.call("GET", "/search?q=drukarka")["results"]]

    assert kinds() == ["conversation", "document"]
    home.enable("notes-quickpad", "flashcard-deck")
    assert kinds() == ["conversation", "note", "flashcard", "document"]
    assert home.call("GET", "/search?q=%25%25")["results"] == [] and home.call("GET", "/search?q=x")["results"] == []


def test_statistics_keep_numbers_and_names_only(home: Home) -> None:
    usage = home.app.state.usage_stats
    usage.gemini_request()
    usage.gemini_tokens(100, 20)
    home.enable("text-dev-toolkit")
    home.run("text-dev-toolkit", "format_json", text='{"tajna_tresc": 1}')
    home.run("text-dev-toolkit", "sha256", text="tajna_tresc")
    report = home.call("GET", "/system/usage-stats")
    assert len(report["days"]) == 14 and report["days"][-1] == {
        "day": report["days"][-1]["day"], "requests": 1, "tokens": 120, "focus_minutes": 0
    }  # fmt: skip
    assert report["top"][0]["uses"] == 2 and report["top"][0]["name"] == "plugin.text-dev-toolkit"
    assert b"tajna_tresc" not in home.database()


# -- settings, categories, backups ---------------------------------------------------------------


def test_accent_widget_and_private_clipboard_log(home: Home) -> None:
    settings = home.call("GET", "/system/desktop-settings")
    assert (settings["accent"], settings["orb_widget_enabled"], settings["clipboard_private_log"]) == ("theme", False, False)
    for accent in ("ice", "emerald", "graphite", "violet", "theme"):
        assert home.call("POST", "/system/desktop-settings", accent=accent)["accent"] == accent
    home.call("POST", "/system/desktop-settings", 422, accent="tecza")

    home.call("POST", "/system/desktop-settings", clipboard_private_log=True)
    home.call("POST", "/system/clipboard/quick-action", 201, action="fix", text="Poufna treść umowy")
    approval = home.decide()
    assert "SHA-256" in approval["expected_effect"] and "umowy" not in approval["expected_effect"]
    assert "Poufna treść".encode() not in home.database()


def test_theme_is_saved_and_the_old_default_accent_follows_it(home: Home) -> None:
    store = home.app.state.store
    store.set_setting("desktop.accent", "violet")  # from a version without themes
    settings = home.call("GET", "/system/desktop-settings")
    assert (settings["theme"], settings["accent"]) == ("obsidian-glass", "theme")
    assert home.call("POST", "/system/desktop-settings", accent="violet")["accent"] == "violet"
    settings = home.call("POST", "/system/desktop-settings", theme="obsidian-matte")
    assert (settings["theme"], settings["accent"]) == ("obsidian-matte", "violet")
    home.call("POST", "/system/desktop-settings", 422, theme="tecza")
    for stored in ("legacy-slate", "blueprint-midnight", "zepsuty"):  # older themes and a damaged value
        store.set_setting("desktop.theme", stored)
        assert home.call("GET", "/system/desktop-settings")["theme"] == "obsidian-glass"
    home.call("POST", "/system/desktop-settings", 422, theme="legacy-slate")


def test_orb_eyes_are_on_by_default_and_can_be_switched_off(home: Home) -> None:
    assert home.call("GET", "/system/desktop-settings")["orb_eyes_enabled"] is True
    assert home.call("POST", "/system/desktop-settings", orb_eyes_enabled=False)["orb_eyes_enabled"] is False
    assert home.call("GET", "/system/desktop-settings")["orb_eyes_enabled"] is False
    assert home.call("POST", "/system/desktop-settings", theme="obsidian-matte")["orb_eyes_enabled"] is False


def test_orb_panel_side_is_right_by_default_and_is_remembered(home: Home) -> None:
    assert home.call("GET", "/system/desktop-settings")["orb_panel_side"] == "right"
    assert home.call("POST", "/system/desktop-settings", orb_panel_side="left")["orb_panel_side"] == "left"
    assert home.call("POST", "/system/desktop-settings", accent="ice")["orb_panel_side"] == "left"
    home.call("POST", "/system/desktop-settings", 422, orb_panel_side="top")
    home.app.state.store.set_setting("desktop.orb_panel_side", "zepsuty")
    assert home.call("GET", "/system/desktop-settings")["orb_panel_side"] == "right"


def test_older_plugins_have_categories_without_touching_their_files(home: Home) -> None:
    listed = {item["id"]: item for item in home.call("GET", "/plugins")["plugins"]}
    assert {name: listed[name]["category"] for name in ("pomodoro-timer", "text-utils", "workspace-notes")} == {
        "pomodoro-timer": "productivity", "text-utils": "dev", "workspace-notes": "productivity"
    }  # fmt: skip
    assert all(item["category"] for item in listed.values()) and len(listed) == 30
    assert not any(item["enabled"] for item in listed.values())


def test_backup_has_no_secrets_and_restores_everything(home: Home, tmp_path: Path) -> None:
    state, host = home.app.state, home.app.state.host_services
    state.secret_store.set_secret("gemini_api_key", "AIza" + "Sy1234567890abcdefghijklmnopqrstuv")
    host.notes.save("Kupić filament", "dom")
    host.cards.save("EN", "kot", "cat")
    host.habits.add("Czytanie")
    host.habits.check(None, "Czytanie", None, True)
    host.markdown.save("Plan", "# Plan")
    state.playbook_service.save_playbook(trigger_pattern="zrób porządek", steps=["otwórz folder"], avoid_errors="")
    home.call("PUT", "/context-rules", rules=[{"process": "code.exe", "dnd": True}])
    home.call("POST", "/system/desktop-settings", accent="emerald", theme="obsidian-matte")
    with state.store.transaction() as conn:  # got in some other way
        conn.execute("INSERT INTO plugin_notes (content, created_at, updated_at) VALUES (?, 1, 1)", (f"klucz {SECRET}",))
    exported = home.call("POST", "/backup/export")
    path = Path(exported["path"])
    text = path.read_text(encoding="utf-8")
    assert path.is_relative_to(tmp_path / "ws") and exported["counts"]["notes"] == 1
    for secret in (SECRET, "AIza", TOKEN):
        assert secret not in text
    assert set(json.loads(text)["settings"]) == {"desktop.accent", "desktop.theme"}

    with state.store.transaction() as conn:
        for table in ("plugin_notes", "plugin_notes_fts", "flashcards", "habits", "habit_days", "markdown_docs", "playbooks"):
            conn.execute(f"DELETE FROM {table};")
    home.call("PUT", "/context-rules", rules=[])
    home.call("POST", "/system/desktop-settings", accent="violet", theme="obsidian-glass")
    assert home.call("POST", "/backup/preview", content=text)["counts"]["flashcards"] == 1
    added = home.call("POST", "/backup/import", content=text)["added"]
    assert {name: added[name] for name in ("notes", "flashcards", "habits", "documents", "playbooks", "context_rules")} == {
        "notes": 1, "flashcards": 1, "habits": 1, "documents": 1, "playbooks": 1, "context_rules": 1
    }  # fmt: skip
    assert host.notes.search("filament")["notes"][0]["tags"] == ["dom"]
    assert host.habits.overview()["habits"][0]["current_streak"] == 1
    settings = home.call("GET", "/system/desktop-settings")
    assert (settings["accent"], settings["theme"]) == ("emerald", "obsidian-matte")
    again = home.call("POST", "/backup/import", content=text)["added"]
    assert sum(count for name, count in again.items() if name != "settings") == 0, "a second import adds nothing"


def test_backup_import_cannot_widen_permissions(home: Home) -> None:
    good = {"format": "aether-backup", "version": 1}
    older = {"settings": {"desktop.theme": "blueprint-midnight", "desktop.orb_eyes_enabled": "false", "desktop.orb_panel_side": "left"}}
    home.call("POST", "/backup/import", content=json.dumps(good | older))
    settings = home.call("GET", "/system/desktop-settings")
    assert (settings["theme"], settings["orb_eyes_enabled"], settings["orb_panel_side"]) == ("obsidian-glass", False, "left")
    for change in (
        {"version": 2}, {"format": "inny"}, {"klucze": []}, {"settings": {"permissions.r1_auto_allow": "true"}},
        {"settings": {"desktop.autostart_enabled": "true"}}, {"settings": {"desktop.accent": "red;}"}}, {"settings": {"desktop.theme": "x"}}, {"settings": {"desktop.orb_panel_side": "top"}}, {"notes": [{"content": 5}]},
    ):  # fmt: skip
        home.call("POST", "/backup/import", 422, content=json.dumps(good | change))
    home.call("POST", "/backup/import", 422, content="to nie json")
    scene = {"name": "Zła scena", "steps": [{"tool": "computer.type_text", "args": {"text": "x"}}]}
    result = home.call("POST", "/backup/import", content=json.dumps(good | {"scenes": [scene], "notes": [{"content": f"klucz {SECRET}"}]}))
    assert result["added"] == {"flashcards": 0, "notes": 0, "scenes": 0} and result["skipped"] == 2
    assert not any(item["enabled"] for item in home.call("GET", "/plugins")["plugins"])
