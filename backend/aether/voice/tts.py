"""Offline Text-to-Speech: native Windows voices (SAPI5 + OneCore) with a browser fallback signal."""

from __future__ import annotations

import importlib.util
import math
import os
import threading
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Protocol

from aether.voice.models import TTSResult, VoiceEngineCapability, VoiceProfile

DEFAULT_VOICE_ID = "supertonic:M1"
OFFLINE_LABEL = "(Offline — Windows SAPI5)"
TTS_SAMPLE_RATE = 22050

# Set by the caller of ``synthesize``; an engine whose sentences wait for each other stops waiting when it is set.
SPEECH_CANCEL: ContextVar[threading.Event | None] = ContextVar("speech_cancel", default=None)
# Language of the utterance ("pl" or "en") when it differs from the language of the interface.
SPEECH_LANGUAGE: ContextVar[str | None] = ContextVar("speech_language", default=None)


class SpeechCancelled(RuntimeError):
    """The speech was stopped, so no other voice may read the sentence."""


_BASE_VOICE_PROFILES: tuple[tuple[str, str, str], ...] = (
    ("pl-PL-aether-neutral", "Polski żeński", "pl-PL"),
    ("pl-PL-aether-calm", "Polski męski", "pl-PL"),
    ("en-US-aether-neutral", "English", "en-US"),
)

_VOICE_CATEGORIES: tuple[str, ...] = (
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices",
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices",
)
_LANG_PL = "415"
_SAPI_FORMAT_22KHZ_16BIT_MONO = 22
# Windows voices are about 8 dB quieter than XTTS-v2 or Edge.
_SPEECH_RMS = 0.12
_SPEECH_PEAK = 0.9
_MAX_GAIN = 3.0
# Never let SAPI interpret model/file text as SSML/XML markup.
_SAPI_FLAG_IS_NOT_XML = 16


class TTSEngine(Protocol):
    """Contract for Text-to-Speech engines."""

    @property
    def name(self) -> str: ...

    def capability(self) -> VoiceEngineCapability: ...

    def list_voices(self) -> list[VoiceProfile]: ...

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        speech_rate: float,
        volume: float,
    ) -> TTSResult: ...


@dataclass(frozen=True, slots=True)
class WindowsVoice:
    """An installed Windows speech token."""

    token_id: str
    name: str
    language: str
    gender: str


def _short_name(name: str) -> str:
    """"Microsoft Paulina Desktop" -> "Paulina"."""
    return name.removeprefix("Microsoft ").removesuffix(" Desktop")


def level_speech(pcm: bytes) -> bytes:
    """Bring quiet PCM16 speech to the loudness of the other engines, without clipping."""
    try:
        import numpy as np
    except ImportError:
        return pcm
    samples = np.frombuffer(pcm[: len(pcm) - len(pcm) % 2], dtype="<i2").astype(np.float32)
    peak = float(np.abs(samples).max()) if samples.size else 0.0
    if peak == 0.0:
        return pcm
    rms = float(np.sqrt(np.mean(samples**2)))
    gain = min(_SPEECH_RMS * 32768 / rms, _SPEECH_PEAK * 32767 / peak, _MAX_GAIN)
    return pcm if gain <= 1.0 else (samples * gain).astype("<i2").tobytes()


def speech_rate_to_sapi(speech_rate: float) -> int:
    """Map the 0.5–2.0 multiplier to the logarithmic SAPI -10..10 scale (±10 = 3x)."""
    return max(-10, min(10, round(10 * math.log(max(0.1, speech_rate), 3))))


