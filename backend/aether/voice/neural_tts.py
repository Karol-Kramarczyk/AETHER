"""Natural neural voices (Microsoft Edge TTS, online) with an automatic offline Windows fallback."""

from __future__ import annotations

import asyncio
import importlib.util
import io
import logging
import time
from typing import Any, Callable

from aether.config.logging_setup import REDACTED, redact_text
from aether.voice.models import TTSResult, VoiceEngineCapability, VoiceProfile
from aether.voice.tts import LocalTTSEngine, TTSEngine

_logger = logging.getLogger("aether.voice.neural_tts")

ENGINE_NAME = "edge-tts"
NEURAL_SAMPLE_RATE = 24000
# Neural voice -> (label, offline Windows profile that replaces it when the service is unreachable).
_NEURAL_VOICES: dict[str, tuple[str, str]] = {
    "pl-PL-MarekNeural": ("Marek (Neural — naturalny, męski)", "pl-PL-aether-calm"),
    "pl-PL-ZofiaNeural": ("Zofia (Neural — naturalny, kobiecy)", "pl-PL-aether-neutral"),
}
_TIMEOUT_SECONDS = 5.0
_RETRY_AFTER_SECONDS = 60.0
_SILENCE_LEVEL = 200
_KEEP_SILENCE_SECONDS = 0.12


def speech_rate_to_edge(speech_rate: float) -> str:
    """Map the 0.5–2.0 multiplier to the relative rate used by Edge TTS (1.2 -> +20%)."""
    return f"{round((speech_rate - 1.0) * 100):+d}%"


def trim_silence(pcm: bytes) -> bytes:
    """Cut the long silence that speech services add at both ends."""
    import numpy as np  # type: ignore[import-not-found]

    samples = np.frombuffer(pcm, dtype="<i2")
    loud = np.flatnonzero(np.abs(samples.astype(np.int32)) > _SILENCE_LEVEL)
    if loud.size == 0:
        return b""
    margin = int(NEURAL_SAMPLE_RATE * _KEEP_SILENCE_SECONDS)
    return samples[max(0, loud[0] - margin) : loud[-1] + margin].tobytes()


def decode_to_pcm16(audio: bytes, container_format: str, *, options: dict[str, str] | None = None) -> bytes:
    """Decode audio in memory to trimmed mono PCM16 at ``NEURAL_SAMPLE_RATE``."""
    import av  # type: ignore[import-not-found]
    import numpy as np  # type: ignore[import-not-found]

    resampler = av.AudioResampler(format="s16", layout="mono", rate=NEURAL_SAMPLE_RATE)
    blocks: list[Any] = []
    with av.open(io.BytesIO(audio), format=container_format, options=options or {}) as container:
        for frame in container.decode(audio=0):
            blocks += [out.to_ndarray().reshape(-1) for out in resampler.resample(frame)]
        blocks += [out.to_ndarray().reshape(-1) for out in resampler.resample(None)]
    if not blocks:
        return b""
    return trim_silence(np.concatenate(blocks).astype("<i2").tobytes())


def decode_mp3_to_pcm16(mp3: bytes) -> bytes:
    return decode_to_pcm16(mp3, "mp3")


