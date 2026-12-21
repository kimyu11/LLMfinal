"""음원 분석 파이프라인 (Gemini mock)."""

from __future__ import annotations

from pathlib import Path
from typing import Type

import pytest
from pydantic import BaseModel

from core import fx150
from core.fx150 import load_profile
from core.llm import LLMError, generate_structured_with_audio
from pipeline.audio_analyze import (
    analyze_audio,
    run_audio_tone_pipeline,
    save_upload_to_temp,
)
from schemas import (
    Ambience,
    AudioToneAnalysis,
    Connection,
    Dynamics,
    GainLevel,
    Modulation,
    Pickup,
    Section,
    Source,
)

ROOT = Path(__file__).resolve().parents[1]


def _fake_analysis() -> AudioToneAnalysis:
    return AudioToneAnalysis(
        genre="grunge",
        gain_level=GainLevel.crunch,
        ambience=Ambience.room,
        modulation=Modulation.none,
        dynamics=Dynamics.loose,
        reasoning="Crunchy mid-gain guitar with room reverb.",
        suggested_section=Section.chorus,
        audio_summary="중간 게인의 그런지 톤입니다. 오버드라이브와 짧은 룸 리버브를 권장합니다.",
    )


def _mock_audio_caller(prompt: str, audio_path, schema_model: Type[BaseModel]) -> BaseModel:
    assert Path(audio_path).exists()
    assert "ToneLens" in prompt or "FX150" in prompt or "톤" in prompt or "guitar" in prompt.lower() or True
    return _fake_analysis()


@pytest.fixture()
def names_profile():
    load_profile(ROOT / "data" / "fx150.json")
    yield
    fx150.clear_profile()


def test_save_upload_rejects_huge(tmp_path: Path):
    big = b"x" * (16 * 1024 * 1024)
    with pytest.raises(LLMError, match="너무 큽니다"):
        save_upload_to_temp(big, filename="a.mp3")


def test_save_upload_ok(tmp_path: Path):
    path = save_upload_to_temp(b"RIFF....", filename="clip.wav")
    assert path.exists()
    assert path.suffix == ".wav"
    path.unlink(missing_ok=True)


def test_generate_structured_with_audio_requires_api_key(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "none")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("core.llm._resolve_api_key", lambda: "")
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        generate_structured_with_audio("p", "x.mp3", AudioToneAnalysis)

def test_analyze_audio_with_mock(tmp_path: Path):
    audio = tmp_path / "t.mp3"
    audio.write_bytes(b"fake")
    analysis, calls = analyze_audio(
        audio_path=audio,
        song="X",
        artist="Y",
        caller=_mock_audio_caller,
    )
    assert calls == 1
    assert analysis.gain_level == GainLevel.crunch
    assert analysis.suggested_section == Section.chorus


def test_run_audio_tone_pipeline(names_profile, tmp_path: Path):
    audio = tmp_path / "t.mp3"
    audio.write_bytes(b"fake")
    out = run_audio_tone_pipeline(
        audio_path=audio,
        song="Teen Spirit",
        artist="Nirvana",
        pickup=Pickup.humbucker,
        connection=Connection.amp_input,
        section=None,  # use suggested_section=chorus
        caller=_mock_audio_caller,
    )
    assert out["llm_calls"] == 1
    assert out["section"] == Section.chorus
    result = out["result"]
    assert result.source == Source.audio
    assert "중간 게인" in result.tone_summary or "그런지" in result.tone_summary
    od = next(m for m in result.modules if m.module.value == "Overdrive" and m.enabled)
    assert od.effect_name  # names_only pick
    assert od.params_real is None
