"""Text-to-Speech interface, selectable voice profiles, and local/fallback TTS engine."""

from __future__ import annotations

import importlib.util
import shutil
from typing import Protocol

from aether.voice.models import TTSResult, VoiceEngineCapability, VoiceProfile

DEFAULT_VOICE_ID = "pl-PL-aether-neutral"

_BASE_VOICE_PROFILES: tuple[tuple[str, str, str], ...] = (
    ("pl-PL-aether-neutral", "AETHER Polski (Neutralny)", "pl-PL"),
    ("pl-PL-aether-calm", "AETHER Polski (Spokojny)", "pl-PL"),
    ("en-US-aether-neutral", "AETHER English (Neutral)", "en-US"),
)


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


class LocalTTSEngine:
    """Probes optional local TTS (Piper / pyttsx3) and cleanly signals browser/UI fallback when absent."""

    def _detect_local_backend(self) -> tuple[str | None, str]:
        if shutil.which("piper"):
            return "piper", "Lokalny silnik TTS Piper jest dostępny w PATH."
        if importlib.util.find_spec("pyttsx3") is not None:
            return "pyttsx3", "Lokalny silnik TTS pyttsx3 jest dostępny."
        return (
            None,
            "Brak lokalnego silnika TTS (Piper/pyttsx3) — aktywny bezpieczny fallback syntezy mowy w interfejsie.",
        )

    @property
    def name(self) -> str:
        backend, _ = self._detect_local_backend()
        return backend or "local-tts-fallback"

    def capability(self) -> VoiceEngineCapability:
        backend, reason = self._detect_local_backend()
        return VoiceEngineCapability(
            name=backend or "piper/pyttsx3",
            available=backend is not None,
            reason=reason,
        )

    def list_voices(self) -> list[VoiceProfile]:
        backend, _ = self._detect_local_backend()
        engine_label = backend or "browser-tts-fallback"
        return [
            VoiceProfile(
                id=vid,
                name=vname,
                language=lang,
                engine=engine_label,
                available=True,
            )
            for vid, vname, lang in _BASE_VOICE_PROFILES
        ]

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

        valid_ids = {v.id for v in self.list_voices()}
        if voice_id not in valid_ids:
            raise ValueError(f"Nieznany profil głosu: '{voice_id}'.")

        backend, _ = self._detect_local_backend()
        # Without a configured Piper voice model file or native synth buffer,
        # honestly signal fallback_to_browser_tts=True so desktop WebView/browser speechSynthesis can speak.
        return TTSResult(
            text=cleaned,
            voice_id=voice_id,
            speech_rate=speech_rate,
            volume=volume,
            engine=backend or "browser-tts-fallback",
            synthesized=False,
            fallback_to_browser_tts=True,
            sample_rate=None,
            audio_bytes=None,
        )
