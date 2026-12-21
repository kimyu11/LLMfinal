"""템플릿 기반 톤 설명 (LLM 0회) — 사용자용 짧은 한국어."""

from __future__ import annotations

from typing import Dict, List

from schemas import GainLevel, ModuleName, ToneIntent, ToneResult

_SECTION_KO = {
    "intro": "인트로",
    "verse": "버스",
    "chorus": "후렴",
    "solo": "솔로",
}

_MODULE_KO = {
    "FX": "FX",
    "Overdrive": "오버드라이브",
    "Amp": "앰프",
    "Cab": "캐비넷",
    "NR": "노이즈 게이트",
    "EQ": "EQ",
    "Mod": "모듈레이션",
    "Delay": "딜레이",
    "Reverb": "리버브",
}

_GAIN_KO = {
    GainLevel.clean: "클린",
    GainLevel.crunch: "크런치",
    GainLevel.high_gain: "하이게인",
}

_AMB_KO = {
    "dry": "드라이",
    "room": "룸 공간감",
    "hall": "넓은 홀 공간감",
}

_MOD_KO = {
    "none": "모듈레이션 없음",
    "light": "가벼운 모듈레이션",
    "heavy": "강한 모듈레이션",
}

_PICKUP_KO = {
    "humbucker": "험버커",
    "single_coil": "싱글코일",
}

_CONN_KO = {
    "amp_input": "앰프 입력",
    "direct": "다이렉트",
}

_GENRE_KO: Dict[str, str] = {
    "grunge": "그런지",
    "blues_rock": "블루스록",
    "metal_ballad": "메탈 발라드",
    "metal": "메탈",
    "ballad": "발라드",
    "rock": "록",
    "jazz": "재즈",
    "pop": "팝",
}


def _genre_ko(genre: str) -> str:
    key = (genre or "").strip().lower().replace(" ", "_")
    return _GENRE_KO.get(key, genre.replace("_", " "))


def _enabled_chain(result: ToneResult) -> str:
    names: List[str] = []
    for m in result.modules:
        if m.enabled and m.module != ModuleName.FX_Loop:
            names.append(_MODULE_KO.get(m.module.value, m.module.value))
    return " → ".join(names) if names else "활성 모듈 없음"


def explain_tone(intent: ToneIntent, result: ToneResult) -> ToneResult:
    """tone_summary / overall_tip / reason을 짧고 읽기 쉬운 한국어로 채운다."""
    gain = _GAIN_KO.get(intent.gain_level, intent.gain_level.value)
    amb = _AMB_KO.get(intent.ambience.value, intent.ambience.value)
    mod = _MOD_KO.get(intent.modulation.value, intent.modulation.value)
    sec = _SECTION_KO.get(result.section.value, result.section.value)
    pickup = _PICKUP_KO.get(result.pickup.value, result.pickup.value)
    conn = _CONN_KO.get(result.connection.value, result.connection.value)
    genre = _genre_ko(intent.genre)
    chain = _enabled_chain(result)

    # 기존 기술 문장·DB 문구는 덮어쓴다
    dirty = (
        not result.tone_summary
        or "테스트" in result.tone_summary
        or "곡 DB" in result.tone_summary
        or "genre=" in result.tone_summary
        or "gain=" in result.tone_summary
    )
    if dirty:
        result.tone_summary = (
            f"{result.song} · {sec}\n"
            f"{genre} 느낌의 {gain} 톤, {amb}."
        )

    tips: List[str] = [
        f"켜는 순서: {chain}",
        f"픽업 {pickup} · {conn}",
    ]
    if intent.gain_level == GainLevel.high_gain:
        tips.append("하이게인이면 노이즈 게이트를 먼저 맞춰 보세요.")
    if intent.ambience.value == "dry":
        tips.append("드라이하게 가려면 딜레이·리버브는 약하게.")
    elif intent.ambience.value == "hall":
        tips.append("공간감을 더 주고 싶으면 리버브를 조금 올리세요.")
    if result.connection.value == "amp_input":
        tips.append("앰프에 꽂는 연결이면 앰프·캐비넷 모듈은 꺼 두세요.")
    if mod != "모듈레이션 없음":
        tips.append(f"{mod}을(를) 약하게 얹어 보세요.")

    tip_dirty = (
        not result.overall_tip
        or result.overall_tip.startswith("곡 DB")
        or "ideal_chain" in result.overall_tip
        or "LLM" in result.overall_tip
        or "[K" in result.overall_tip
        or "amp_input" in result.overall_tip
        or "근거" in result.overall_tip
    )
    if tip_dirty:
        result.overall_tip = " · ".join(tips)
    elif "[K" in result.overall_tip or "근거" in result.overall_tip:
        # 캐시에 붙은 근거 덩어리 제거
        result.overall_tip = " · ".join(tips)

    for mod_cfg in result.modules:
        if mod_cfg.module == ModuleName.FX_Loop:
            mod_cfg.reason = "장비에서 직접 배치"
            continue
        ko = _MODULE_KO.get(mod_cfg.module.value, mod_cfg.module.value)
        state = "ON" if mod_cfg.enabled else "OFF"
        effect = mod_cfg.effect_name or "—"
        raw = mod_cfg.reason or ""
        if (
            not raw
            or "LLM" in raw
            or "키워드" in raw
            or "ideal_chain" in raw
            or raw.startswith("[K")
            or "intent=" in raw
            or "DB 경로" in raw
        ):
            mod_cfg.reason = f"{ko} {state} · {effect}"

    return result
