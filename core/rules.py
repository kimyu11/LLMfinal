"""모듈 정렬·연결 규칙 (코드가 강제)."""

from __future__ import annotations

from typing import List

from schemas import Connection, ModuleConfig, ModuleName, ToneResult

# 권장 출력 순서. FX_Loop는 sort_modules 정렬 대상에서 제외 후 finalize에서 끝에 부착.
RECOMMENDED_ORDER: List[ModuleName] = [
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

_ORDER_INDEX = {name: i for i, name in enumerate(RECOMMENDED_ORDER)}

AMP_INPUT_WARNING = (
    "connection=amp_input: Amp/Cab 모듈을 OFF로 강제했습니다. "
    "앰프 입력에 연결할 때는 Amp·Cab을 사용하지 마세요."
)


def sort_modules(modules: List[ModuleConfig]) -> List[ModuleConfig]:
    """권장 순서로 정렬. FX_Loop는 제외하고 반환한다."""
    sortable = [m for m in modules if m.module != ModuleName.FX_Loop]
    return sorted(sortable, key=lambda m: _ORDER_INDEX.get(m.module, len(_ORDER_INDEX)))


def enforce_connection(result: ToneResult) -> ToneResult:
    """amp_input이면 Amp/Cab enabled=False로 강제하고 warnings에 안내를 추가한다."""
    if result.connection != Connection.amp_input:
        return result

    for mod in result.modules:
        if mod.module in (ModuleName.Amp, ModuleName.Cab):
            mod.enabled = False

    if AMP_INPUT_WARNING not in result.warnings:
        result.warnings.append(AMP_INPUT_WARNING)

    return result


def finalize(result: ToneResult) -> ToneResult:
    """sort_modules → FX_Loop를 목록 끝에 부착 → enforce_connection."""
    fx_loops = [m for m in result.modules if m.module == ModuleName.FX_Loop]
    result.modules = sort_modules(result.modules) + fx_loops
    return enforce_connection(result)
