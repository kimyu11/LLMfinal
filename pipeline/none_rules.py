"""LLM_BACKEND=none 일 때 키워드 규칙으로 Intent·맵핑 (API 0회)."""

from __future__ import annotations

from typing import Dict, List

from core.fx150 import get_profile, get_profile_kind
from schemas import (
    Ambience,
    Connection,
    Dynamics,
    GainLevel,
    IdealChainStep,
    Modulation,
    Pickup,
    Section,
    Source,
    Substitution,
    ToneIntent,
    ToneResult,
)

# 곡명·아티스트·구간 텍스트에 대한 거친 키워드 규칙
_HIGH_GAIN = ("spirit", "metal", "djent", "thrash", "death", "black", "누메탈", "메탈")
_CLEAN = ("jazz", "acoustic", "fingerstyle", "재즈", "어쿠스틱", "clean")
_CRUNCH = ("blues", "swing", "rock", "블루스", "록", "grunge", "그런지")
_HALL = ("ballad", "ambient", "pad", "발라드", "엠비언트")
_MOD = ("chorus", "phaser", "flanger", "코러스", "페이저")


def _blob(*parts: str) -> str:
    return " ".join(p.lower() for p in parts if p)


def intent_from_keywords(
    *,
    song: str,
    artist: str = "",
    section: Section,
    pickup: Pickup,
    connection: Connection,
) -> ToneIntent:
    text = _blob(song, artist, section.value)
    if any(k in text for k in _HIGH_GAIN):
        gain = GainLevel.high_gain
        genre = "rock_metal"
    elif any(k in text for k in _CLEAN):
        gain = GainLevel.clean
        genre = "clean"
    elif any(k in text for k in _CRUNCH):
        gain = GainLevel.crunch
        genre = "rock"
    else:
        # 구간 기본
        if section == Section.solo:
            gain = GainLevel.crunch
            genre = "lead"
        elif section == Section.chorus:
            gain = GainLevel.crunch
            genre = "rock"
        else:
            gain = GainLevel.clean
            genre = "general"

    if section == Section.solo:
        ambience = Ambience.hall if any(k in text for k in _HALL) else Ambience.room
        dynamics = Dynamics.loose
    elif any(k in text for k in _HALL):
        ambience = Ambience.hall
        dynamics = Dynamics.loose
    elif gain == GainLevel.clean:
        ambience = Ambience.dry
        dynamics = Dynamics.tight
    else:
        ambience = Ambience.room
        dynamics = Dynamics.loose if "grunge" in text or "그런지" in text else Dynamics.tight

    modulation = (
        Modulation.light if any(k in text for k in _MOD) else Modulation.none
    )

    return ToneIntent(
        genre=genre,
        gain_level=gain,
        ambience=ambience,
        modulation=modulation,
        dynamics=dynamics,
        reasoning=(
            f"none-backend 키워드 규칙: song/artist/section 텍스트 기반 "
            f"(pickup={pickup.value}, connection={connection.value})"
        ),
    )


