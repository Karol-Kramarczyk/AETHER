"""Test na żywo: głośnik, mikrofon, STT, silniki głosu, tryb uśpienia, Wake Word, OCR, dokumenty i kamera.

Uruchom:  backend\\.venv\\Scripts\\python.exe scripts\\media_diagnostics.py [--camera] [--offline]

Odtwarza dźwięk i na kilkanaście sekund otwiera mikrofon (dźwięk zostaje w RAM).
Kamera jest otwierana tylko z flagą --camera. Do sieci trafiają wyłącznie krótkie zdania testowe:
do Microsoft Edge TTS oraz, jeśli w AETHER jest zapisany klucz, do Gemini TTS. ElevenLabs dostaje tylko prośbę
o listę głosów. Z flagą --offline test działa bez sieci. Klucze są odczytywane, ale nigdy wypisywane.
"""

from __future__ import annotations

import io
import os
import random
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from aether.config.secrets import SecretStore  # noqa: E402
from aether.config.settings import default_data_dir  # noqa: E402
from aether.database.sqlite_store import SQLiteStore  # noqa: E402
from aether.voice.audio_input import LocalAudioInput  # noqa: E402
from aether.voice.audio_output import LocalAudioOutput  # noqa: E402
from aether.voice.cloud_tts import CloudTTSError, ElevenLabsTTS, GeminiTTS  # noqa: E402
from aether.voice.controller import VoiceEngine  # noqa: E402
from aether.voice.neural_tts import NeuralTTSEngine  # noqa: E402
from aether.voice.piper_tts_engine import PiperTTS  # noqa: E402
from aether.voice.segmenter import pcm16_to_wav, rms_pcm16  # noqa: E402
from aether.voice.standby import WAKE_PROMPT, recognize_wake_phrase  # noqa: E402
from aether.voice.stt import FasterWhisperSTTEngine  # noqa: E402
from aether.voice.tts import LocalTTSEngine  # noqa: E402
from aether.voice.tts_router import TTSRouter  # noqa: E402
from aether.voice.xtts_local import XttsLocalTTS  # noqa: E402

results: list[tuple[str, str, str]] = []


def report(module: str, ok: bool | None, note: str) -> None:
    status = "OK" if ok else ("UWAGA" if ok is None else "BŁĄD")
    results.append((module, status, note))
    print(f"[{status}] {module}: {note}", flush=True)


def play_from_other_voice(text: str, voice_id: str) -> None:
    """Simulates the user: plays speech outside the engine so that its microphone can hear it."""
    speech = LocalTTSEngine().synthesize(text, voice_id=voice_id, speech_rate=1.0, volume=1.0)
    LocalAudioOutput().play(speech.audio_bytes or b"", sample_rate=speech.sample_rate or 22050, volume=1.0)


def clap_pcm() -> bytes:
    rng = random.Random(7)
    rate = 22050
    samples = [0.0] * int(rate * 1.2)
    for start_ms in (300, 620):
        start = int(rate * start_ms / 1000)
        for i in range(int(rate * 0.045)):
            samples[start + i] = rng.uniform(-1, 1) * (1 - i / (rate * 0.045))
    return struct.pack(f"<{len(samples)}h", *(int(s * 32000) for s in samples))


def silence_after_interrupt(engine: VoiceEngine) -> tuple[bool, float]:
    """Interrupt running playback; returns (silent, milliseconds until the speaker stopped)."""
    limit = time.monotonic() + 8
    while not engine._audio_output.playing and time.monotonic() < limit:
        time.sleep(0.01)
    time.sleep(0.8)
    was_playing = engine._audio_output.playing
    stop = time.monotonic()
    engine.interrupt()
    while engine._audio_output.playing and time.monotonic() - stop < 3:
        time.sleep(0.002)
    return was_playing and not engine._audio_output.playing, 1000 * (time.monotonic() - stop)


