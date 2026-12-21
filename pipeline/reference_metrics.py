"""로컬 음원 정량 측정.

ToneForge ``reference_analysis.py``의 "전체 믹스에서 측정 가능한 값만 근거로
사용한다"는 설계를 ToneLens에 맞게 어댑트했다. 장비명이나 FX150 파라미터를
생성하지 않으며, 최종 장비 매핑은 기존 검증 파이프라인만 담당한다.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Optional

import numpy as np

from schemas import ReferenceMetrics

ANALYSIS_SR = 16000
MAX_SECONDS = 20.0
NFFT = 4096
MAX_FRAMES = 32

CAVEATS = [
    "전체 믹스를 측정하므로 베이스·킥·보컬이 기타 대역에 섞일 수 있습니다.",
    "스펙트럼 수치는 앰프·페달 모델을 직접 식별하지 않으며 ToneIntent 보조 근거로만 사용합니다.",
]


class ReferenceAnalysisError(RuntimeError):
    """로컬 디코딩 또는 정량 측정 실패."""


def ffmpeg_path() -> Optional[str]:
    return (
        os.getenv("TONELENS_FFMPEG", "").strip()
        or os.getenv("TONEFORGE_FFMPEG", "").strip()
        or shutil.which("ffmpeg")
    )


def _resample(channels: np.ndarray, source_sr: int, target_sr: int) -> np.ndarray:
    if source_sr == target_sr:
        return channels.astype(np.float32, copy=False)
    if source_sr <= 0 or channels.shape[1] == 0:
        raise ReferenceAnalysisError("오디오 샘플레이트 또는 길이가 올바르지 않습니다.")
    target_n = max(1, int(round(channels.shape[1] * target_sr / source_sr)))
    old_x = np.linspace(0.0, 1.0, channels.shape[1], endpoint=False)
    new_x = np.linspace(0.0, 1.0, target_n, endpoint=False)
    return np.vstack(
        [np.interp(new_x, old_x, channel) for channel in channels]
    ).astype(np.float32)


def _decode_wav(path: Path, *, sr: int, max_seconds: float) -> np.ndarray:
    try:
        with wave.open(str(path), "rb") as wav:
            channels_n = wav.getnchannels()
            source_sr = wav.getframerate()
            sample_width = wav.getsampwidth()
            frame_n = min(wav.getnframes(), int(source_sr * max_seconds))
            raw = wav.readframes(frame_n)
    except (wave.Error, OSError) as exc:
        raise ReferenceAnalysisError(f"WAV 디코딩 실패: {exc}") from exc

    if channels_n not in (1, 2):
        raise ReferenceAnalysisError("로컬 WAV 분석은 mono/stereo만 지원합니다.")
    dtype_scale = {
        1: (np.uint8, 128.0),
        2: ("<i2", 32768.0),
        4: ("<i4", 2147483648.0),
    }
    if sample_width not in dtype_scale:
        raise ReferenceAnalysisError(
            f"{sample_width * 8}bit WAV는 ffmpeg가 있어야 분석할 수 있습니다."
        )
    dtype, scale = dtype_scale[sample_width]
    data = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    if sample_width == 1:
        data -= 128.0
    if data.size < channels_n:
        raise ReferenceAnalysisError("분석할 오디오 샘플이 없습니다.")
    data = data[: data.size - (data.size % channels_n)]
    frames = data.reshape(-1, channels_n).T / scale
    if channels_n == 1:
        frames = np.vstack([frames, frames])
    return _resample(frames, source_sr, sr)


def _decode_ffmpeg(path: Path, *, sr: int, max_seconds: float) -> np.ndarray:
    exe = ffmpeg_path()
    if not exe:
        raise ReferenceAnalysisError(
            "압축 음원 로컬 측정에는 ffmpeg가 필요합니다. "
            "WAV를 사용하거나 TONELENS_FFMPEG를 설정하세요."
        )
    cmd = [
        exe,
        "-v",
        "error",
        "-t",
        f"{max_seconds:.3f}",
        "-i",
        str(path),
        "-vn",
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ar",
        str(sr),
        "-ac",
        "2",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=90,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReferenceAnalysisError(f"ffmpeg 실행 실패: {exc}") from exc
    if proc.returncode != 0 or not proc.stdout:
        detail = proc.stderr.decode("utf-8", "replace")[-300:]
        raise ReferenceAnalysisError(f"ffmpeg 디코딩 실패: {detail}")
    data = np.frombuffer(proc.stdout, dtype="<f4")
    data = data[: data.size - (data.size % 2)]
    if data.size < 2:
        raise ReferenceAnalysisError("ffmpeg가 오디오 샘플을 반환하지 않았습니다.")
    return data.reshape(-1, 2).T.astype(np.float32, copy=False)


def decode_audio(
    path: str | Path,
    *,
    sr: int = ANALYSIS_SR,
    max_seconds: float = MAX_SECONDS,
) -> np.ndarray:
    """오디오를 ``(2, samples)`` float32 stereo 배열로 디코딩한다."""
    audio_path = Path(path)
    if not audio_path.is_file():
        raise ReferenceAnalysisError(f"음원 파일이 없습니다: {audio_path}")
    if audio_path.suffix.lower() == ".wav":
        try:
            return _decode_wav(audio_path, sr=sr, max_seconds=max_seconds)
        except ReferenceAnalysisError:
            if not ffmpeg_path():
                raise
    return _decode_ffmpeg(audio_path, sr=sr, max_seconds=max_seconds)


def _power_spectrum(
    samples: np.ndarray,
    *,
    sr: int,
    nfft: int = NFFT,
) -> tuple[np.ndarray, np.ndarray]:
    if samples.size < nfft:
        raise ReferenceAnalysisError(
            f"정량 측정에는 최소 {nfft / sr:.2f}초 이상의 음원이 필요합니다."
        )
    starts = np.linspace(
        0,
        samples.size - nfft,
        num=min(MAX_FRAMES, 1 + (samples.size - nfft) // (nfft // 2)),
        dtype=int,
    )
    window = np.hanning(nfft).astype(np.float64)
    power = np.zeros(nfft // 2 + 1, dtype=np.float64)
    for start in starts:
        frame = samples[start : start + nfft].astype(np.float64) * window
        power += np.abs(np.fft.rfft(frame)) ** 2
    power /= max(1, starts.size)
    return np.fft.rfftfreq(nfft, 1.0 / sr), power


def _band_db(
    freqs: np.ndarray,
    power: np.ndarray,
    lo: float,
    hi: float,
) -> float:
    mask = (freqs >= lo) & (freqs < hi)
    if not np.any(mask):
        return -120.0
    return float(10.0 * np.log10(float(np.mean(power[mask])) + 1e-20))


def _relative_octaves(
    freqs: np.ndarray,
    power: np.ndarray,
) -> dict[str, float]:
    edges = [
        (20, 63),
        (63, 125),
        (125, 250),
        (250, 500),
        (500, 1000),
        (1000, 2000),
        (2000, 4000),
        (4000, 8000),
    ]
    raw = {f"{lo}-{hi}": _band_db(freqs, power, lo, hi) for lo, hi in edges}
    peak = max(raw.values())
    return {key: round(value - peak, 1) for key, value in raw.items()}


def _shape(
    freqs: np.ndarray,
    power: np.ndarray,
) -> tuple[float, float, float]:
    audible = freqs >= 20
    total = float(np.sum(power[audible]))
    centroid = (
        float(np.sum(freqs[audible] * power[audible]) / total)
        if total > 0
        else 0.0
    )
    cumulative = np.cumsum(power[audible])
    audible_freqs = freqs[audible]
    if total > 0:
        idx = min(
            int(np.searchsorted(cumulative, total * 0.95)),
            audible_freqs.size - 1,
        )
        rolloff = float(audible_freqs[idx])
    else:
        rolloff = 0.0

    slope_mask = (freqs >= 200) & (freqs <= 8000) & (power > 0)
    if int(np.sum(slope_mask)) > 2:
        x = np.log2(freqs[slope_mask])
        y = 10.0 * np.log10(power[slope_mask] + 1e-20)
        slope = float(np.polyfit(x, y, 1)[0])
    else:
        slope = 0.0
    return centroid, rolloff, slope


def _tail_t30(samples: np.ndarray, *, sr: int) -> Optional[float]:
    hop = max(1, int(sr * 0.05))
    usable = samples[: samples.size - (samples.size % hop)]
    if usable.size < hop * 20:
        return None
    frames = usable.reshape(-1, hop)
    env = 10.0 * np.log10(np.mean(frames * frames, axis=1) + 1e-20)
    best = 0
    for index, value in enumerate(env[:-1]):
        below = np.flatnonzero(env[index + 1 :] <= value - 30.0)
        if below.size:
            best = max(best, int(below[0]) + 1)
    measured = best * 0.05
    duration = samples.size / sr
    if measured <= 0 or measured > duration * 0.5:
        return None
    return round(measured, 2)


def analyze_reference_metrics(path: str | Path) -> ReferenceMetrics:
    channels = decode_audio(path)
    mid = (channels[0] + channels[1]) / 2.0
    side = (channels[0] - channels[1]) / 2.0
    freqs, power = _power_spectrum(mid, sr=ANALYSIS_SR)
    centroid, rolloff, slope = _shape(freqs, power)
    octaves = _relative_octaves(freqs, power)

    _, side_power = _power_spectrum(side, sr=ANALYSIS_SR)
    mid_db = _band_db(freqs, power, 125, 4000)
    side_db = _band_db(freqs, side_power, 125, 4000)
    width = max(-120.0, min(30.0, side_db - mid_db))

    values = [
        centroid,
        rolloff,
        slope,
        width,
        *octaves.values(),
    ]
    if not all(math.isfinite(float(value)) for value in values):
        raise ReferenceAnalysisError("로컬 측정 결과에 유효하지 않은 수치가 있습니다.")

    return ReferenceMetrics(
        analyzed_seconds=min(MAX_SECONDS, mid.size / ANALYSIS_SR),
        sample_rate=ANALYSIS_SR,
        spectral_centroid_hz=round(centroid, 1),
        rolloff95_hz=round(rolloff, 1),
        slope_db_per_oct=round(slope, 2),
        low_mid_db=round((octaves["125-250"] + octaves["250-500"]) / 2, 1),
        presence_db=round(octaves["2000-4000"], 1),
        tail_t30_s=_tail_t30(mid, sr=ANALYSIS_SR),
        stereo_side_minus_mid_db=round(width, 1),
        octave_bands_db=octaves,
        caveats=list(CAVEATS),
    )


def try_analyze_reference_metrics(
    path: str | Path,
) -> tuple[Optional[ReferenceMetrics], Optional[str]]:
    try:
        return analyze_reference_metrics(path), None
    except ReferenceAnalysisError as exc:
        return None, str(exc)


def format_reference_evidence(metrics: ReferenceMetrics) -> str:
    tail = (
        f"{metrics.tail_t30_s:.2f}s"
        if metrics.tail_t30_s is not None
        else "측정 불가"
    )
    return (
        f"로컬 DSP 측정(전체 믹스): centroid={metrics.spectral_centroid_hz:.0f}Hz, "
        f"rolloff95={metrics.rolloff95_hz:.0f}Hz, "
        f"slope={metrics.slope_db_per_oct:.1f}dB/oct, "
        f"low-mid={metrics.low_mid_db:.1f}dB, "
        f"presence={metrics.presence_db:.1f}dB, tail(T30)={tail}. "
        "장비 모델 식별값이 아니라 ToneIntent 보조 근거로만 사용하세요."
    )
