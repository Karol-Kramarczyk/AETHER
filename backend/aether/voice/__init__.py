"""AETHER Stage 8 Voice Engine package (optional, push-to-talk + Conversation Mode)."""

from aether.voice.audio_input import AudioInputAdapter, LocalAudioInput
from aether.voice.audio_output import AudioOutputAdapter, LocalAudioOutput
from aether.voice.controller import ConversationController, VoiceEngine, VoiceStateError
from aether.voice.models import (
    STTResult,
    TTSResult,
    VoiceEngineCapability,
    VoiceProfile,
    VoiceSettingsModel,
    VoiceState,
    VoiceStatusResponse,
)
from aether.voice.neural_tts import NeuralTTSEngine
from aether.voice.stt import FasterWhisperSTTEngine, STTEngine, STTUnavailableError
from aether.voice.tts import DEFAULT_VOICE_ID, LocalTTSEngine, TTSEngine

__all__ = [
    "AudioInputAdapter",
    "AudioOutputAdapter",
    "ConversationController",
    "DEFAULT_VOICE_ID",
    "FasterWhisperSTTEngine",
    "LocalAudioInput",
    "LocalAudioOutput",
    "LocalTTSEngine",
    "NeuralTTSEngine",
    "STTEngine",
    "STTResult",
    "STTUnavailableError",
    "TTSEngine",
    "TTSResult",
    "VoiceEngine",
    "VoiceEngineCapability",
    "VoiceProfile",
    "VoiceSettingsModel",
    "VoiceState",
    "VoiceStateError",
    "VoiceStatusResponse",
]