def check_edge_tts(store: SQLiteStore) -> None:
    neural = NeuralTTSEngine()
    if not neural.installed():
        report("Edge TTS (Neural)", False, 'brak pakietu — zainstaluj: pip install -e "backend[media]"')
        return
    started = time.monotonic()
    speech = neural.synthesize(
        "Cześć, tu Marek. Tak brzmi nowy głos.", voice_id="pl-PL-MarekNeural", speech_rate=1.0, volume=1.0
    )
    total = time.monotonic() - started
    if speech.engine != "edge-tts":
        report("Edge TTS (Neural)", None, f"usługa niedostępna, zadziałał zapas: {speech.engine}")
        return
    played = LocalAudioOutput().play(speech.audio_bytes or b"", sample_rate=speech.sample_rate or 24000, volume=1.0)
    report("Edge TTS (Neural)", played, f"pl-PL-MarekNeural, pierwszy fragment po "
           f"{1000 * (neural.last_first_chunk_seconds or 0):.0f} ms, całe zdanie po {1000 * total:.0f} ms")

    engine = VoiceEngine(store, tts_engine=neural)
    engine.speak(
        "To zdanie zostanie zaraz przerwane, zanim wybrzmi do samego końca. Tego już nie usłyszysz.",
        voice_id="pl-PL-MarekNeural",
        wait=False,
    )
    silent, ms = silence_after_interrupt(engine)
    time.sleep(0.6)  # the queued second sentence must stay silent, too
    report("Edge TTS: przerwanie", silent and not engine._audio_output.playing, f"cisza po {ms:.0f} ms, kolejka skasowana")


def check_tts_engines(store: SQLiteStore, online: bool) -> None:
    """Piper, Gemini and ElevenLabs; keys and downloaded voices are the ones saved in AETHER."""
    data_dir = Path(os.environ.get("AETHER_DATA_DIR") or default_data_dir())
    secret = SecretStore(data_dir / "secrets").get_secret
    tts = TTSRouter(
        gemini=GeminiTTS(store, secret), elevenlabs=ElevenLabsTTS(store, secret),
        piper=PiperTTS(data_dir / "models" / "piper"), xtts=XttsLocalTTS(store),
    )

    def speak(module: str, voice_id: str, engine: str) -> None:
        started = time.monotonic()
        speech = tts.synthesize("Dzień dobry, to krótki test głosu.", voice_id=voice_id, speech_rate=1.0, volume=1.0)
        ok = speech.engine == engine
        report(module, ok or None, f"{voice_id}, zdanie po {time.monotonic() - started:.1f} s" if ok
               else f"zadziałał głos zapasowy {speech.engine}: {tts.problem(engine) or 'brak głosu'}")

    installed = [voice["id"] for voice in tts.piper.catalog() if voice["installed"]]
    if not tts.piper.package_installed():
        report("Piper (offline)", None, "brak pakietu piper-tts w backend\\.venv")
    elif not installed:
        report("Piper (offline)", None, "pakiet działa; pobierz głos w Settings → Głos i Audio → Silniki głosu")
    else:
        speak("Piper (offline)", f"piper:{installed[0]}", "piper")

    clone = tts.xtts.status()
    if not clone["online"]:
        report("Lokalny klon XTTS-v2 (offline)", None, f"opcjonalny; serwer {clone['url']} jest wyłączony")
    else:
        speak("Lokalny klon XTTS-v2 (offline)", tts.xtts.voice_id, tts.xtts.id)

    if not tts.gemini.has_key():
        report("Gemini TTS (chmura)", None, tts.gemini.missing())
    elif online:
        models = tts.gemini.discover_models()
        report("Gemini TTS: modele", bool(models) or None, ", ".join(models) or "konto nie ma modeli TTS")
        if models:
            speak("Gemini TTS (chmura)", tts.gemini.voices()[0].id, "gemini")
    if not tts.elevenlabs.has_key():
        report("ElevenLabs (chmura)", None, "opcjonalny; brak klucza")
    elif online:
        try:
            report("ElevenLabs (chmura)", True, f"głosy na koncie: {len(tts.elevenlabs.discover_voices())}")
        except CloudTTSError as exc:
            report("ElevenLabs (chmura)", False, str(exc))


def check_standby_recognition() -> None:
    """The recognizer alone, without a microphone: one phrase that wakes AETHER and one that must not."""
    stt = FasterWhisperSTTEngine()
    capability = stt.capability()
    if not capability.available:
        report("Tryb uśpienia: rozpoznawanie", False, capability.reason or "brak lokalnego STT")
        return
    heard = []
    for phrase, expected in (("Hej AETHER!", True), ("Hej, co jest dzisiaj na obiad?", False)):
        speech = LocalTTSEngine().synthesize(phrase, voice_id="pl-PL-aether-calm", speech_rate=1.0, volume=1.0)
        rate = speech.sample_rate or 22050
        started = time.monotonic()
        text, matched = recognize_wake_phrase(
            speech.audio_bytes or b"",
            lambda pcm, rate=rate: stt.transcribe(
                pcm16_to_wav(pcm, rate), mime_type="audio/wav", wake_prompt=WAKE_PROMPT
            ).transcript,
        )
        heard.append((matched == expected, f"„{text}” → {'wybudza' if matched else 'nie wybudza'}"
                      f" ({time.monotonic() - started:.1f} s)"))
    report("Tryb uśpienia: rozpoznawanie", all(ok for ok, _ in heard), "; ".join(note for _, note in heard))