class LocalTTSEngine:
    """Synthesizes speech in memory with installed Windows voices; nothing leaves the computer."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._voices: list[WindowsVoice] | None = None
        self._probe_error: str | None = None

    @staticmethod
    def _enumerate_tokens() -> list[tuple[WindowsVoice, Any]]:
        import win32com.client  # type: ignore[import-not-found]

        found: list[tuple[WindowsVoice, Any]] = []
        for category_id in _VOICE_CATEGORIES:
            try:
                category = win32com.client.Dispatch("SAPI.SpObjectTokenCategory")
                category.SetId(category_id, False)
                tokens = category.EnumerateTokens()
                for index in range(tokens.Count):
                    token = tokens.Item(index)
                    languages = str(token.GetAttribute("Language")).lower().split(";")
                    voice = WindowsVoice(
                        token_id=str(token.Id),
                        name=str(token.GetDescription()).split(" - ")[0].strip(),
                        language=languages[0].lstrip("0"),
                        gender=str(token.GetAttribute("Gender")).lower(),
                    )
                    found.append((voice, token))
            except Exception:
                continue
        return found

    def _installed_voices(self) -> list[WindowsVoice]:
        with self._lock:
            if self._voices is not None:
                return self._voices
            if os.name != "nt" or importlib.util.find_spec("win32com") is None:
                self._probe_error = "Natywne głosy Windows wymagają pakietu pywin32 w backend\\.venv."
                self._voices = []
                return self._voices
            import pythoncom  # type: ignore[import-not-found]

            pythoncom.CoInitialize()
            try:
                self._voices = [voice for voice, _ in self._enumerate_tokens()]
                self._probe_error = None if self._voices else "Windows nie zgłasza żadnego głosu mowy."
            except Exception as exc:
                self._voices = []
                self._probe_error = f"Nie udało się odczytać głosów Windows: {exc}"
            finally:
                pythoncom.CoUninitialize()
            return self._voices

    def _voice_for_profile(self, profile_id: str) -> WindowsVoice | None:
        voices = self._installed_voices()
        if profile_id.startswith("en-"):
            # The low ten bits are the primary language, so British or Irish voices count too; American goes first.
            pool = [v for v in voices if v.language and int(v.language, 16) & 0x3FF == 0x09]
            return min(pool, key=lambda v: v.language != "409", default=None)
        pool = [v for v in voices if v.language == _LANG_PL]
        if not pool:
            return None
        preferred = "male" if profile_id == "pl-PL-aether-calm" else "female"
        return next((v for v in pool if v.gender == preferred), pool[0])

    @property
    def name(self) -> str:
        return "windows-sapi" if self._installed_voices() else "local-tts-fallback"

    def capability(self) -> VoiceEngineCapability:
        voices = self._installed_voices()
        polish = sorted({v.name for v in voices if v.language == _LANG_PL})
        if polish:
            return VoiceEngineCapability(
                name="windows-sapi",
                available=True,
                reason=f"Lokalne głosy Windows (bez internetu): {', '.join(polish)}.",
            )
        if voices:
            return VoiceEngineCapability(
                name="windows-sapi",
                available=True,
                reason=(
                    "Działa synteza Windows, ale brak polskiego głosu. Dodaj go w Ustawieniach Windows → "
                    "Czas i język → Mowa."
                ),
            )
        return VoiceEngineCapability(
            name="windows-sapi",
            available=False,
            reason=f"{self._probe_error or 'Brak lokalnego silnika TTS.'} Używany jest głos przeglądarki w UI.",
        )

    def list_voices(self) -> list[VoiceProfile]:
        installed = self._installed_voices()
        profiles: list[VoiceProfile] = []
        for vid, vname, lang in _BASE_VOICE_PROFILES:
            voice = self._voice_for_profile(vid)
            profiles.append(
                VoiceProfile(
                    id=vid,
                    name=f"{_short_name(voice.name) if voice else vname} {OFFLINE_LABEL}",
                    language=lang,
                    engine="windows-sapi" if voice else "browser-tts-fallback",
                    available=voice is not None or not installed,
                )
            )
        return profiles

    def _render_pcm(self, text: str, voice: WindowsVoice, speech_rate: float) -> bytes:
        import pythoncom  # type: ignore[import-not-found]
        import win32com.client  # type: ignore[import-not-found]

        pythoncom.CoInitialize()
        try:
            token = next((t for v, t in self._enumerate_tokens() if v.token_id == voice.token_id), None)
            if token is None:
                raise RuntimeError(f"Głos {voice.name} nie jest już zainstalowany.")
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            speaker.Voice = token
            stream = win32com.client.Dispatch("SAPI.SpMemoryStream")
            stream.Format.Type = _SAPI_FORMAT_22KHZ_16BIT_MONO
            speaker.AudioOutputStream = stream
            speaker.Rate = speech_rate_to_sapi(speech_rate)
            speaker.Volume = 100  # user volume is applied live by the output adapter
            speaker.Speak(text, _SAPI_FLAG_IS_NOT_XML)
            data = bytes(stream.GetData())
            del speaker, stream, token
            return data
        finally:
            pythoncom.CoUninitialize()

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        speech_rate: float,
        volume: float,
    ) -> TTSResult:
        cleaned = text.strip()
        if not cleaned:
            raise ValueError("Tekst do syntezy mowy nie może być pusty.")
        if voice_id not in {vid for vid, _, _ in _BASE_VOICE_PROFILES}:
            raise ValueError(f"Nieznany profil głosu: '{voice_id}'.")

        voice = self._voice_for_profile(voice_id)
        pcm = level_speech(self._render_pcm(cleaned, voice, speech_rate)) if voice else b""
        return TTSResult(
            text=cleaned,
            voice_id=voice_id,
            speech_rate=speech_rate,
            volume=volume,
            engine="windows-sapi" if pcm else "browser-tts-fallback",
            synthesized=bool(pcm),
            fallback_to_browser_tts=not pcm,
            sample_rate=TTS_SAMPLE_RATE if pcm else None,
            audio_bytes=pcm or None,
        )