def _default_params_for(module: str, effect_name: str, intent: ToneIntent) -> Dict[str, float]:
    """프로파일 파라미터에 맞춰 1~100 기본값 채움."""
    profile = get_profile()
    effect_def = ((profile.get(module) or {}).get("effects") or {}).get(effect_name) or {}
    if not isinstance(effect_def, dict):
        return {}

    gain_v = {
        GainLevel.clean: 20.0,
        GainLevel.crunch: 50.0,
        GainLevel.high_gain: 80.0,
    }[intent.gain_level]
    amb_mix = {"dry": 10.0, "room": 25.0, "hall": 40.0}[intent.ambience.value]
    amb_decay = {"dry": 20.0, "room": 30.0, "hall": 50.0}[intent.ambience.value]

    defaults: Dict[str, float] = {}
    for pname in effect_def.keys():
        low = pname.lower()
        if low in ("drive", "gain"):
            defaults[pname] = gain_v
        elif low in ("tone", "treble"):
            defaults[pname] = 60.0 if intent.dynamics == Dynamics.tight else 50.0
        elif low in ("bass",):
            defaults[pname] = 50.0
        elif low in ("mid",):
            defaults[pname] = 60.0
        elif low in ("level", "master"):
            defaults[pname] = 60.0
        elif low in ("threshold",):
            defaults[pname] = 50.0 if intent.gain_level == GainLevel.high_gain else 30.0
        elif low in ("decay",) and module == "NR":
            defaults[pname] = 50.0
        elif low in ("decay",):
            defaults[pname] = amb_decay
        elif low in ("mix",):
            defaults[pname] = amb_mix if module in ("Delay", "Reverb", "Mod") else 30.0
        elif low in ("time", "feedback"):
            defaults[pname] = 30.0 if module == "Delay" else 20.0
        elif low in ("rate", "depth"):
            defaults[pname] = 30.0 if intent.modulation != Modulation.none else 20.0
        elif low in ("presence",):
            defaults[pname] = 50.0
        elif low.startswith("band "):
            defaults[pname] = 50.0
        elif low in ("frequency", "pitch", "sensitivity", "ratio", "attack"):
            defaults[pname] = 50.0
        else:
            defaults[pname] = 50.0
    return defaults


def ideal_chain_from_intent(intent: ToneIntent, section: Section) -> List[IdealChainStep]:
    steps: List[IdealChainStep] = []
    if intent.gain_level != GainLevel.clean:
        steps.append(IdealChainStep(type="NR", params={"threshold": 50, "decay": 50}))
    if intent.gain_level != GainLevel.clean:
        g = 40.0 if intent.gain_level == GainLevel.crunch else 70.0
        steps.append(
            IdealChainStep(type="Overdrive", params={"gain": g, "tone": 50, "level": 60})
        )
    amp_g = {"clean": 30.0, "crunch": 50.0, "high_gain": 80.0}[intent.gain_level.value]
    steps.append(
        IdealChainStep(
            type="Amp",
            params={
                "gain": amp_g,
                "bass": 50,
                "mid": 60,
                "treble": 60,
                "master": 50,
            },
        )
    )
    steps.append(IdealChainStep(type="Cab", params={"level": 70}))
    if intent.modulation != Modulation.none:
        steps.append(
            IdealChainStep(type="Mod", params={"rate": 30, "depth": 30, "mix": 30})
        )
    if section == Section.solo or intent.ambience != Ambience.dry:
        if section == Section.solo or intent.ambience == Ambience.hall:
            steps.append(
                IdealChainStep(type="Delay", params={"time": 40, "feedback": 30, "mix": 30})
            )
        steps.append(
            IdealChainStep(
                type="Reverb",
                params={
                    "decay": 40 if intent.ambience == Ambience.hall else 30,
                    "mix": 30 if intent.ambience != Ambience.dry else 10,
                },
            )
        )
    return steps


def map_from_keywords(
    *,
    song: str,
    section: Section,
    pickup: Pickup,
    connection: Connection,
    intent: ToneIntent,
) -> ToneResult:
    from pipeline.db_map import modules_from_ideal_chain

    chain = ideal_chain_from_intent(intent, section)
    gain = intent.gain_level.value if intent.gain_level is not None else None
    modules = modules_from_ideal_chain(chain, connection=connection, gain=gain)

    # 프로파일 파라미터명에 맞게 재보정
    for mod in modules:
        if not mod.enabled or not mod.effect_name:
            continue
        # 체인 raw가 이미 remap 됐어도 기본값 보강
        if not mod.params:
            mod.params = _default_params_for(mod.module.value, mod.effect_name, intent)
        mod.reason = "none-backend 키워드 규칙 (LLM 미사용)"
        mod.substitution = Substitution.exact

    return ToneResult(
        song=song,
        section=section,
        pickup=pickup,
        connection=connection,
        tone_summary="",
        source=Source.llm,  # DB 아님 — 규칙 기반 추정
        confidence=0.45,
        modules=modules,
        warnings=["LLM_BACKEND=none: 키워드 규칙으로 생성했습니다."],
        overall_tip="",
        profile_kind=get_profile_kind(),
    )
