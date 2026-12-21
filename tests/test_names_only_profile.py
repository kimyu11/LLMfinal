"""기본 FX150 가이드 파라미터 프로파일 테스트."""

from __future__ import annotations

import pytest

from core import fx150
from core.fx150 import (
    UnknownParameterError,
    load_profile,
    load_resolved_profile,
    validate_params,
)
from core.songs import load_songs
from pipeline.map_fx150 import apply_params_real, run_pipeline
from schemas import Connection, ModuleName, Pickup, Section, Source


def test_guide_params_db_path_uses_manual_names_and_relative_values():
    root = fx150.ROOT
    load_profile(root / "data" / "fx150.json")
    assert fx150.get_profile_kind() == "guide_params"

    songs = load_songs()[1]
    recipe = next(s for s in songs if s.song == "Smells Like Teen Spirit")
    out = run_pipeline(
        song=recipe.song,
        artist=recipe.artist,
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        recipe=recipe,
        caller=None,
    )
    result = apply_params_real(out["result"])
    assert result.source == Source.db
    assert out["trace"].llm_calls == 0
    od = next(m for m in result.modules if m.module == ModuleName.Overdrive)
    assert od.effect_name == "SCREAMER 808"
    assert set(od.params) == {"Gain", "Tone", "Level"}
    assert all(1.0 <= v <= 100.0 for v in od.params.values())
    assert od.params["Gain"] > 10
    assert od.params_real is None
    assert any("guide_params" in w for w in result.warnings)
    fx150.clear_profile()


def test_guide_params_rejects_unknown_parameter_name():
    load_profile(fx150.ROOT / "data" / "fx150.json")
    with pytest.raises(UnknownParameterError):
        validate_params("Overdrive", "SCREAMER 808", {"InventedKnob": 5})
    fx150.clear_profile()


def test_load_resolved_is_guide_params():
    _, kind, path = load_resolved_profile()
    assert kind == "guide_params"
    assert path.name == "fx150.json"
    fx150.clear_profile()
