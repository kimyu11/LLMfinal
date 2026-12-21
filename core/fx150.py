"""FX150 프로파일 로드·이펙트 검증·1~100 → 실값 변환."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple, Union

_profile: Optional[Dict[str, Any]] = None
_profile_kind: Optional[str] = None
_profile_path: Optional[Path] = None

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROFILE = ROOT / "data" / "fx150.json"
CATEGORY_PROFILE = ROOT / "data" / "fx150.category.json"
DEV_PROFILE = ROOT / "data" / "fx150.dev.json"

ProfileKind = Literal["verified", "category_only", "names_only", "guide_params", "dev"]

NAMES_ONLY_WARNING = (
    "names_only 프로파일: 매뉴얼에서 확인한 이펙트명만 사용. "
    "파라미터명·min/max는 미확인이라 값을 추측하지 않고 효과명과 ON/OFF만 표시합니다."
)

GUIDE_PARAMS_WARNING = (
    "guide_params 프로파일: 매뉴얼 이펙트명 + ToneLens 1~100 상대 가이드. "
    "파라미터명은 기기 화면 표기가 아니며, min/max 절대 범위는 변환하지 않습니다."
)

MODULE_KEYS = [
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

CATEGORY_ONLY_WARNING = (
    "category_only 프로파일: params는 1~100 상대값이며 params_real 변환을 수행하지 않습니다. "
    "FX150에서 비슷한 이펙트를 고른 뒤 기기 화면 범위에 맞춰 환산하세요."
)


class UnknownEffectError(ValueError):
    """프로파일에 없는 모듈·이펙트명."""


class UnknownParameterError(ValueError):
    """프로파일에 없는 파라미터명."""


class ParameterRangeError(ValueError):
    """1~100 상대값 범위를 벗어난 파라미터."""


class ProfileNotLoadedError(RuntimeError):
    """load_profile 전에 검증/변환을 호출한 경우."""


class ProfileMissingError(ValueError):
    """파라미터 min/max가 프로파일에 없어 변환할 수 없음."""


def profile_has_effects(profile: Dict[str, Any]) -> bool:
    """모듈 중 하나라도 effects가 비어 있지 않으면 True."""
    for key in MODULE_KEYS:
        mod = profile.get(key)
        if isinstance(mod, dict):
            effects = mod.get("effects")
            if isinstance(effects, dict) and len(effects) > 0:
                return True
    return False


def detect_profile_kind(
    profile: Dict[str, Any],
    path: Optional[Path] = None,
) -> ProfileKind:
    """프로파일 dict·경로로 kind를 판별한다."""
    status = str(profile.get("_status", "")).strip().lower()
    if status == "verified":
        return "verified"
    if status in ("guide_params", "relative_guide"):
        return "guide_params"
    if status in ("names_only", "manual_names", "unverified"):
        return "names_only"
    if status == "category_only":
        return "category_only"
    if path is not None and Path(path).resolve() == CATEGORY_PROFILE.resolve():
        return "category_only"
    if path is not None and Path(path).resolve() == DEV_PROFILE.resolve():
        return "dev"
    if status in ("dev_dummy", "dev", "todo") or "dev" in status:
        if status == "todo" and not profile_has_effects(profile):
            return "dev"
        if "dev" in status:
            return "dev"
    # 이펙트명 + 파라미터 스키마가 있으면 상대 가이드
    if profile_has_effects(profile):
        has_params = False
        for key in MODULE_KEYS:
            mod = profile.get(key)
            if not isinstance(mod, dict):
                continue
            effects = mod.get("effects") or {}
            if isinstance(effects, dict) and any(
                isinstance(v, dict) and v for v in effects.values()
            ):
                has_params = True
                break
        return "guide_params" if has_params else "names_only"
    return "dev"


def resolve_profile_path(
    preferred: Optional[Union[str, Path]] = None,
) -> Tuple[Path, ProfileKind]:
    """프로파일 경로와 kind를 반환한다.

    우선순위: verified > guide_params/names_only(fx150.json) > category_only > dev.
    preferred/FX150_PROFILE가 명시되면 해당 파일을 우선 로드한 뒤 kind를 판별한다.
    """
    if preferred is not None:
        path = Path(preferred)
        if not path.is_absolute():
            path = ROOT / path
        if path.exists():
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return path, detect_profile_kind(data, path)
        # 명시 경로가 없으면 아래 자동 우선순위로 폴백

    env = os.getenv("FX150_PROFILE", "").strip()
    if env:
        path = Path(env)
        if not path.is_absolute():
            path = ROOT / path
        if path.exists():
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            kind = detect_profile_kind(data, path)
            # env가 빈 TODO 템플릿을 가리키면 자동 우선순위로 폴백
            if kind == "verified" or (
                kind != "dev" and profile_has_effects(data)
            ):
                return path, kind
            if path.resolve() == DEV_PROFILE.resolve():
                return path, "dev"
            if path.resolve() == CATEGORY_PROFILE.resolve():
                return path, "category_only"

    # 자동: verified > guide_params/names_only(fx150.json) > category_only > dev
    if DEFAULT_PROFILE.exists():
        with open(DEFAULT_PROFILE, encoding="utf-8") as f:
            data = json.load(f)
        st = str(data.get("_status", "")).strip().lower()
        if st == "verified":
            return DEFAULT_PROFILE, "verified"
        if profile_has_effects(data):
            return DEFAULT_PROFILE, detect_profile_kind(data, DEFAULT_PROFILE)

    if CATEGORY_PROFILE.exists():
        return CATEGORY_PROFILE, "category_only"

    return DEV_PROFILE, "dev"


def load_profile(path: Union[str, Path]) -> Dict[str, Any]:
    """프로파일을 로드하고 모듈 상태에 보관한다."""
    global _profile, _profile_kind, _profile_path
    path = Path(path)
    with open(path, encoding="utf-8") as f:
        _profile = json.load(f)
    _profile_path = path
    _profile_kind = detect_profile_kind(_profile, path)
    return _profile


def get_profile() -> Dict[str, Any]:
    """현재 로드된 프로파일을 반환한다. 없으면 ProfileNotLoadedError."""
    if _profile is None:
        raise ProfileNotLoadedError("load_profile()를 먼저 호출하세요.")
    return _profile


def get_profile_kind() -> ProfileKind:
    """현재 로드된 프로파일 kind. 미로드 시 ProfileNotLoadedError."""
    if _profile is None or _profile_kind is None:
        raise ProfileNotLoadedError("load_profile()를 먼저 호출하세요.")
    return _profile_kind  # type: ignore[return-value]


def clear_profile() -> None:
    """테스트용: 로드된 프로파일을 지운다."""
    global _profile, _profile_kind, _profile_path
    _profile = None
    _profile_kind = None
    _profile_path = None


def load_resolved_profile(
    preferred: Optional[Union[str, Path]] = None,
) -> Tuple[Dict[str, Any], ProfileKind, Path]:
    """resolve 후 로드. (profile, profile_kind, path) 반환."""
    path, kind = resolve_profile_path(preferred)
    profile = load_profile(path)
    # resolve가 준 kind를 신뢰 (파일 _status와 일치)
    global _profile_kind
    _profile_kind = kind
    return profile, kind, path


def list_effects_for_prompt(profile: Optional[Dict[str, Any]] = None) -> str:
    """맵핑 프롬프트용: 모듈별 이펙트·파라미터 목록 텍스트."""
    profile = profile or get_profile()
    lines: List[str] = []
    for key in MODULE_KEYS:
        mod = profile.get(key)
        if not isinstance(mod, dict):
            continue
        mapping = mod.get("module_mapping")
        prefix = f"- {key}"
        if mapping:
            prefix += f" (module_mapping={mapping})"
        effects = mod.get("effects") or {}
        if not effects:
            lines.append(f"{prefix}: (이펙트 없음)")
            continue
        lines.append(f"{prefix}:")
        for ename, params in effects.items():
            if not isinstance(params, dict):
                lines.append(f"  - {ename}")
                continue
            plist = []
            for pname, meta in params.items():
                if isinstance(meta, dict):
                    if meta.get("scale"):
                        plist.append(f"{pname}(scale={meta.get('scale')})")
                    else:
                        plist.append(
                            f"{pname}(min={meta.get('min')}, max={meta.get('max')}, "
                            f"unit={meta.get('unit')})"
                        )
                else:
                    plist.append(pname)
            lines.append(f"  - {ename}: {', '.join(plist)}")
    return "\n".join(lines)


def validate_effect(module: str, effect_name: str) -> None:
    """프로파일에 모듈·이펙트가 없으면 UnknownEffectError."""
    profile = get_profile()
    module_data = profile.get(module)
    if not isinstance(module_data, dict):
        raise UnknownEffectError(f"모듈 '{module}'이(가) 프로파일에 없습니다.")

    effects = module_data.get("effects")
    if not isinstance(effects, dict) or effect_name not in effects:
        raise UnknownEffectError(
            f"이펙트 '{effect_name}'이(가) 모듈 '{module}' 프로파일에 없습니다."
        )


def validate_params(
    module: str,
    effect_name: str,
    params: Dict[str, float],
) -> None:
    """프로파일 파라미터 화이트리스트와 1~100 상대값 범위를 검증한다."""
    validate_effect(module, effect_name)
    if not params:
        return

    profile = get_profile()
    effect_def = profile[module]["effects"][effect_name]
    allowed = set(effect_def.keys()) if isinstance(effect_def, dict) else set()

    for name, raw_value in params.items():
        if name not in allowed:
            raise UnknownParameterError(
                f"파라미터 '{name}'이(가) {module}/{effect_name} 프로파일에 없습니다."
            )
        value = float(raw_value)
        if not math.isfinite(value) or not 1.0 <= value <= 100.0:
            raise ParameterRangeError(
                f"{module}/{effect_name}.{name} 값 {raw_value!r}은 "
                "1~100 상대값 범위를 벗어났습니다."
            )


def normalize_to_real(
    module: str,
    effect_name: str,
    param: str,
    value_1_100: float,
) -> float:
    """1~100 값을 프로파일 min/max로 선형 변환한다.

    min/max가 null이거나 없으면 ProfileMissingError.
    category_only 프로파일에서는 호출하지 말 것.
    """
    if get_profile_kind() in ("category_only", "names_only", "guide_params"):
        raise ProfileMissingError(
            f"{get_profile_kind()} 프로파일에서는 normalize_to_real을 사용하지 않습니다."
        )

    validate_effect(module, effect_name)
    profile = get_profile()

    effect_def = profile[module]["effects"][effect_name]
    if not isinstance(effect_def, dict):
        raise ProfileMissingError(
            f"프로파일 미입력: {module}/{effect_name} 정의가 올바르지 않습니다."
        )

    param_def = effect_def.get(param)
    if not isinstance(param_def, dict):
        raise ProfileMissingError(
            f"프로파일 미입력: {module}/{effect_name}.{param} 이(가) 없습니다."
        )

    min_v = param_def.get("min")
    max_v = param_def.get("max")
    if min_v is None or max_v is None:
        raise ProfileMissingError(
            f"프로파일 미입력: {module}/{effect_name}.{param} 의 min/max가 null입니다."
        )

    # 경계: 1 → min, 100 → max
    t = (float(value_1_100) - 1.0) / 99.0
    return float(min_v) + t * (float(max_v) - float(min_v))
