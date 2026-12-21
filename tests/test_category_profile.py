"""category_only 프로파일 우선순위·변환·캐시 분리 테스트."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import demo_cache, fx150
from core.demo_cache import make_cache_key
from core.fx150 import (
    CATEGORY_ONLY_WARNING,
    UnknownEffectError,
    clear_profile,
    load_profile,
    load_resolved_profile,
    resolve_profile_path,
    validate_effect,
)
from pipeline.map_fx150 import apply_params_real
from schemas import (
    Connection,
    ModuleConfig,
    ModuleName,
    Pickup,
    Section,
    Source,
    Substitution,
    ToneResult,
)

ROOT = fx150.ROOT


@pytest.fixture(autouse=True)
def _clear():
    clear_profile()
    yield
    clear_profile()


def test_resolve_priority_guide_params_over_category():
    """fx150.json에 가이드 파라미터가 있으면 guide_params가 category보다 우선."""
    path, kind = resolve_profile_path()
    assert kind == "guide_params"
    assert path.name == "fx150.json"


def test_resolve_verified_wins(tmp_path, monkeypatch):
    verified = tmp_path / "fx150.json"
    verified.write_text(
        json.dumps(
            {
                "_status": "verified",
                "Overdrive": {
                    "effects": {
                        "RealOD": {"gain": {"min": 0, "max": 100, "unit": "%"}}
                    }
                },
                **{m: {"effects": {}} for m in fx150.MODULE_KEYS if m != "Overdrive"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(fx150, "DEFAULT_PROFILE", verified)
    monkeypatch.setattr(fx150, "CATEGORY_PROFILE", tmp_path / "missing_category.json")
    monkeypatch.setattr(fx150, "DEV_PROFILE", ROOT / "data" / "fx150.dev.json")
    monkeypatch.delenv("FX150_PROFILE", raising=False)
    path, kind = resolve_profile_path()
    assert kind == "verified"
    assert path == verified


def test_resolve_dev_when_no_category(tmp_path, monkeypatch):
    empty = tmp_path / "fx150.json"
    empty.write_text(json.dumps({"_status": "TODO", **{m: {"effects": {}} for m in fx150.MODULE_KEYS}}), encoding="utf-8")
    monkeypatch.setattr(fx150, "DEFAULT_PROFILE", empty)
    monkeypatch.setattr(fx150, "CATEGORY_PROFILE", tmp_path / "nope.json")
    monkeypatch.setattr(fx150, "DEV_PROFILE", ROOT / "data" / "fx150.dev.json")
    monkeypatch.delenv("FX150_PROFILE", raising=False)
    path, kind = resolve_profile_path()
    assert kind == "dev"
    assert "fx150.dev.json" in str(path)


def test_category_allows_listed_rejects_unknown():
    load_profile(ROOT / "data" / "fx150.category.json")
    assert fx150.get_profile_kind() == "category_only"
    validate_effect("Overdrive", "Distortion")
    validate_effect("Delay", "Delay")
    with pytest.raises(UnknownEffectError):
        validate_effect("Overdrive", "DEV_OD_1")
    with pytest.raises(UnknownEffectError):
        validate_effect("Overdrive", "NotACategory")


def test_category_params_real_none_and_single_warning():
    load_profile(ROOT / "data" / "fx150.category.json")
    result = ToneResult(
        song="X",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        tone_summary="t",
        source=Source.llm,
        confidence=0.5,
        modules=[
            ModuleConfig(
                module=ModuleName.Overdrive,
                enabled=True,
                effect_name="Overdrive",
                params={"Drive": 5, "Tone": 5, "Level": 6},
                substitution=Substitution.exact,
            ),
            ModuleConfig(
                module=ModuleName.Delay,
                enabled=True,
                effect_name="Delay",
                params={"Time": 4, "Feedback": 3, "Mix": 3},
                substitution=Substitution.exact,
            ),
        ],
        warnings=[],
    )
    out = apply_params_real(result)
    assert out.profile_kind == "category_only"
    assert all(m.params_real is None for m in out.modules)
    assert out.warnings.count(CATEGORY_ONLY_WARNING) == 1


def test_cache_key_separates_category_and_dev():
    base = dict(
        song="A",
        artist="B",
        section="solo",
        pickup="humbucker",
        connection="amp_input",
        profile_hash="samehash",
        model="gemini-2.5-flash",
    )
    k_dev = make_cache_key(**base, profile_kind="dev")
    k_cat = make_cache_key(**base, profile_kind="category_only")
    assert k_dev != k_cat


def test_load_resolved_default_is_guide_params():
    profile, kind, path = load_resolved_profile()
    assert kind == "guide_params"
    assert profile.get("_status") == "guide_params"
    assert "SCREAMER 808" in profile["Overdrive"]["effects"]


def test_resolve_category_when_fx150_empty(tmp_path, monkeypatch):
    empty = tmp_path / "fx150.json"
    empty.write_text(
        json.dumps({"_status": "TODO", **{m: {"effects": {}} for m in fx150.MODULE_KEYS}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(fx150, "DEFAULT_PROFILE", empty)
    monkeypatch.setattr(fx150, "CATEGORY_PROFILE", ROOT / "data" / "fx150.category.json")
    monkeypatch.setattr(fx150, "DEV_PROFILE", ROOT / "data" / "fx150.dev.json")
    monkeypatch.delenv("FX150_PROFILE", raising=False)
    path, kind = resolve_profile_path()
    assert kind == "category_only"
    assert path.name == "fx150.category.json"
