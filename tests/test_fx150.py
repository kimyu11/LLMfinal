"""core/fx150.py 테스트: 로드·검증·범위 변환."""

import json
from pathlib import Path

import pytest

from core import fx150
from core.fx150 import (
    ParameterRangeError,
    ProfileMissingError,
    UnknownEffectError,
    UnknownParameterError,
    load_profile,
    load_resolved_profile,
    normalize_to_real,
    profile_has_effects,
    validate_effect,
    validate_params,
)


@pytest.fixture
def sample_profile(tmp_path: Path) -> Path:
    data = {
        "_status": "verified",
        "Overdrive": {
            "effects": {
                "Tube Drive": {
                    "gain": {"min": 0.0, "max": 100.0, "unit": "%"},
                    "tone": {"min": None, "max": None, "unit": None},
                }
            }
        },
        "Delay": {
            "effects": {
                "Digital Delay": {
                    "mix": {"min": 10.0, "max": 50.0, "unit": "%"},
                }
            }
        },
        "FX": {"effects": {}},
    }
    path = tmp_path / "fx150_test.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    load_profile(path)
    yield path
    fx150.clear_profile()


def test_validate_effect_accepts_registered(sample_profile: Path):
    validate_effect("Overdrive", "Tube Drive")  # no raise


def test_validate_effect_rejects_unknown_effect(sample_profile: Path):
    with pytest.raises(UnknownEffectError):
        validate_effect("Overdrive", "Not A Real Pedal")


def test_validate_effect_rejects_unknown_module(sample_profile: Path):
    with pytest.raises(UnknownEffectError):
        validate_effect("NotAModule", "Anything")


def test_validate_params_accepts_registered_name_and_range(sample_profile: Path):
    validate_params("Overdrive", "Tube Drive", {"gain": 1, "tone": 100})


def test_validate_params_rejects_unknown_name(sample_profile: Path):
    with pytest.raises(UnknownParameterError):
        validate_params("Overdrive", "Tube Drive", {"invented": 5})


def test_validate_params_rejects_out_of_range(sample_profile: Path):
    with pytest.raises(ParameterRangeError):
        validate_params("Overdrive", "Tube Drive", {"gain": 100.01})


def test_normalize_boundary_0_and_10(sample_profile: Path):
    assert normalize_to_real("Overdrive", "Tube Drive", "gain", 1) == 0.0
    assert normalize_to_real("Overdrive", "Tube Drive", "gain", 100) == 100.0


def test_normalize_midpoint(sample_profile: Path):
    assert normalize_to_real("Delay", "Digital Delay", "mix", 50.5) == 30.0


def test_normalize_null_minmax_raises_profile_missing(sample_profile: Path):
    with pytest.raises(ProfileMissingError, match="프로파일 미입력"):
        normalize_to_real("Overdrive", "Tube Drive", "tone", 50)


def test_normalize_unknown_effect_raises(sample_profile: Path):
    with pytest.raises(UnknownEffectError):
        normalize_to_real("Overdrive", "Ghost Pedal", "gain", 50)


def test_production_fx150_has_manual_effect_names_and_guide_params():
    """매뉴얼 Effect List 이펙트명 + 1~100 상대 가이드 파라미터."""
    root = Path(__file__).resolve().parents[1]
    path = root / "data" / "fx150.json"
    data = load_profile(path)
    assert data.get("_status") == "guide_params"
    assert profile_has_effects(data) is True
    assert "SCREAMER 808" in data["Overdrive"]["effects"]
    assert "5153 RED" in data["Amp"]["effects"]
    assert "ANALOG" in data["Delay"]["effects"]
    od = data["Overdrive"]["effects"]["SCREAMER 808"]
    assert set(od) == {"Gain", "Tone", "Level"}
    assert od["Gain"]["scale"] == "1-100 relative"
    fx150.clear_profile()


def test_resolve_prefers_guide_params_fx150_json():
    """이펙트명이 채워진 fx150.json이 있으면 guide_params로 resolve."""
    profile, kind, path = load_resolved_profile()
    assert kind == "guide_params"
    assert "fx150.json" in str(path).replace("\\", "/")
    assert "SCREAMER 808" in profile["Overdrive"]["effects"]
    assert profile_has_effects(profile) is True
    fx150.clear_profile()