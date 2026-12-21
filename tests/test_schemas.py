"""schemas.py 기본 검증 테스트."""

import pytest
from pydantic import ValidationError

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


def test_confidence_bounds():
    base = dict(
        song="x",
        section=Section.intro,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        tone_summary="t",
        source=Source.db,
        modules=[],
        warnings=[],
        overall_tip="",
    )
    ToneResult(**base, confidence=0.0)
    ToneResult(**base, confidence=1.0)
    with pytest.raises(ValidationError):
        ToneResult(**base, confidence=-0.01)
    with pytest.raises(ValidationError):
        ToneResult(**base, confidence=1.01)


def test_module_enum_and_optional_effect():
    m = ModuleConfig(
        module=ModuleName.FX_Loop,
        enabled=False,
        effect_name=None,
        params={},
        substitution=Substitution.none,
        reason="user-placed",
    )
    assert m.effect_name is None


@pytest.mark.parametrize("value", [0.99, 100.01, float("inf"), float("nan")])
def test_module_param_relative_value_bounds(value):
    with pytest.raises(ValidationError):
        ModuleConfig(
            module=ModuleName.Overdrive,
            enabled=True,
            effect_name="x",
            params={"gain": value},
        )


def test_module_param_relative_value_accepts_scale_ends():
    m = ModuleConfig(
        module=ModuleName.Overdrive,
        enabled=True,
        effect_name="x",
        params={"gain": 1, "tone": 100},
    )
    assert m.params["gain"] == 1
    assert m.params["tone"] == 100
