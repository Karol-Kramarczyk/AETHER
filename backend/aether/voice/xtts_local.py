"""Voice cloned by the user's own XTTS-v2 server on this computer. AETHER never starts or installs that server.

Text goes only to the loopback address: the URL is checked as a whole, no proxy is used and redirects are not
followed. The server computes one request at a time, so sentences wait here for their turn in reading order.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal, get_args

import httpx

from aether.config.logging_setup import redact_text
from aether.database.sqlite_store import SQLiteStore
from aether.voice.cloud_tts import CloudTTSError
from aether.voice.models import VoiceProfile
from aether.voice.neural_tts import decode_to_pcm16
from aether.voice.tts import SPEECH_CANCEL, SpeechCancelled

_logger = logging.getLogger("aether.voice.xtts_local")

Language = Literal["pl", "en"]

DEFAULT_URL = "http://127.0.0.1:8770"
DEFAULT_VOICE = "custom_ref.wav"
SETTING_URL = "voice.xtts_url"
SETTING_LANGUAGE = "voice.xtts_language"
SETTING_VOICE = "voice.xtts_voice"
MAX_REQUEST_CHARS = 600  # contract of the server
# XTTS-v2 itself reads at most about 220 characters at once; longer text gets cut off and takes too long.
CHUNK_CHARS = 220
CONNECT_SECONDS = 1.0
HEALTH_SECONDS = 2.0
ANSWER_SECONDS = 30.0
LOADING_SECONDS = 60.0  # the first sentence also waits for the model, 15-25 s on a 4 GB card
_STILL_LOADING_SECONDS = 180.0
_PAUSE_SECONDS = 30.0
_WARM_UP_AGAIN_SECONDS = 120.0
_MAX_AUDIO_BYTES = 20 * 1024 * 1024
_MAX_HEALTH_BYTES = 256 * 1024
_URL = re.compile(r"http://(?:127\.0\.0\.1|localhost)(?::(\d{1,5}))?/?", re.IGNORECASE | re.ASCII)
_VOICE = re.compile(r"(?!\.)[\w .()-]{1,100}\.wav", re.IGNORECASE)


class XttsError(CloudTTSError):
    """The reason is shown to the user; the sentence is then read by another local voice."""


def local_url(value: str) -> str:
    """Return the address in one form, or refuse anything that is not this computer."""
    match = _URL.fullmatch(value.strip())
    port = int(match.group(1) or 8770) if match else 0
    if not 1 <= port <= 65535:
        raise ValueError("Adres musi wskazywać ten komputer, np. http://127.0.0.1:8770.")
    # "localhost" is never resolved, so a changed hosts file cannot send the text elsewhere.
    return f"http://127.0.0.1:{port}"


def split_text(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Cut at the end of a sentence, else at a comma, else between words, else anywhere."""
    limit = min(limit, MAX_REQUEST_CHARS)
    text = " ".join(text.split())
    parts: list[str] = []
    while len(text) > limit:
        window = text[: limit + 1]
        cut = 0
        for pattern in (r"[.!?…]+[\"'”»)]*\s", r"[,;:–—]\s", r"\s"):
            ends = [match.end() for match in re.finditer(pattern, window) if match.end() >= limit // 3]
            if ends:
                cut = ends[-1]
                break
        cut = cut or limit
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    return [part for part in [*parts, text] if any(char.isalnum() for char in part)]


class XttsLocalTTS:
    id = "xtts_local"
    label = "Lokalny klon (XTTS-v2 — offline)"
    voice_id = "xtts_local:clone"

    def __init__(self, store: SQLiteStore, *, transport: httpx.BaseTransport | None = None) -> None:
        self._store = store
        # The server (uvicorn) closes idle connections after 5 s, so they are dropped here a bit earlier.
        self._client = httpx.Client(
            transport=transport, trust_env=False, follow_redirects=False, limits=httpx.Limits(keepalive_expiry=4.0)
        )
        self._turns: deque[object] = deque()
        self._turn = threading.Condition()
        self._warm = False  # the model is known to be loaded
        self._loading_until = 0.0
        self._failure: tuple[float, XttsError] | None = None
        self._device: str | None = None
        self._warm_up_after = 0.0

    # -- settings ----------------------------------------------------------------------------

    def url(self) -> str:
        try:
            return local_url(self._store.get_setting(SETTING_URL, DEFAULT_URL) or DEFAULT_URL)
        except ValueError:
            return DEFAULT_URL

    def language(self) -> str:
        saved = self._store.get_setting(SETTING_LANGUAGE, "pl")
        return saved if saved in get_args(Language) else "pl"

    def voice(self) -> str:
        saved = self._store.get_setting(SETTING_VOICE, DEFAULT_VOICE) or DEFAULT_VOICE
        return saved if _VOICE.fullmatch(saved) else DEFAULT_VOICE

    def configure(self, *, url: str | None = None, language: Language | None = None, voice: str | None = None) -> None:
        changes: dict[str, str] = {}
        if url is not None:
            changes[SETTING_URL] = local_url(url)
        if language is not None:
            changes[SETTING_LANGUAGE] = language
        if voice is not None:
            if not _VOICE.fullmatch(voice):
                raise ValueError("Próbka musi być nazwą pliku .wav z folderu serwera.")
            changes[SETTING_VOICE] = voice
        for key, value in changes.items():
            self._store.set_setting(key, value)
        if SETTING_URL in changes:
            self._warm = False
            self._loading_until = 0.0
            self._warm_up_after = 0.0
            self._device = None

    def voices(self) -> list[VoiceProfile]:
        """Always listed: asking the server here would slow down every status refresh."""
        return [VoiceProfile(id=self.voice_id, name=self.label, language="multi", engine=self.id)]

    # -- server ------------------------------------------------------------------------------

    def _fetch(self, method: str, path: str, *, seconds: float, limit: int, **options: Any) -> tuple[int, bytes]:
        timeout = httpx.Timeout(seconds, connect=CONNECT_SECONDS)
        with self._client.stream(method, self.url() + path, timeout=timeout, **options) as response:
            body = bytearray()
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > limit:
                    raise XttsError("Lokalny klon: odpowiedź serwera jest zbyt duża.", pause_seconds=_PAUSE_SECONDS)
            return response.status_code, bytes(body)

    def status(self) -> dict[str, Any]:
        """Ask the server how it is; a server that is switched off is a normal state, not an error."""
        # While it loads the model or computes a sentence of ours it may answer late.
        return self._ask(busy=bool(self._turns))

    def _ask(self, *, busy: bool = False) -> dict[str, Any]:
        found: dict[str, Any] = {}
        try:
            code, body = self._fetch("GET", "/health", seconds=HEALTH_SECONDS, limit=_MAX_HEALTH_BYTES)
            payload = json.loads(body) if code == 200 else None
            found = payload if isinstance(payload, dict) and payload.get("status") == "ok" else {}
        except httpx.ReadTimeout:
            if busy:
                found = {"model_loaded": self._warm, "device": self._device}
        except (httpx.HTTPError, XttsError, ValueError):
            pass
        self._warm = found.get("model_loaded") is True
        self._device = found["device"] if found.get("device") in ("cuda", "cpu") else None
        listed = found.get("available_voices")
        names = listed if isinstance(listed, list) else []
        voices = [name for name in names if isinstance(name, str) and _VOICE.fullmatch(name)]
        return {
            "url": self.url(),
            "language": self.language(),
            "voice": self.voice(),
            "voices": voices[:200] or [DEFAULT_VOICE],
            "online": bool(found),
            "device": self._device,
            "model_loaded": self._warm,
        }

    def warm_up(self) -> bool:
        """Let a server that is already running load its model now, so the first reply is not preceded by 40 s of silence.

        One short sentence is computed and thrown away. Speech that comes meanwhile waits for its turn as usual.
        """
        with self._turn:
            now = time.monotonic()
            if self._warm or self._turns or now < max(self._warm_up_after, self._loading_until):
                return False
            self._warm_up_after = now + _WARM_UP_AGAIN_SECONDS

        def load() -> None:
            try:
                self.synthesize("Dzień dobry.", self.voice_id)
            except Exception as exc:
                _logger.warning("Nie udało się załadować modelu klona z wyprzedzeniem: %s", exc)

        threading.Thread(target=load, name="aether-xtts-warm-up", daemon=True).start()
        return True

    # -- speech ------------------------------------------------------------------------------

    @contextmanager
    def _my_turn(self) -> Iterator[None]:
        cancelled = SPEECH_CANCEL.get()
        ticket = object()
        with self._turn:
            self._turns.append(ticket)
            try:
                while self._turns[0] is not ticket:
                    if cancelled is not None and cancelled.is_set():
                        raise SpeechCancelled
                    self._turn.wait(0.05)
            except BaseException:
                self._turns.remove(ticket)
                self._turn.notify_all()
                raise
        try:
            yield
        finally:
            with self._turn:
                self._turns.remove(ticket)
                self._turn.notify_all()

    def synthesize(self, text: str, voice: str) -> bytes:
        """Return PCM16 mono at ``NEURAL_SAMPLE_RATE``."""
        cancelled = SPEECH_CANCEL.get()
        asked = time.monotonic()
        with self._my_turn():
            # Sentences that waited behind a failed one would only repeat its timeout.
            if self._failure is not None and self._failure[0] >= asked:
                raise XttsError(str(self._failure[1]), pause_seconds=self._failure[1].pause_seconds)
            try:
                pcm = bytearray()
                for part in split_text(text):
                    if cancelled is not None and cancelled.is_set():
                        raise SpeechCancelled
                    pcm += decode_to_pcm16(self._speak(part), "wav")
                return bytes(pcm)
            except XttsError as exc:
                self._failure = (time.monotonic(), exc)
                if cancelled is not None and cancelled.is_set():
                    raise SpeechCancelled from None
                raise

    def _speak(self, text: str) -> bytes:
        if not self._warm:
            # A quick question first, so that only a server that answers gets the long time for loading.
            state = self._ask()
            if time.monotonic() < self._loading_until and not state["model_loaded"]:
                # A second request would make the server load the model twice.
                raise XttsError("Lokalny klon: model jeszcze się ładuje.", pause_seconds=5.0)
            if not state["online"]:
                raise XttsError("Lokalny klon: serwer XTTS-v2 jest wyłączony.", pause_seconds=_PAUSE_SECONDS)
        self._loading_until = 0.0
        try:
            code, body = self._fetch(
                "POST", "/synthesize", limit=_MAX_AUDIO_BYTES,
                seconds=ANSWER_SECONDS if self._warm else LOADING_SECONDS,
                json={"text": text, "language": self.language(), "voice": self.voice()},
            )  # fmt: skip
        except (httpx.ConnectError, httpx.ConnectTimeout):
            self._warm = False
            raise XttsError("Lokalny klon: serwer XTTS-v2 jest wyłączony.", pause_seconds=_PAUSE_SECONDS) from None
        except httpx.TimeoutException:
            self._warm = False
            self._loading_until = time.monotonic() + _STILL_LOADING_SECONDS
            raise XttsError("Lokalny klon: serwer nie odpowiedział na czas.", pause_seconds=10.0) from None
        except httpx.HTTPError:
            raise XttsError("Lokalny klon: serwer przerwał połączenie.", pause_seconds=_PAUSE_SECONDS) from None
        if code == 404:
            raise XttsError(f"Lokalny klon: serwer nie ma próbki {self.voice()}.", pause_seconds=_PAUSE_SECONDS)
        if code != 200:
            reason = redact_text(" ".join(body[:400].decode("utf-8", "replace").split()))
            _logger.warning("Serwer XTTS-v2: HTTP %d %s", code, reason)
            if "out of memory" in reason.lower():
                raise XttsError("Lokalny klon: brakuje pamięci karty graficznej.", pause_seconds=_PAUSE_SECONDS)
            raise XttsError(f"Lokalny klon: błąd serwera (HTTP {code}).", pause_seconds=_PAUSE_SECONDS)
        if body[:4] != b"RIFF" or body[8:12] != b"WAVE":
            raise XttsError("Lokalny klon: serwer nie zwrócił dźwięku WAV.", pause_seconds=_PAUSE_SECONDS)
        self._warm = True
        return body