class NeuralTTSEngine:
    """Speaks with Edge TTS voices; any network problem switches to the local Windows voice.

    The text read with a neural voice leaves the computer (Microsoft), so secrets are masked first.
    Voices of the local engine never use the network.
    """

    def __init__(
        self,
        local: TTSEngine | None = None,
        *,
        redact: Callable[[str], str] = redact_text,
    ) -> None:
        self._local: TTSEngine = local or LocalTTSEngine()
        self._redact = redact
        self._offline_until = 0.0
        self._timeouts_in_a_row = 0
        self.on_fallback: Callable[[str], None] = lambda _text: None
        self.last_first_chunk_seconds: float | None = None

    @staticmethod
    def installed() -> bool:
        return all(importlib.util.find_spec(name) is not None for name in ("edge_tts", "av", "numpy"))

    @property
    def name(self) -> str:
        return ENGINE_NAME if self.installed() else self._local.name

    def _paused(self) -> bool:
        return time.monotonic() < self._offline_until

    def capability(self) -> VoiceEngineCapability:
        local = self._local.capability()
        if not self.installed():
            return local
        if self._paused():
            reason = "Edge TTS chwilowo nie odpowiada — używany jest głos Windows (offline)."
        else:
            reason = "Głosy Neural przez internet (Microsoft Edge TTS)."
        fallback = local.reason if local.available else "Brak zapasowego głosu offline."
        return VoiceEngineCapability(
            name=ENGINE_NAME,
            available=local.available or not self._paused(),
            reason=f"{reason} {fallback or ''}".strip(),
        )

    def list_voices(self) -> list[VoiceProfile]:
        installed = self.installed()
        neural = [
            VoiceProfile(
                id=voice_id, name=label, language="pl-PL", engine=ENGINE_NAME, available=installed, online=True
            )
            for voice_id, (label, _) in _NEURAL_VOICES.items()
        ]
        return neural + self._local.list_voices()

    async def _fetch_mp3(self, text: str, voice_id: str, rate: str) -> bytes:
        import edge_tts  # type: ignore[import-not-found]

        started = time.monotonic()
        audio = bytearray()
        stream = edge_tts.Communicate(
            text, voice_id, rate=rate, connect_timeout=4, receive_timeout=5, max_retries=0
        ).stream()
        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(anext(stream), _TIMEOUT_SECONDS)
                except StopAsyncIteration:
                    return bytes(audio)
                if chunk["type"] == "audio":
                    if not audio:
                        self.last_first_chunk_seconds = time.monotonic() - started
                    audio += chunk["data"]
        finally:
            await stream.aclose()

    def _synthesize_online(self, text: str, voice_id: str, speech_rate: float) -> bytes:
        masked = self._redact(text).replace(REDACTED, "ukryte")
        mp3 = asyncio.run(self._fetch_mp3(masked, voice_id, speech_rate_to_edge(speech_rate)))
        pcm = decode_mp3_to_pcm16(mp3)
        if not pcm:
            raise RuntimeError("usługa nie zwróciła dźwięku")
        return pcm

    def synthesize(self, text: str, *, voice_id: str, speech_rate: float, volume: float) -> TTSResult:
        if voice_id not in _NEURAL_VOICES:
            return self._local.synthesize(text, voice_id=voice_id, speech_rate=speech_rate, volume=volume)
        if not text.strip():
            raise ValueError("Tekst do syntezy mowy nie może być pusty.")

        if self.installed() and not self._paused():
            try:
                pcm = self._synthesize_online(text, voice_id, speech_rate)
                self._timeouts_in_a_row = 0
                return TTSResult(
                    text=text,
                    voice_id=voice_id,
                    speech_rate=speech_rate,
                    volume=volume,
                    engine=ENGINE_NAME,
                    synthesized=True,
                    fallback_to_browser_tts=False,
                    sample_rate=NEURAL_SAMPLE_RATE,
                    audio_bytes=pcm,
                )
            except Exception as exc:
                # During an outage skip the network for a while, so it does not delay every sentence.
                # The service is sometimes slow for a single sentence: that alone is not an outage.
                self._timeouts_in_a_row += isinstance(exc, TimeoutError)
                if not isinstance(exc, TimeoutError) or self._timeouts_in_a_row >= 2:
                    self._timeouts_in_a_row = 0
                    self._offline_until = time.monotonic() + _RETRY_AFTER_SECONDS
                if self._paused():
                    self.on_fallback("Głos online jest niedostępny. Przez chwilę czyta głos Windows.")
                _logger.warning(
                    "Edge TTS niedostępny (%s) — %s.",
                    type(exc).__name__,
                    f"przez {_RETRY_AFTER_SECONDS:.0f} s używam głosu Windows"
                    if self._paused()
                    else "to zdanie czyta głos Windows",
                )
        return self._local.synthesize(
            text, voice_id=_NEURAL_VOICES[voice_id][1], speech_rate=speech_rate, volume=volume
        )
