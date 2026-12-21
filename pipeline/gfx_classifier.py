"""선택적 GFX CNN 드라이브 계열 분류기.

`mcomunita/gfx-classifier`의 FxNet 구조와 mel 전처리를 현대 PyTorch 환경에
맞게 어댑트했다. 출력은 FX150 자동 매핑값이 아니라 실험적 근거일 뿐이다.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

from pipeline.reference_metrics import ReferenceAnalysisError, decode_audio
from schemas import GfxClassification, GfxClassScore

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_PATH = ROOT / "models" / "gfx_fxnet_mono_disc_state_dict.pt"

GFX_LABELS = [
    "808",
    "BD2",
    "BMF",
    "DPL",
    "DS1",
    "FFC",
    "MGS",
    "OD1",
    "RAT",
    "RBM",
    "SD1",
    "TS9",
    "VTB",
]

MODEL_NAME = "gfx-classifier/FxNet mono-discrete (20201027)"
SOURCE_REVISION = "269e75d3417251406646621bee323c2192dc2483"
MODEL_REVISION = "8ec68b7e3c498d77c4095c4d5376485f88107680"
CAVEAT = (
    "2초 단일 기타 샘플로 학습된 13종 드라이브 연구 모델입니다. "
    "전체 믹스·복합 체인·FX150 모델 식별 또는 파라미터 복원 결과가 아닙니다."
)


class GfxClassifierError(RuntimeError):
    """모델 준비 또는 추론 실패."""


def configured_model_path() -> Path:
    raw = os.getenv("GFX_MODEL_PATH", "").strip()
    return Path(raw).expanduser() if raw else DEFAULT_MODEL_PATH


def is_gfx_available() -> bool:
    return configured_model_path().is_file()


def _hz_to_mel(frequencies: np.ndarray) -> np.ndarray:
    frequencies = np.asarray(frequencies, dtype=np.float64)
    f_sp = 200.0 / 3.0
    mels = frequencies / f_sp
    min_log_hz = 1000.0
    min_log_mel = min_log_hz / f_sp
    logstep = np.log(6.4) / 27.0
    mask = frequencies >= min_log_hz
    mels[mask] = min_log_mel + np.log(frequencies[mask] / min_log_hz) / logstep
    return mels


def _mel_to_hz(mels: np.ndarray) -> np.ndarray:
    mels = np.asarray(mels, dtype=np.float64)
    f_sp = 200.0 / 3.0
    frequencies = f_sp * mels
    min_log_hz = 1000.0
    min_log_mel = min_log_hz / f_sp
    logstep = np.log(6.4) / 27.0
    mask = mels >= min_log_mel
    frequencies[mask] = min_log_hz * np.exp(
        logstep * (mels[mask] - min_log_mel)
    )
    return frequencies


def _mel_filter_bank(
    *,
    sr: int = 22050,
    n_fft: int = 1024,
    n_mels: int = 128,
) -> np.ndarray:
    """librosa 0.8 기본 Slaney mel filter와 같은 정의."""
    fft_freqs = np.linspace(0.0, sr / 2.0, 1 + n_fft // 2)
    mel_min, mel_max = _hz_to_mel(np.array([0.0, sr / 2.0]))
    mel_points = np.linspace(mel_min, mel_max, n_mels + 2)
    mel_freqs = _mel_to_hz(mel_points)
    ramps = mel_freqs[:, None] - fft_freqs[None, :]
    fdiff = np.diff(mel_freqs)
    lower = -ramps[:-2] / fdiff[:-1, None]
    upper = ramps[2:] / fdiff[1:, None]
    weights = np.maximum(0.0, np.minimum(lower, upper))
    weights *= (2.0 / (mel_freqs[2:] - mel_freqs[:-2]))[:, None]
    return weights.astype(np.float32)


def mel_spectrogram(samples: np.ndarray):
    """2초/22.05kHz mono 배열을 ``(1, 128, 87)`` tensor로 변환."""
    try:
        import torch
    except ImportError as exc:
        raise GfxClassifierError("GFX 분류에는 PyTorch가 필요합니다.") from exc

    expected = 2 * 22050
    if samples.size != expected:
        raise GfxClassifierError(
            f"GFX 입력은 정확히 {expected} samples(2초)여야 합니다."
        )
    waveform = torch.from_numpy(samples.astype(np.float32, copy=False))
    window = torch.hann_window(1024, periodic=True)
    spectrum = torch.stft(
        waveform,
        n_fft=1024,
        hop_length=512,
        win_length=1024,
        window=window,
        center=True,
        pad_mode="constant",
        return_complex=True,
    ).abs().pow(2.0)
    filters = torch.from_numpy(_mel_filter_bank())
    mel = filters @ spectrum
    if tuple(mel.shape) != (128, 87):
        raise GfxClassifierError(f"예상하지 못한 mel shape: {tuple(mel.shape)}")
    return mel.unsqueeze(0)


def _build_model():
    try:
        import torch.nn as nn
        import torch.nn.functional as functional
    except ImportError as exc:
        raise GfxClassifierError("GFX 분류에는 PyTorch가 필요합니다.") from exc

    class FxNet(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.conv1 = nn.Conv2d(1, 6, 5)
            self.batchNorm1 = nn.BatchNorm2d(6)
            self.conv2 = nn.Conv2d(6, 12, 5)
            self.batchNorm2 = nn.BatchNorm2d(12)
            self.fc1 = nn.Linear(12 * 29 * 18, 120)
            self.batchNorm3 = nn.BatchNorm1d(120)
            self.fc2 = nn.Linear(120, 60)
            self.batchNorm4 = nn.BatchNorm1d(60)
            self.out = nn.Linear(60, len(GFX_LABELS))

        def forward(self, tensor):
            tensor = functional.max_pool2d(
                functional.relu(self.batchNorm1(self.conv1(tensor))), 2
            )
            tensor = functional.max_pool2d(
                functional.relu(self.batchNorm2(self.conv2(tensor))), 2
            )
            tensor = tensor.reshape(-1, 12 * 29 * 18)
            tensor = functional.relu(self.batchNorm3(self.fc1(tensor)))
            tensor = functional.relu(self.batchNorm4(self.fc2(tensor)))
            return self.out(tensor)

    return FxNet()


@lru_cache(maxsize=2)
def _load_model(path: Path):
    try:
        import torch
    except ImportError as exc:
        raise GfxClassifierError("GFX 분류에는 PyTorch가 필요합니다.") from exc
    if not path.is_file():
        raise GfxClassifierError(
            "GFX 모델이 없습니다. `python scripts/setup_gfx_classifier.py`를 실행하세요."
        )
    try:
        try:
            payload = torch.load(path, map_location="cpu", weights_only=True)
        except TypeError:
            payload = torch.load(path, map_location="cpu")
    except Exception as exc:
        raise GfxClassifierError(f"GFX 모델 로드 실패: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("state_dict"), dict):
        raise GfxClassifierError("GFX 모델 파일 형식이 올바르지 않습니다.")
    if list(payload.get("labels") or []) != GFX_LABELS:
        raise GfxClassifierError("GFX 모델 라벨 순서가 현재 코드와 다릅니다.")
    model = _build_model()
    model.load_state_dict(payload["state_dict"], strict=True)
    model.eval()
    return model


def classify_gfx(
    path: str | Path,
    *,
    max_windows: int = 3,
    model_path: Optional[str | Path] = None,
) -> GfxClassification:
    try:
        import torch
    except ImportError as exc:
        raise GfxClassifierError("GFX 분류에는 PyTorch가 필요합니다.") from exc

    try:
        channels = decode_audio(path, sr=22050, max_seconds=6.0)
    except ReferenceAnalysisError as exc:
        raise GfxClassifierError(str(exc)) from exc
    mono = ((channels[0] + channels[1]) / 2.0).astype(np.float32)
    window_n = 2 * 22050
    if mono.size < window_n:
        raise GfxClassifierError("GFX 분류에는 최소 2초 이상의 음원이 필요합니다.")
    count = min(max_windows, max(1, mono.size // window_n))
    starts = np.linspace(0, mono.size - window_n, num=count, dtype=int)
    batch = torch.stack(
        [mel_spectrogram(mono[start : start + window_n]) for start in starts]
    )
    model = _load_model(Path(model_path) if model_path else configured_model_path())
    with torch.inference_mode():
        probabilities = torch.softmax(model(batch), dim=1).mean(dim=0)
    values, indices = torch.topk(probabilities, k=min(3, len(GFX_LABELS)))
    scores = [
        GfxClassScore(
            label=GFX_LABELS[int(index)],
            confidence=float(value),
        )
        for value, index in zip(values.tolist(), indices.tolist())
    ]
    return GfxClassification(
        model_name=MODEL_NAME,
        windows=count,
        top=scores,
        caveat=CAVEAT,
    )


def try_classify_gfx(
    path: str | Path,
) -> tuple[Optional[GfxClassification], Optional[str]]:
    if not is_gfx_available():
        return None, (
            "GFX 실험 모델 미설치: `python scripts/setup_gfx_classifier.py` 실행 시 "
            "드라이브 계열 근거를 추가할 수 있습니다."
        )
    try:
        return classify_gfx(path), None
    except GfxClassifierError as exc:
        return None, str(exc)


def format_gfx_evidence(result: GfxClassification) -> str:
    labels = ", ".join(
        f"{item.label} {item.confidence:.0%}" for item in result.top
    )
    return (
        f"실험적 GFX CNN(전체 믹스): {labels}. "
        "FX150 이펙트명이나 파라미터로 직접 변환하지 마세요."
    )
