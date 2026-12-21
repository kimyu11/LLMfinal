"""gfx-classifier 선택 경로 테스트."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import torch

from pipeline.gfx_classifier import (
    GFX_LABELS,
    _build_model,
    classify_gfx,
    mel_spectrogram,
)


def _write_wav(path: Path, *, seconds: float = 2.0, sr: int = 22050) -> None:
    time = np.arange(int(sr * seconds), dtype=np.float64) / sr
    signal = 0.25 * np.sin(2 * np.pi * 220.0 * time)
    stereo = np.stack([signal, signal], axis=1)
    pcm = np.clip(stereo * 32767, -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sr)
        wav.writeframes(pcm.tobytes())


def test_gfx_mel_shape_matches_original_training_contract():
    time = np.arange(2 * 22050, dtype=np.float64) / 22050
    samples = (0.25 * np.sin(2 * np.pi * 220.0 * time)).astype(np.float32)
    mel = mel_spectrogram(samples)
    assert tuple(mel.shape) == (1, 128, 87)
    assert torch.isfinite(mel).all()


def test_gfx_classifier_loads_safe_state_dict(tmp_path: Path):
    model_path = tmp_path / "model.pt"
    model = _build_model()
    torch.save(
        {
            "state_dict": model.state_dict(),
            "labels": list(GFX_LABELS),
        },
        model_path,
    )
    audio = tmp_path / "tone.wav"
    _write_wav(audio)

    result = classify_gfx(audio, model_path=model_path, max_windows=1)

    assert result.windows == 1
    assert len(result.top) == 3
    assert all(item.label in GFX_LABELS for item in result.top)
    assert all(0.0 <= item.confidence <= 1.0 for item in result.top)
    assert "FX150" in result.caveat