def check_audio(store: SQLiteStore) -> None:
    engine = VoiceEngine(store)
    engine.update_settings(default_voice_id="pl-PL-aether-neutral")  # the rest of the test stays offline
    status = engine.get_status()
    mic = LocalAudioInput()
    levels: list[tuple[float, float]] = []
    mic.set_consumer(lambda block: levels.append((time.monotonic(), rms_pcm16(block))))
    mic_ok = mic.start()
    time.sleep(1.2)
    started = time.monotonic()
    spoken = engine.speak("Dzień dobry! Tu AETHER. Sprawdzam polską mowę, głośnik i mikrofon.", volume=1.0)
    ended = time.monotonic()
    mic.release()
    report("Głośnik + SAPI5", spoken["spoken"], f"{status['audio_output_device']}, {ended - started:.1f} s mowy, "
           + (spoken["status"]["last_error"] or status["tts_engine"]["reason"]))
    quiet = sorted(v for t, v in levels if t < started - 0.1)
    loud = [v for t, v in levels if started < t < ended]
    if not mic_ok or not loud:
        report("Mikrofon", False, mic.availability_reason() or "brak danych z mikrofonu")
        return
    report("Mikrofon", True, f"{status['audio_input_device']}, tło {quiet[len(quiet) // 2]:.3f}, "
           f"podczas mowy maks. {max(loud):.3f}")

    engine.speak("To zdanie zostanie zaraz przerwane, zanim zdąży wybrzmieć do samego końca.", wait=False)
    silent, ms = silence_after_interrupt(engine)
    report("Przerwanie mowy", silent, f"cisza po {ms:.0f} ms")

    engine.start_session()
    time.sleep(0.5)
    play_from_other_voice("Otwórz kalkulator i sprawdź pogodę.", "pl-PL-aether-calm")
    deadline = time.monotonic() + 12
    while engine.get_status()["transcript_seq"] == 0 and time.monotonic() < deadline:
        time.sleep(0.1)
    status = engine.get_status()
    engine.stop_session()
    heard = status["last_transcript"]
    report("STT + Push-to-Talk", bool(heard) or None, f"usłyszano: „{heard}”" if heard
           else status["last_error"] or "mikrofon nie usłyszał głośnika — powiedz coś w aplikacji")

    def wait_for_wake(source: str, action: threading.Thread) -> bool:
        time.sleep(0.8)
        action.start()
        limit = time.monotonic() + 5
        while time.monotonic() < limit:
            event = engine.get_status()["last_wake_event"]
            if event and event["source"] == source:
                return True
            time.sleep(0.05)
        return False

    if status["wake_word_engine"]["available"]:
        engine.update_settings(wake_word_enabled=True)
        ok = wait_for_wake("wake_word", threading.Thread(
            target=play_from_other_voice, args=("Hej AETHER!", "pl-PL-aether-neutral")))
        engine.stop_session()
        engine.update_settings(wake_word_enabled=False)
        report("Wake Word", ok or None, "„Hej AETHER” wykryte przez mikrofon" if ok
               else "silnik działa, ale nagranie z głośnika nie zostało wykryte — spróbuj głosem")
    else:
        report("Wake Word", False, status["wake_word_engine"]["reason"])

    standby = engine.get_status()["standby"]
    if standby["available"]:
        engine.set_standby(True)
        ok = wait_for_wake("standby", threading.Thread(
            target=play_from_other_voice, args=("Hej AETHER!", "pl-PL-aether-neutral")))
        last = engine.get_status()["standby"]["last_phrase"]
        engine.stop_session()
        engine.set_standby(False)
        report("Tryb uśpienia: mikrofon", ok or None, "„Hej AETHER” wykryte przez mikrofon" if ok
               else f"nie wykryto nagrania z głośnika (usłyszano: „{last or 'nic'}”) — użyj „Testuj wybudzanie”")
    else:
        report("Tryb uśpienia: mikrofon", False, standby["reason"] or "niedostępny")

    time.sleep(1.0)
    engine.update_settings(double_clap_enabled=True, clap_sensitivity=0.9)
    ok = wait_for_wake("double_clap", threading.Thread(
        target=lambda: LocalAudioOutput().play(clap_pcm(), sample_rate=22050, volume=1.0)))
    engine.emergency_stop()
    status = engine.get_status()
    report("Double Clap", ok or None, "dwa klaśnięcia wykryte przez mikrofon" if ok
           else "detektor nasłuchuje, ale głośnik nie odtworzył klaśnięcia dość ostro — klaśnij dwa razy w aplikacji")
    report("Kill-Switch głosu", not status["wake_monitor_active"] and engine._audio_input.released,
           "mikrofon zamknięty, nasłuch wstrzymany")


