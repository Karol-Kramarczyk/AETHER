"""Tests for Module 3: Local CPU Wake Word and deterministic Double Clap Detector."""

from __future__ import annotations

import base64
import math
import struct
from pathlib import Path

from fastapi.testclient import TestClient

from aether.api.server import create_app
from aether.config.settings import load_settings
from aether.voice.clap_detector import DoubleClapConfig, DoubleClapDetector

TEST_TOKEN = "aether_wake_clap_test_token_0123456789"
BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _make_synthetic_signal(
    *,
    duration_ms: int = 1600,
    sample_rate: int = 16000,
    claps_ms: tuple[int, ...] = (),
    clap_width_ms: int = 35,
    clap_amp: float = 0.88,
    bg_noise_amp: float = 0.005,
    sustained_amp: float = 0.0,
) -> list[float]:
    total = int(sample_rate * duration_ms / 1000)
    samples = [bg_noise_amp * math.sin(2.0 * math.pi * 110.0 * i / sample_rate) for i in range(total)]

    if sustained_amp > 0.0:
        # Simulate continuous loud speech/tone from 200ms to 1000ms.
        s0 = int(sample_rate * 0.2)
        s1 = int(sample_rate * 1.0)
        for i in range(s0, min(s1, total)):
            samples[i] = sustained_amp * math.sin(2.0 * math.pi * 440.0 * i / sample_rate)

    for start_ms in claps_ms:
        i0 = int(sample_rate * start_ms / 1000)
        width = int(sample_rate * clap_width_ms / 1000)
        for k in range(width):
            idx = i0 + k
            if 0 <= idx < total:
                env = math.exp(-3.2 * (k / max(1, width)))
                # Alternating sign burst mimics crisp broadband hand clap impulse.
                carrier = 1.0 if (k % 2 == 0) else -1.0
                samples[idx] = max(-1.0, min(1.0, clap_amp * env * carrier))
    return samples


def _floats_to_pcm16(samples: list[float]) -> bytes:
    clamped = [max(-32768, min(32767, int(s * 32767.0))) for s in samples]
    return struct.pack(f"<{len(clamped)}h", *clamped)


def test_double_clap_detector_accepts_valid_double_clap_and_rejects_false_positives() -> None:
    # 1. Valid double clap (280 ms apart) -> detected!
    det = DoubleClapDetector(DoubleClapConfig(sensitivity=0.6))
    wave_ok = _make_synthetic_signal(claps_ms=(240, 520))
    assert det.process_samples(wave_ok) is True

    # 2. Single clap -> False
    det_single = DoubleClapDetector(DoubleClapConfig(sensitivity=0.6))
    assert det_single.process_samples(_make_synthetic_signal(claps_ms=(300,))) is False

    # 3. Two spikes too close (60 ms < 150 ms min_gap) -> False (echo rejection)
    det_close = DoubleClapDetector(DoubleClapConfig(sensitivity=0.6))
    assert det_close.process_samples(_make_synthetic_signal(claps_ms=(300, 360))) is False

    # 4. Two claps too far apart (900 ms > 600 ms max_gap) -> False
    det_far = DoubleClapDetector(DoubleClapConfig(sensitivity=0.6))
    assert det_far.process_samples(_make_synthetic_signal(duration_ms=1800, claps_ms=(200, 1100))) is False

    # 5. Sustained loud speech/tone (800 ms duration) -> False (must NOT trigger!)
    det_speech = DoubleClapDetector(DoubleClapConfig(sensitivity=0.6))
    assert det_speech.process_samples(_make_synthetic_signal(sustained_amp=0.65)) is False

    # 6. Quiet background noise -> False
    det_quiet = DoubleClapDetector(DoubleClapConfig(sensitivity=0.6))
    assert det_quiet.process_samples(_make_synthetic_signal(claps_ms=())) is False

    # 7. PCM16 bytes interface works identically
    det_pcm = DoubleClapDetector(DoubleClapConfig(sensitivity=0.6))
    assert det_pcm.process_pcm16(_floats_to_pcm16(wave_ok)) is True


def test_voice_engine_wake_word_and_double_clap_default_off_and_trigger_listening_when_enabled(
    tmp_path: Path,
) -> None:
    settings = load_settings(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        session_token=TEST_TOKEN,
    )
    app = create_app(settings)

    with TestClient(app, base_url=BASE_URL) as client:
        # Defaults strictly OFF on fresh startup.
        st0 = client.get("/api/v1/voice/status", headers=AUTH_HEADERS).json()
        assert st0["wake_word_enabled"] is False
        assert st0["double_clap_enabled"] is False
        assert st0["session_active"] is False
        assert st0["state"] == "idle"

        pcm_b64 = base64.b64encode(
            _floats_to_pcm16(_make_synthetic_signal(claps_ms=(240, 540)))
        ).decode("ascii")

        # While double_clap_enabled=False, feeding double clap does NOT wake AETHER.
        chk0 = client.post(
            "/api/v1/voice/wake-check",
            json={"audio_pcm16_base64": pcm_b64},
            headers=AUTH_HEADERS,
        ).json()
        assert chk0["triggered"] is False
        assert chk0["status"]["state"] == "idle"

        # Enable Double Clap in Settings -> feeding double clap transitions Orb to listening!
        upd = client.post(
            "/api/v1/voice/settings",
            json={"double_clap_enabled": True, "clap_sensitivity": 0.65},
            headers=AUTH_HEADERS,
        ).json()
        assert upd["double_clap_enabled"] is True

        chk1 = client.post(
            "/api/v1/voice/wake-check",
            json={"audio_pcm16_base64": pcm_b64},
            headers=AUTH_HEADERS,
        ).json()
        assert chk1["triggered"] is True
        assert chk1["source"] == "double_clap"
        assert chk1["status"]["session_active"] is True
        assert chk1["status"]["state"] == "listening"
        assert chk1["status"]["last_wake_event"]["source"] == "double_clap"
