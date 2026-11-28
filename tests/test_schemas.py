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
