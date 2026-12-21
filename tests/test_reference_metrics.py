"""ToneForge 기반 로컬 정량 측정 테스트."""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

from pipeline.reference_metrics import (
    analyze_reference_metrics,
    format_reference_evidence,
)


def _write_stereo_wav(
    path: Path,
    *,
    left_hz: float,
    right_hz: float,
    seconds: float = 2.0,
    sr: int = 16000,
) -> None:
    time = np.arange(int(sr * seconds), dtype=np.float64) / sr
    left = 0.3 * np.sin(2 * np.pi * left_hz * time)
    right = 0.3 * np.sin(2 * np.pi * right_hz * time)
    interleaved = np.stack([left, right], axis=1)
    pcm = np.clip(interleaved * 32767, -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sr)
        wav.writeframes(pcm.tobytes())


def test_reference_metrics_are_finite_and_structured(tmp_path: Path):
    audio = tmp_path / "tone.wav"
    _write_stereo_wav(audio, left_hz=440.0, right_hz=440.0)

    metrics = analyze_reference_metrics(audio)

    assert 400 <= metrics.spectral_centroid_hz <= 500
    assert metrics.rolloff95_hz > 0
    assert metrics.stereo_side_minus_mid_db is not None
    assert metrics.stereo_side_minus_mid_db <= -100
    assert len(metrics.octave_bands_db) == 8
    assert all(
        math.isfinite(value) for value in metrics.octave_bands_db.values()
    )
    assert "전체 믹스" in format_reference_evidence(metrics)


def test_reference_metrics_stereo_width_uses_real_side_channel(tmp_path: Path):
    audio = tmp_path / "wide.wav"
    _write_stereo_wav(audio, left_hz=440.0, right_hz=880.0)

    metrics = analyze_reference_metrics(audio)

    assert metrics.stereo_side_minus_mid_db is not None
    assert metrics.stereo_side_minus_mid_db > -20
