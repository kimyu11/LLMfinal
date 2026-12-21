"""FX150에 옮기기용 치트시트."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from schemas import ModuleName, ToneResult
from ui.guide import MODULE_KO, SECTION_LABEL


def format_pedal_sheet(
    result: ToneResult,
    *,
    song: str = "",
    artist: str = "",
    section: Optional[str] = None,
) -> str:
    """장비 옆에 두고 따라 할 짧은 텍스트."""
    sec = section or (
        result.section.value if getattr(result, "section", None) else ""
    )
    sec_ko = SECTION_LABEL.get(sec, sec)
    title = song or result.song
    has_any_params = any(
        mod.enabled and bool(mod.params_real or mod.params)
        for mod in result.modules
        if mod.module != ModuleName.FX_Loop
    )
    value_note = (
        "값: 1(약) ~ 100(강) 상대 · 귀로 미세 조정"
        if has_any_params
        else "값: 매뉴얼 파라미터 표 미확인 · 이펙트명과 ON/OFF만 적용"
    )
    lines = [
        f"ToneLens · {title}"
        + (f" — {artist}" if artist else "")
        + (f" · {sec_ko}" if sec_ko else ""),
        value_note,
        "",
    ]
    order = 0
    for mod in result.modules:
        if mod.module == ModuleName.FX_Loop:
            continue
        if not mod.enabled:
            continue
        order += 1
        ko = MODULE_KO.get(mod.module.value, mod.module.value)
        fx = mod.effect_name or "—"
        lines.append(f"{order}. {ko} · {fx} · ON")
        params = mod.params_real if mod.params_real else (mod.params or {})
        if params:
            bits = [f"{k} {float(v):.0f}" for k, v in params.items()]
            lines.append("   " + " · ".join(bits))
        else:
            lines.append("   (파라미터 표 미확인)")
    if order == 0:
        lines.append("(켜진 모듈 없음)")
    tip = (result.overall_tip or "").strip()
    if tip:
        lines.append("")
        lines.append("팁: " + tip.replace(" · ", " / "))
    return "\n".join(lines)


def render_pedal_handoff(
    result: ToneResult,
    *,
    song: str = "",
    artist: str = "",
    section: Optional[str] = None,
    key_prefix: str = "pedal",
) -> None:
    sheet = format_pedal_sheet(
        result, song=song, artist=artist, section=section
    )
    has_any_params = any(
        mod.enabled and bool(mod.params_real or mod.params)
        for mod in result.modules
        if mod.module != ModuleName.FX_Loop
    )
    st.markdown(
        '<div class="step-label">장비에 옮기기</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <div class="how">
          FX150을 옆에 두고 <b>순서 → 이펙트 이름 → ON/OFF</b>를 맞추세요.
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.code(sheet, language=None)
    st.caption(
        "코드 박스 오른쪽 위 복사 아이콘을 사용하세요."
        + (
            " 숫자는 1~100 상대값입니다."
            if has_any_params
            else " 파라미터 값은 검증된 장비 자료가 추가된 뒤 표시됩니다."
        )
    )