def check_ocr() -> None:
    from PIL import Image, ImageDraw, ImageFont

    from aether.vision.ocr import LocalOCREngine

    engine = LocalOCREngine()
    if not engine.is_available():
        report("OCR", False, engine.availability_reason() or "niedostępny")
        return
    image = Image.new("RGB", (1100, 160), "white")
    fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "segoeui.ttf"
    expected = "Zażółć gęślą jaźń — błąd połączenia 503"
    ImageDraw.Draw(image).text((30, 45), expected, fill="black", font=ImageFont.truetype(str(fonts), 44))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    result = engine.extract_text(buffer.getvalue())
    report("OCR", "gęślą" in result.text and "503" in result.text,
           f"odczytano: „{result.text}” (pewność {result.confidence:.0%})" if result.text else str(result.reason))


def check_documents() -> None:
    from aether.documents.extractor import extract_document

    # Minimal one-page PDF with a text layer.
    stream = b"BT /F1 24 Tf 72 700 Td (AETHER test PDF) Tj ET"
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    pdf, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj%s endobj\n" % (number, body)
    xref = len(pdf)
    pdf += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    pdf += b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref
    started = time.monotonic()
    try:
        text = extract_document("test.pdf", pdf).text
        report("Dokumenty (PDF)", "AETHER test PDF" in text, f"odczyt lokalny w {time.monotonic() - started:.1f} s")
    except ValueError as exc:
        report("Dokumenty (PDF)", False, str(exc))


def check_camera(open_camera: bool) -> None:
    from aether.camera.adapter import CaptureConfig, OpenCVCameraAdapter

    camera = OpenCVCameraAdapter(models_dir=Path(os.environ.get("AETHER_DATA_DIR") or default_data_dir()) / "models")
    modes = {
        "AetherSpace": CaptureConfig(width=960, height=540, fps=30, num_hands=2, preview=True),
        "Hand Steering": CaptureConfig(),
    }
    reason = camera.availability_reason()
    if reason or not open_camera:
        for name in modes:
            report(name, reason is None, reason or "pakiety i model gotowe; kamera wyłączona (test: --camera)")
        return
    # Opening the second mode right after the first also proves that the device was released.
    for name, config in modes.items():
        try:
            opened = camera.open(config)
            frames = hands = 0
            started = time.monotonic()
            while opened and time.monotonic() - started < 3:
                frame = camera.read()
                if frame is None:
                    continue
                frames += 1
                hands += bool(frame.hands)
            report(name, opened and frames > 0, camera.open_error() or f"{frames / 3:.0f} klatek/s, klatki z dłonią: {hands}")
        finally:
            camera.close()


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        store = SQLiteStore(Path(tmp) / "diagnostics.db")
        store.initialize()
        online = "--offline" not in sys.argv
        steps = [check_ocr, check_documents, lambda: check_camera("--camera" in sys.argv), check_standby_recognition]
        steps.append(lambda: check_tts_engines(store, online))
        if online:
            steps.append(lambda: check_edge_tts(store))
        steps.append(lambda: check_audio(store))
        for step in steps:
            try:
                step()
            except Exception as exc:
                report(getattr(step, "__name__", "test"), False, f"{type(exc).__name__}: {exc}")
    width = max(len(module) for module, _, _ in results)
    print("\nPodsumowanie")
    for module, status, note in results:
        print(f"  {module:<{width}}  {status:<6}  {note}")
    return 1 if any(status == "BŁĄD" for _, status, _ in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
