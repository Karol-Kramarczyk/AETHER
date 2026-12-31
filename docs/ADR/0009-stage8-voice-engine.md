# ADR-0009: Stage 8 — Voice Engine (Push-to-Talk, Conversation Mode, STT/TTS)

- **Status:** Accepted and implemented
- **Date:** 2026-12-06
- **Scope:** `backend/aether/voice/`, `backend/aether/api/voice.py`, `backend/aether/api/server.py`, `backend/aether/core/diagnostics.py`

## Context

According to §7 and Stage 8 (§20) of the project specification, which [README.md](../../README.md) held at the time, voice in AETHER is an optional feature that is activated only by a deliberate button press or a push-to-talk shortcut (no wake word and no continuous listening in the background). It supports Conversation Mode (listening continues after an answer until the user ends the session by hand), a choice of voice, speaking rate, volume and immediate interruption of speech.

## Architecture decisions

1. **Modular structure in `backend/aether/voice/`**:
   - `models.py`: typed Pydantic schemas (`VoiceState`, `VoiceProfile`, `VoiceSettingsModel`, `VoiceEngineCapability`, `VoiceStatusResponse`, `STTResult`, `TTSResult`).
   - `audio_input.py`: `AudioInputAdapter` + `LocalAudioInput` with lazy detection of `sounddevice`/`pyaudio` and a safe fallback without audio hardware (it opens the microphone only after an explicit `start_session()` command).
   - `stt.py`: `STTEngine` + `FasterWhisperSTTEngine` with a lazy import (a missing package or model never blocks the start of the backend).
   - `tts.py`: `TTSEngine` + `LocalTTSEngine` (the profiles `pl-PL-aether-neutral`, `pl-PL-aether-calm` and `en-US-aether-neutral`, detection of `piper`/`pyttsx3`, and an honest `fallback_to_browser_tts=True` signal when there is no local TTS engine).
   - `audio_output.py`: `AudioOutputAdapter` + `LocalAudioOutput` with `interrupt()`, `stop()`, volume control and release of resources.
   - `controller.py`: a thread-safe `VoiceEngine` / `ConversationController` that manages the `idle` / `listening` / `processing` / `speaking` states, Conversation Mode and the persistence of non-secret settings in SQLite.
2. **Privacy and resource guarantees**:
   - At startup and after a restart of the backend, the microphone is always off (`session_active=False`, `microphone_active=False`, `wake_word_enabled=False`).
   - Setting `voice_enabled=False`, calling `POST /api/v1/voice/session/stop` or closing the backend (lifespan `finally: resolved_voice_engine.shutdown()`) stops playback at once and releases the audio input and output resources.
3. **Authenticated REST API (`/api/v1/voice/*`) and diagnostics**:
   - The endpoints `/status`, `/settings`, `/session/start`, `/session/stop`, `/interrupt`, `/speak` and `/utterance` require the session token on `127.0.0.1`.
   - `core/diagnostics.py` reports the real state of `voice_microphone`, `voice_stt` and `voice_tts` without activating the microphone.

## Consequences

- No heavy mandatory dependencies; fully testable in headless environments (Linux CI/cloud) through injected mock adapters.
- A ready contract for the push-to-talk interface and the voice settings in the desktop app.
