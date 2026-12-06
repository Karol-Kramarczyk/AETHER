# ADR-0009: Etap 8 — Voice Engine (Push-to-Talk, Conversation Mode, STT/TTS)

**Status:** Zaakceptowany i wdrożony  
**Data:** 2026-12-06  
**Zakres:** `backend/aether/voice/`, `backend/aether/api/voice.py`, `backend/aether/api/server.py`, `backend/aether/core/diagnostics.py`

## Kontekst
Zgodnie z sekcją §7 i Etapem 8 (§20) pliku `README.md`, głos w AETHER jest funkcją opcjonalną, aktywowaną wyłącznie świadomym przyciskiem lub skrótem push-to-talk (bez wake word i bez ciągłego nasłuchiwania w tle), z obsługą Conversation Mode (kontynuowane nasłuchiwanie po odpowiedzi aż do ręcznego zakończenia sesji), wyborem głosu, szybkością mówienia, głośnością oraz natychmiastowym przerywaniem wypowiedzi.

## Decyzje architektoniczne
1. **Modularny podział w `backend/aether/voice/`**:
   - `models.py` — typowane schematy Pydantic (`VoiceState`, `VoiceProfile`, `VoiceSettingsModel`, `VoiceEngineCapability`, `VoiceStatusResponse`, `STTResult`, `TTSResult`).
   - `audio_input.py` — `AudioInputAdapter` + `LocalAudioInput` z leniwą detekcją `sounddevice`/`pyaudio` i bezpiecznym fallbackiem bez sprzętu audio (otwiera mikrofon wyłącznie po jawnej komendzie `start_session()`).
   - `stt.py` — `STTEngine` + `FasterWhisperSTTEngine` z leniwym importem (brak pakietu lub modelu nigdy nie blokuje startu backendu).
   - `tts.py` — `TTSEngine` + `LocalTTSEngine` (profile `pl-PL-aether-neutral`, `pl-PL-aether-calm`, `en-US-aether-neutral`, detekcja `piper`/`pyttsx3`, uczciwa sygnalizacja `fallback_to_browser_tts=True`, gdy brak lokalnego silnika TTS).
   - `audio_output.py` — `AudioOutputAdapter` + `LocalAudioOutput` z obsługą `interrupt()`, `stop()`, regulacją głośności i zwalnianiem zasobów.
   - `controller.py` — wątkowo-bezpieczny `VoiceEngine` / `ConversationController` zarządzający stanami `idle` / `listening` / `processing` / `speaking`, Conversation Mode i trwałością niesekretnych ustawień w SQLite.
2. **Gwarancje prywatności i zasobów**:
   - Na starcie oraz po restarcie backendu mikrofon jest zawsze wyłączony (`session_active=False`, `microphone_active=False`, `wake_word_enabled=False`).
   - Wyłączenie `voice_enabled=False`, wywołanie `POST /api/v1/voice/session/stop` lub zamknięcie backendu (lifespan `finally: resolved_voice_engine.shutdown()`) natychmiast przerywa odtwarzanie i zwalnia zasoby wejścia oraz wyjścia audio.
3. **Uwierzytelnione REST API (`/api/v1/voice/*`) i diagnostyka**:
   - Endpointy `/status`, `/settings`, `/session/start`, `/session/stop`, `/interrupt`, `/speak`, `/utterance` wymagają tokenu sesyjnego na `127.0.0.1`.
   - `core/diagnostics.py` raportuje rzeczywisty stan `voice_microphone`, `voice_stt` i `voice_tts` bez aktywowania mikrofonu.

## Konsekwencje
- Brak ciężkich obowiązkowych zależności; pełna testowalność w środowiskach headless (Linux CI/cloud) przez wstrzykiwane adaptery mockujące.
- Gotowy kontrakt pod interfejs push-to-talk i ustawienia głosu w aplikacji desktopowej.
