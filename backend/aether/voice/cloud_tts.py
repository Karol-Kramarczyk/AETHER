"""Online voices chosen by the user: Gemini TTS and ElevenLabs. Audio is decoded only in memory.

API keys come from the SecretStore for each request and travel only in a header. Secrets found in the
text are masked before it leaves the computer.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
import re
from collections.abc import Callable
from typing import Any

import httpx

from aether.config.logging_setup import REDACTED, redact_text
from aether.database.sqlite_store import SQLiteStore
from aether.voice.models import VoiceProfile
from aether.voice.neural_tts import NEURAL_SAMPLE_RATE, decode_to_pcm16, trim_silence

GEMINI_API_KEY_SECRET = "gemini_api_key"
ELEVENLABS_API_KEY_SECRET = "elevenlabs_api_key"
SETTING_GEMINI_TTS_MODEL = "voice.gemini_tts_model"
SETTING_GEMINI_TTS_MODELS = "voice.gemini_tts_models"
SETTING_ELEVENLABS_VOICE_ID = "voice.elevenlabs_voice_id"
SETTING_ELEVENLABS_VOICES = "voice.elevenlabs_voices"

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
ELEVENLABS_URL = "https://api.elevenlabs.io"
ELEVENLABS_MODEL = "eleven_multilingual_v2"
_ELEVENLABS_FORMAT = "mp3_44100_128"
_MAX_AUDIO_BYTES = 20 * 1024 * 1024
_TIMEOUT = httpx.Timeout(connect=4.0, read=15.0, write=10.0, pool=5.0)
_VOICE_ID = re.compile(r"^[A-Za-z0-9]{8,64}$")
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
_RATE = re.compile(r"rate=(\d{4,6})", re.IGNORECASE)

# Prebuilt Gemini voices (name, description); all of them speak Polish.
_GEMINI_VOICES: tuple[tuple[str, str], ...] = (
    ("Charon", "męski, rzeczowy"),
    ("Orus", "męski, zdecydowany"),
    ("Puck", "męski, żywy"),
    ("Iapetus", "męski, wyraźny"),
    ("Kore", "kobiecy, zdecydowany"),
    ("Aoede", "kobiecy, lekki"),
    ("Leda", "kobiecy, młody"),
    ("Sulafat", "kobiecy, ciepły"),
)

SecretReader = Callable[[str], str | None]


class CloudTTSError(RuntimeError):
    """A user-facing reason; ``pause_seconds`` tells how long not to try again."""

    def __init__(self, message: str, *, pause_seconds: float = 60.0) -> None:
        super().__init__(message)
        self.pause_seconds = pause_seconds


class CloudTTS:
    """Shared HTTP handling; subclasses know one service."""

    id: str
    label: str
    key_secret: str

    def __init__(
        self,
        store: SQLiteStore,
        secrets: SecretReader,
        *,
        redact: Callable[[str], str] = redact_text,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._store = store
        self._secrets = secrets
        self._redact = redact
        self._client = httpx.Client(transport=transport, timeout=_TIMEOUT)

    def has_key(self) -> bool:
        return bool(self._secrets(self.key_secret))

    def configured(self) -> bool:
        return self.has_key()

    def missing(self) -> str:
        """What the user has to do before the voices can be used."""
        return "Brak klucza API."

    def voices(self) -> list[VoiceProfile]:
        raise NotImplementedError

    def synthesize(self, text: str, voice: str) -> bytes:
        """Return PCM16 mono at ``NEURAL_SAMPLE_RATE``."""
        raise NotImplementedError

    def _headers(self, key: str) -> dict[str, str]:
        raise NotImplementedError

    def _masked(self, text: str) -> str:
        return self._redact(text).replace(REDACTED, "ukryte")

    def _request(self, method: str, url: str, **options: Any) -> bytes:
        """Send one request and collect the (possibly streamed) body in memory."""
        key = self._secrets(self.key_secret)
        if not key:
            raise CloudTTSError(f"{self.label}: brak klucza API.")
        try:
            with self._client.stream(method, url, headers=self._headers(key), **options) as response:
                if response.status_code != 200:
                    status = response.status_code
                    if status == 400 and re.search(rb"invalid_api_key|api_key_invalid", response.read(), re.IGNORECASE):
                        status = 401  # both services answer 400 to a key they do not know
                    raise self._http_error(status)
                body = bytearray()
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > _MAX_AUDIO_BYTES:
                        raise CloudTTSError(f"{self.label}: odpowiedź jest zbyt duża.")
                return bytes(body)
        except httpx.TimeoutException:
            raise CloudTTSError(f"{self.label}: usługa nie odpowiedziała na czas.", pause_seconds=30) from None
        except httpx.HTTPError:
            raise CloudTTSError(f"{self.label}: brak połączenia z usługą.") from None

    def _json(self, method: str, url: str, **options: Any) -> dict[str, Any]:
        try:
            payload = json.loads(self._request(method, url, **options))
        except ValueError:
            raise CloudTTSError(f"{self.label}: niezrozumiała odpowiedź usługi.") from None
        return payload if isinstance(payload, dict) else {}

    def _http_error(self, status: int) -> CloudTTSError:
        if status in (401, 403):
            return CloudTTSError(f"{self.label}: klucz API odrzucony lub bez uprawnień (HTTP {status}).", pause_seconds=600)
        if status == 429:
            return CloudTTSError(f"{self.label}: przekroczony limit zapytań (HTTP 429).", pause_seconds=120)
        if status == 404:
            return CloudTTSError(f"{self.label}: wybrany głos lub model nie istnieje (HTTP 404).", pause_seconds=600)
        return CloudTTSError(f"{self.label}: błąd usługi (HTTP {status}).")

    def _saved_list(self, setting: str) -> list[Any]:
        try:
            saved = json.loads(self._store.get_setting(setting, "[]") or "[]")
        except ValueError:
            return []
        return saved if isinstance(saved, list) else []


class GeminiTTS(CloudTTS):
    id = "gemini"
    label = "Gemini TTS"
    key_secret = GEMINI_API_KEY_SECRET

    def _headers(self, key: str) -> dict[str, str]:
        return {"x-goog-api-key": key}

    def model(self) -> str:
        """The chosen model, or the first one that the account was found to have."""
        chosen = self._store.get_setting(SETTING_GEMINI_TTS_MODEL, "") or ""
        return chosen or next(iter(self.known_models()), "")

    def set_model(self, model: str) -> None:
        cleaned = model.strip().removeprefix("models/")
        if cleaned and not _MODEL_NAME.match(cleaned):
            raise ValueError("Nieprawidłowa nazwa modelu Gemini TTS.")
        self._store.set_setting(SETTING_GEMINI_TTS_MODEL, cleaned)

    def known_models(self) -> list[str]:
        return [name for name in self._saved_list(SETTING_GEMINI_TTS_MODELS) if isinstance(name, str)]

    def configured(self) -> bool:
        return self.has_key() and bool(self.model())

    def missing(self) -> str:
        if not self.has_key():
            return "Dodaj klucz w zakładce AI / Gemini."
        return "Kliknij „Sprawdź dostępne modele TTS”."

    def voices(self) -> list[VoiceProfile]:
        return [
            VoiceProfile(
                id=f"gemini:{name}",
                name=f"{name} (Gemini — {description})",
                language="pl-PL",
                engine=self.id,
                available=self.configured(),
                online=True,
            )
            for name, description in _GEMINI_VOICES
        ]

    def discover_models(self) -> list[str]:
        """Ask the API which speech models this key may use; names are never guessed."""
        found: list[str] = []
        page: str | None = None
        for _ in range(10):
            params = {"pageSize": "200", **({"pageToken": page} if page else {})}
            payload = self._json("GET", f"{GEMINI_URL}/models", params=params)
            for entry in payload.get("models") or []:
                name = str(entry.get("name", "")).removeprefix("models/")
                methods = entry.get("supportedGenerationMethods") or []
                if "tts" in name.lower() and "generateContent" in methods and _MODEL_NAME.match(name):
                    found.append(name)
            page = payload.get("nextPageToken")
            if not page:
                break
        # Stable releases first, the newest at the top.
        found.sort(key=lambda name: ("preview" not in name, name), reverse=True)
        self._store.set_setting(SETTING_GEMINI_TTS_MODELS, json.dumps(found))
        chosen = self._store.get_setting(SETTING_GEMINI_TTS_MODEL, "") or ""
        if chosen and chosen not in found:
            self._store.set_setting(SETTING_GEMINI_TTS_MODEL, "")
        return found

    def synthesize(self, text: str, voice: str) -> bytes:
        model = self.model()
        if not model:
            raise CloudTTSError("Gemini TTS: nie wybrano modelu.")
        payload = self._json(
            "POST",
            f"{GEMINI_URL}/models/{model}:generateContent",
            json={
                "contents": [{"parts": [{"text": self._masked(text)}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
                },
            },
        )
        for candidate in payload.get("candidates") or []:
            for part in (candidate.get("content") or {}).get("parts") or []:
                inline = part.get("inlineData")
                if inline and inline.get("data"):
                    return self._decode(inline["data"], str(inline.get("mimeType", "")))
        # A model sometimes answers a short text with words instead of sound.
        raise CloudTTSError("Gemini TTS: odpowiedź bez dźwięku.", pause_seconds=0)

    @staticmethod
    def _decode(data: str, mime: str) -> bytes:
        try:
            audio = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            raise CloudTTSError("Gemini TTS: uszkodzony dźwięk.") from None
        lowered = mime.lower()
        if lowered.startswith(("audio/l16", "audio/pcm")):
            # Older preview models return bare samples.
            rate = _RATE.search(lowered)
            return decode_to_pcm16(
                audio, "s16le", options={"sample_rate": rate.group(1) if rate else str(NEURAL_SAMPLE_RATE)}
            )
        return decode_to_pcm16(audio, "mp3" if "mp" in lowered.split("/")[-1] else "wav")


class ElevenLabsTTS(CloudTTS):
    id = "elevenlabs"
    label = "ElevenLabs"
    key_secret = ELEVENLABS_API_KEY_SECRET

    def _headers(self, key: str) -> dict[str, str]:
        return {"xi-api-key": key}

    def voice_id(self) -> str:
        return self._store.get_setting(SETTING_ELEVENLABS_VOICE_ID, "") or ""

    def set_voice_id(self, voice_id: str) -> None:
        cleaned = voice_id.strip()
        if cleaned and not _VOICE_ID.match(cleaned):
            raise ValueError("Voice ID składa się tylko z liter i cyfr (skopiuj go z ElevenLabs → Voices).")
        self._store.set_setting(SETTING_ELEVENLABS_VOICE_ID, cleaned)

    def known_voices(self) -> dict[str, str]:
        """Voice ID -> name: voices fetched from the account and the one typed by hand."""
        voices = {
            entry["id"]: entry["name"]
            for entry in self._saved_list(SETTING_ELEVENLABS_VOICES)
            if isinstance(entry, dict) and isinstance(entry.get("id"), str) and isinstance(entry.get("name"), str)
        }
        typed = self.voice_id()
        if typed:
            voices.setdefault(typed, f"Voice ID {typed[:6]}…")
        return voices

    def configured(self) -> bool:
        return self.has_key() and bool(self.known_voices())

    def missing(self) -> str:
        return "Wklej klucz API ElevenLabs." if not self.has_key() else "Pobierz listę głosów albo wpisz Voice ID."

    def voices(self) -> list[VoiceProfile]:
        return [
            VoiceProfile(
                id=f"elevenlabs:{voice_id}",
                name=f"{name} (ElevenLabs)"[:120],
                language="multi",
                engine=self.id,
                available=self.has_key(),
                online=True,
            )
            for voice_id, name in self.known_voices().items()
        ]

    def discover_voices(self) -> list[dict[str, str]]:
        payload = self._json("GET", f"{ELEVENLABS_URL}/v2/voices", params={"page_size": "100"})
        voices = [
            {"id": str(entry["voice_id"]), "name": str(entry.get("name") or "Głos bez nazwy")[:80]}
            for entry in payload.get("voices") or []
            if isinstance(entry, dict) and _VOICE_ID.match(str(entry.get("voice_id", "")))
        ]
        self._store.set_setting(SETTING_ELEVENLABS_VOICES, json.dumps(voices, ensure_ascii=False))
        return voices

    def synthesize(self, text: str, voice: str) -> bytes:
        if not _VOICE_ID.match(voice):
            raise CloudTTSError("ElevenLabs: nieprawidłowy Voice ID.")
        mp3 = self._request(
            "POST",
            f"{ELEVENLABS_URL}/v1/text-to-speech/{voice}/stream",
            params={"output_format": _ELEVENLABS_FORMAT},
            json={"text": self._masked(text), "model_id": ELEVENLABS_MODEL},
        )
        return decode_to_pcm16(mp3, "mp3")


def change_tempo(pcm: bytes, rate: float, sample_rate: int = NEURAL_SAMPLE_RATE) -> bytes:
    """Speak faster or slower without changing the pitch, for services with no rate setting."""
    if abs(rate - 1.0) < 0.03 or not pcm:
        return pcm
    import av  # type: ignore[import-not-found]
    import numpy as np  # type: ignore[import-not-found]

    graph = av.filter.Graph()
    source = graph.add_abuffer(sample_rate=sample_rate, format="s16", layout="mono")
    tempo = graph.add("atempo", f"{rate:.3f}")
    sink = graph.add("abuffersink")
    source.link_to(tempo)
    tempo.link_to(sink)
    graph.configure()
    frame = av.AudioFrame.from_ndarray(np.frombuffer(pcm, dtype="<i2").reshape(1, -1), format="s16", layout="mono")
    frame.sample_rate = sample_rate
    graph.push(frame)
    graph.push(None)
    out = io.BytesIO()
    while True:
        try:
            out.write(graph.pull().to_ndarray().astype("<i2").tobytes())
        except (av.error.BlockingIOError, av.error.EOFError):
            return trim_silence(out.getvalue())
