"""core/rules.py 테스트: 정렬·연결 규칙·finalize."""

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
from core.rules import AMP_INPUT_WARNING, enforce_connection, finalize, sort_modules


def _mod(name: ModuleName, enabled: bool = True) -> ModuleConfig:
    return ModuleConfig(
        module=name,
        enabled=enabled,
        effect_name=None,
        params={},
        substitution=Substitution.none,
        reason="",
    )


def _result(
    connection: Connection,
    modules: list[ModuleConfig],
) -> ToneResult:
    return ToneResult(
        song="Test Song",
        section=Section.verse,
        pickup=Pickup.single_coil,
        connection=connection,
        tone_summary="test",
        source=Source.llm,
        confidence=0.8,
        modules=modules,
        warnings=[],
        overall_tip="",
    )


def test_sort_modules_recommended_order():
    modules = [
        _mod(ModuleName.Reverb),
        _mod(ModuleName.NR),
        _mod(ModuleName.Delay),
        _mod(ModuleName.Overdrive),
        _mod(ModuleName.FX),
        _mod(ModuleName.EQ),
        _mod(ModuleName.Cab),
        _mod(ModuleName.Amp),
        _mod(ModuleName.Mod),
    ]
    sorted_mods = sort_modules(modules)
    assert [m.module for m in sorted_mods] == [
        ModuleName.NR,
        ModuleName.FX,
        ModuleName.Overdrive,
        ModuleName.Amp,
        ModuleName.Cab,
        ModuleName.EQ,
        ModuleName.Mod,
        ModuleName.Delay,
        ModuleName.Reverb,
    ]


def test_sort_modules_excludes_fx_loop():
    modules = [
        _mod(ModuleName.Reverb),
        _mod(ModuleName.FX_Loop),
        _mod(ModuleName.NR),
    ]
    sorted_mods = sort_modules(modules)
    assert ModuleName.FX_Loop not in [m.module for m in sorted_mods]
    assert [m.module for m in sorted_mods] == [ModuleName.NR, ModuleName.Reverb]


def test_finalize_keeps_fx_loop_at_end():
    result = _result(
        Connection.direct,
        [
            _mod(ModuleName.Reverb),
            _mod(ModuleName.FX_Loop),
            _mod(ModuleName.NR),
            _mod(ModuleName.Delay),
        ],
    )
    out = finalize(result)
    names = [m.module for m in out.modules]
    assert ModuleName.FX_Loop in names
    assert names[-1] == ModuleName.FX_Loop
    assert names == [
        ModuleName.NR,
        ModuleName.Delay,
        ModuleName.Reverb,
        ModuleName.FX_Loop,
    ]


def test_finalize_amp_input_disables_amp_cab_and_keeps_fx_loop():
    result = _result(
        Connection.amp_input,
        [
            _mod(ModuleName.Amp, enabled=True),
            _mod(ModuleName.FX_Loop),
            _mod(ModuleName.Cab, enabled=True),
            _mod(ModuleName.NR),
        ],
    )
    out = finalize(result)
    names = [m.module for m in out.modules]
    assert names[-1] == ModuleName.FX_Loop
    by_name = {m.module: m for m in out.modules}
    assert by_name[ModuleName.Amp].enabled is False
    assert by_name[ModuleName.Cab].enabled is False
    assert AMP_INPUT_WARNING in out.warnings


def test_enforce_connection_amp_input_disables_amp_cab():
    result = _result(
        Connection.amp_input,
        [
            _mod(ModuleName.Amp, enabled=True),
            _mod(ModuleName.Cab, enabled=True),
            _mod(ModuleName.Overdrive, enabled=True),
        ],
    )
    out = enforce_connection(result)
    by_name = {m.module: m for m in out.modules}
    assert by_name[ModuleName.Amp].enabled is False
    assert by_name[ModuleName.Cab].enabled is False
    assert by_name[ModuleName.Overdrive].enabled is True
    assert AMP_INPUT_WARNING in out.warnings


def test_enforce_connection_direct_leaves_amp_cab():
    result = _result(
        Connection.direct,
        [
            _mod(ModuleName.Amp, enabled=True),
            _mod(ModuleName.Cab, enabled=True),
        ],
    )
    out = enforce_connection(result)
    by_name = {m.module: m for m in out.modules}
    assert by_name[ModuleName.Amp].enabled is True
    assert by_name[ModuleName.Cab].enabled is True
    assert out.warnings == []


def test_enforce_connection_warning_not_duplicated():
    result = _result(
        Connection.amp_input,
        [_mod(ModuleName.Amp, enabled=True)],
    )
    out = enforce_connection(result)
    out = enforce_connection(out)
    assert out.warnings.count(AMP_INPUT_WARNING) == 1
