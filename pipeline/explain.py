"""템플릿 기반 톤 설명 (LLM 0회)."""

from __future__ import annotations

from typing import List

from schemas import GainLevel, ModuleName, ToneIntent, ToneResult

_GAIN_KO = {
    GainLevel.clean: "클린",
    GainLevel.crunch: "크런치",
    GainLevel.high_gain: "하이게인",
}

_AMB_KO = {
    "dry": "드라이(공간감 최소)",
    "room": "룸 리버브 정도의 공간감",
    "hall": "홀 리버브처럼 넓은 공간감",
}

_MOD_KO = {
    "none": "모듈레이션 없음",
    "light": "가벼운 모듈레이션",
    "heavy": "강한 모듈레이션",
}

_DYN_KO = {
    "loose": "느슨한 다이나믹",
    "tight": "타이트한 다이나믹",
}


def _enabled_names(result: ToneResult) -> List[str]:
    return [
        m.module.value
        for m in result.modules
        if m.enabled and m.module != ModuleName.FX_Loop
    ]


def explain_tone(intent: ToneIntent, result: ToneResult) -> ToneResult:
    """tone_summary / overall_tip / 모듈 reason을 템플릿으로 보강한다."""
    gain = _GAIN_KO.get(intent.gain_level, intent.gain_level.value)
    amb = _AMB_KO.get(intent.ambience.value, intent.ambience.value)
    mod = _MOD_KO.get(intent.modulation.value, intent.modulation.value)
    dyn = _DYN_KO.get(intent.dynamics.value, intent.dynamics.value)
    on_mods = _enabled_names(result)
    chain = " → ".join(on_mods) if on_mods else "(활성 모듈 없음)"

    if not result.tone_summary or "테스트" in result.tone_summary:
        result.tone_summary = (
            f"{result.song} {result.section.value}: "
            f"{intent.genre} / {gain} / {amb} / {mod} / {dyn}"
        )

    tip_bits = [
        f"권장 체인: {chain}.",
        f"픽업={result.pickup.value}, 연결={result.connection.value}.",
    ]
    if intent.gain_level == GainLevel.high_gain:
        tip_bits.append("하이게인이면 NR을 켜고 노이즈를 먼저 정리하세요.")
    if intent.ambience.value == "dry":
        tip_bits.append("드라이 톤이면 Delay/Reverb Mix를 낮게 유지하세요.")
    elif intent.ambience.value == "hall":
        tip_bits.append("넓은 공간감이면 Reverb Decay·Mix를 살짝 올리세요.")
    if result.connection.value == "amp_input":
        tip_bits.append("앰프 입력이면 Amp/Cab은 OFF입니다.")

    if not result.overall_tip or result.overall_tip.startswith("곡 DB"):
        result.overall_tip = " ".join(tip_bits)
    elif "템플릿" not in result.overall_tip:
        result.overall_tip = f"{result.overall_tip} | " + " ".join(tip_bits)

    for mod_cfg in result.modules:
        if mod_cfg.module == ModuleName.FX_Loop:
            if not mod_cfg.reason:
                mod_cfg.reason = "장비에서 직접 배치 (user-placed)"
            continue
        if mod_cfg.reason and "LLM" not in mod_cfg.reason and "키워드" not in mod_cfg.reason:
            # 이미 구체 reason이 있으면 유지, 짧은 안내만 덧붙임
            continue
        state = "ON" if mod_cfg.enabled else "OFF"
        effect = mod_cfg.effect_name or "(없음)"
        if not mod_cfg.reason:
            mod_cfg.reason = (
                f"{mod_cfg.module.value} {state}: {effect} "
                f"(intent={intent.gain_level.value}/{intent.ambience.value})"
            )

    return result
