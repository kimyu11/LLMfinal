"""core/fx150.py 테스트: 로드·검증·범위 변환."""

import json
from pathlib import Path

import pytest

from core import fx150
from core.fx150 import (
    ProfileMissingError,
    UnknownEffectError,
    load_profile,
    load_resolved_profile,
    normalize_to_real,
    profile_has_effects,
    validate_effect,
)


@pytest.fixture
def sample_profile(tmp_path: Path) -> Path:
    data = {
        "_status": "test",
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


def test_normalize_boundary_0_and_10(sample_profile: Path):
    assert normalize_to_real("Overdrive", "Tube Drive", "gain", 0) == 0.0
    assert normalize_to_real("Overdrive", "Tube Drive", "gain", 10) == 100.0


def test_normalize_midpoint(sample_profile: Path):
    assert normalize_to_real("Delay", "Digital Delay", "mix", 5) == 30.0


def test_normalize_null_minmax_raises_profile_missing(sample_profile: Path):
    with pytest.raises(ProfileMissingError, match="프로파일 미입력"):
        normalize_to_real("Overdrive", "Tube Drive", "tone", 5)


def test_normalize_unknown_effect_raises(sample_profile: Path):
    with pytest.raises(UnknownEffectError):
        normalize_to_real("Overdrive", "Ghost Pedal", "gain", 5)


def test_production_fx150_is_todo_empty():
    """실데이터는 TODO 빈 템플릿이어야 하며 이펙트를 임의로 채우지 않는다."""
    root = Path(__file__).resolve().parents[1]
    path = root / "data" / "fx150.json"
    data = load_profile(path)
    assert data.get("_status") == "TODO"
    assert profile_has_effects(data) is False
    modules = [
        "FX",
        "Overdrive",
        "Amp",
        "Cab",
        "FX_Loop",
        "NR",
        "EQ",
        "Mod",
        "Delay",
        "Reverb",
    ]
    for name in modules:
        assert name in data
        assert data[name]["effects"] == {}
    fx150.clear_profile()


def test_resolve_falls_back_to_category_when_todo_empty():
    """실데이터 TODO이면 category_only(있으면) 우선, 그다음 dev."""
    profile, kind, path = load_resolved_profile()
    assert kind in ("category_only", "dev")
    if kind == "category_only":
        assert "fx150.category.json" in str(path).replace("\\", "/")
        assert "Distortion" in profile["Overdrive"]["effects"]
    else:
        assert "fx150.dev.json" in str(path).replace("\\", "/")
        assert "DEV_OD_1" in profile["Overdrive"]["effects"]
    assert profile_has_effects(profile) is True
    fx150.clear_profile()
