"""곡 DB ideal_chain → ToneResult (LLM 0회)."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from core.fx150 import UnknownEffectError, get_profile, get_profile_kind, validate_effect
from schemas import (
    PARAM_MAX,
    PARAM_MIN,
    Connection,
    ModuleConfig,
    ModuleName,
    Pickup,
    Section,
    SongRecipe,
    Source,
    Substitution,
    ToneIntent,
    ToneResult,
)

# ideal_chain 파라미터명 → 프로파일 파라미터명 후보
_PARAM_ALIASES: Dict[str, List[str]] = {
    "gain": ["Drive", "Gain", "gain", "drive"],
    "drive": ["Drive", "Gain", "gain", "drive"],
    "tone": ["Tone", "tone"],
    "level": ["Level", "level", "Master", "master"],
    "bass": ["Bass", "bass"],
    "mid": ["Mid", "mid"],
    "treble": ["Treble", "treble"],
    "presence": ["Presence", "presence"],
    "master": ["Master", "master", "Level", "level"],
    "threshold": ["Threshold", "threshold"],
    "decay": ["Decay", "decay"],
    "time": ["Time", "time"],
    "feedback": ["Feedback", "feedback"],
    "mix": ["Mix", "mix"],
    "rate": ["Rate", "rate"],
    "depth": ["Depth", "depth"],
    "predelay": ["Predelay", "predelay", "PreDelay"],
    "frequency": ["Frequency", "frequency"],
    "ratio": ["Ratio", "ratio"],
    "sensitivity": ["Sensitivity", "sensitivity"],
    "pitch": ["Pitch", "pitch"],
    "attack": ["Attack", "attack"],
    "band 1": ["Band 1", "band 1", "band1"],
    "band 2": ["Band 2", "band 2", "band2"],
    "band 3": ["Band 3", "band 3", "band3"],
    "band 4": ["Band 4", "band 4", "band4"],
    "band 5": ["Band 5", "band 5", "band5"],
    "band 6": ["Band 6", "band 6", "band6"],
}


def _module_enum(type_name: str) -> Optional[ModuleName]:
    try:
        return ModuleName(type_name)
    except ValueError:
        return None


# gain_level → 매뉴얼 이펙트명에 포함된 키워드(프로파일에 있는 이름만 선택)
_GAIN_NAME_HINTS: Dict[str, Dict[str, List[str]]] = {
    "Overdrive": {
        "clean": ["CLEAN BOOST", "SMOOTH BOOST", "DIRECT OD"],
        "crunch": ["SCREAMER 808", "TUBE OD", "GOLD BOX", "OBSESSIVE OD"],
        "high_gain": ["DARK RAT", "FULL DS", "TIGHT METAL", "TIGHT GAIN", "RED 500", "ML ZONE"],
    },
    "Amp": {
        "clean": ["US 65 DR", "UK COMBO CL", "BRIT J45 CL", "GALAXY 50 CL"],
        "crunch": ["UK COMBO OD", "BRIT PLEXI", "US CLASSIC CL", "FRYMAN 50 CR"],
        "high_gain": ["5153 RED", "5153 GREEN", "CALI REC DS", "SOLO 100 DS A", "DIZZY V4 DS"],
    },
    "Cab": {
        "clean": ["65 DR 112", "COMBO 212", "GALAXY 112"],
        "crunch": ["1960 412 A", "FRYMAN 412", "US CLASSIC 212"],
        "high_gain": ["5153 412 A", "CALI REC 412 A", "SOLO 412", "SEVERE 412"],
    },
    "Delay": {
        "clean": ["ANALOG", "TAPE"],
        "crunch": ["ANALOG", "DIGITAL"],
        "high_gain": ["DIGITAL", "PINGPONG", "DUAL"],
    },
    "Reverb": {
        "clean": ["SPRING", "ROOM"],
        "crunch": ["ROOM", "PLATE"],
        "high_gain": ["HALL", "PLATE", "ROOM"],
    },
}


def _pick_effect_name(
    module: str,
    preferred: Optional[str] = None,
    *,
    gain: Optional[str] = None,
) -> Optional[str]:
    profile = get_profile()
    mod = profile.get(module) or {}
    effects = mod.get("effects") or {}
    if not isinstance(effects, dict) or not effects:
        return None
    if preferred and preferred in effects:
        return preferred
    # 타입명과 같은 카테고리 우선 (Overdrive/Overdrive, Delay/Delay)
    if module in effects:
        return module
    # names_only: gain 힌트로 매뉴얼에 실제 존재하는 이름만 고름
    if gain:
        for cand in _GAIN_NAME_HINTS.get(module, {}).get(gain, []):
            if cand in effects:
                return cand
    return next(iter(effects.keys()))


def _remap_params(
    module: str,
    effect_name: str,
    raw_params: Dict[str, float],
) -> Dict[str, float]:
    profile = get_profile()
    effect_def = ((profile.get(module) or {}).get("effects") or {}).get(effect_name) or {}
    if not isinstance(effect_def, dict):
        return {}

    allowed = set(effect_def.keys())
    # 파라미터 스키마가 비면 이름을 추측하지 않는다.
    if not allowed:
        return {}

    out: Dict[str, float] = {}

    for raw_name, raw_val in raw_params.items():
        key = raw_name.strip()
        candidates = _PARAM_ALIASES.get(key.lower(), [key])
        for cand in candidates:
            if cand in allowed and cand not in out:
                out[cand] = min(PARAM_MAX, max(PARAM_MIN, float(raw_val)))
                break
        else:
            if key in allowed and key not in out:
                out[key] = min(PARAM_MAX, max(PARAM_MIN, float(raw_val)))

    return out


def modules_from_ideal_chain(
    ideal_chain: list,
    *,
    connection: Connection,
    gain: Optional[str] = None,
) -> List[ModuleConfig]:
    modules: List[ModuleConfig] = []
    seen: set[ModuleName] = set()

    for step in ideal_chain:
        type_name = getattr(step, "type", None) or (step.get("type") if isinstance(step, dict) else None)
        params_in = getattr(step, "params", None) or (step.get("params") if isinstance(step, dict) else {}) or {}
        mname = _module_enum(str(type_name))
        if mname is None or mname == ModuleName.FX_Loop:
            continue
        effect_name = _pick_effect_name(mname.value, gain=gain)
        if effect_name is None:
            modules.append(
                ModuleConfig(
                    module=mname,
                    enabled=False,
                    effect_name=None,
                    params={},
                    substitution=Substitution.none,
                    reason="곡 DB 체인 단계이나 프로파일에 이펙트 없음",
                )
            )
            seen.add(mname)
            continue
        try:
            validate_effect(mname.value, effect_name)
            sub = Substitution.exact
        except UnknownEffectError:
            sub = Substitution.none
            effect_name = None
        params = _remap_params(mname.value, effect_name, dict(params_in)) if effect_name else {}
        modules.append(
            ModuleConfig(
                module=mname,
                enabled=True,
                effect_name=effect_name,
                params=params,
                substitution=sub,
                reason="곡 DB ideal_chain (LLM 0회)",
            )
        )
        seen.add(mname)

    # amp_input이면 Amp/Cab 목록 보장
    if connection == Connection.amp_input:
        for need in (ModuleName.Amp, ModuleName.Cab):
            if need not in seen:
                ename = _pick_effect_name(need.value, gain=gain)
                modules.append(
                    ModuleConfig(
                        module=need,
                        enabled=False,
                        effect_name=ename,
                        params={},
                        substitution=Substitution.exact if ename else Substitution.none,
                        reason="amp_input: 목록 포함·OFF (DB 경로)",
                    )
                )

    # FX_Loop 항상 끝 후보
    modules.append(
        ModuleConfig(
            module=ModuleName.FX_Loop,
            enabled=False,
            substitution=Substitution.none,
            reason="user-placed",
        )
    )
    return modules


def map_from_db_recipe(
    *,
    song: str,
    section: Section,
    pickup: Pickup,
    connection: Connection,
    recipe: SongRecipe,
) -> Tuple[ToneIntent, ToneResult]:
    """섹션 레시피가 있으면 ToneIntent+ToneResult를 LLM 없이 생성."""
    key = section.value
    sec = recipe.sections.get(key)
    if sec is None:
        raise ValueError(f"곡 DB에 {recipe.song}/{key} 레시피 없음")

    intent = sec.tone_intent
    gain = intent.gain_level.value if intent.gain_level is not None else None
    modules = modules_from_ideal_chain(
        sec.ideal_chain, connection=connection, gain=gain
    )
    result = ToneResult(
        song=song,
        section=section,
        pickup=pickup,
        connection=connection,
        tone_summary="",  # explain_tone이 채움
        source=Source.db,
        confidence=0.85,
        modules=modules,
        warnings=[],
        overall_tip="",  # explain_tone이 채움
        profile_kind=get_profile_kind(),
    )
    return intent, result
