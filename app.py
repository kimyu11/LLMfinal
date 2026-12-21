"""ToneLens 홈."""

from __future__ import annotations

from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from core.demo_cache import migrate_cache_dir
from core.llm import get_llm_backend, has_gemini_api_key
from core.my_tones import list_tones
from core.usage import today_stats
from ui.guide import inject_css, render_hero
from ui.resolve import get_profile_bundle, get_retrieval_index

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

st.set_page_config(
    page_title="ToneLens",
    page_icon="🎸",
    layout="centered",
    initial_sidebar_state="collapsed",
)


def main() -> None:
    inject_css()
    _, profile_kind, _ = get_profile_bundle()
    migrate_cache_dir(default_profile_kind=profile_kind)  # type: ignore[arg-type]
    try:
        get_retrieval_index()
    except Exception:
        pass

    saved_n = len(list_tones())

    render_hero(
        headline="내 곡으로<br/>FX150 톤 만들기",
        subtitle="곡 제목과 가수만 입력하거나, 음원을 직접 들려주세요. 음원 분석에만 Gemini 키가 필요합니다.",
    )

    st.markdown(
        """
        <div class="steps">
          <div class="step-card"><b>01</b><span>곡 정보 또는 음원 입력</span></div>
          <div class="step-card"><b>02</b><span>FX150 톤 가이드 확인</span></div>
          <div class="step-card"><b>03</b><span>마이페이지에 저장</span></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("톤메이킹 시작", type="primary", width="stretch"):
        st.switch_page("pages/1_새_곡_톤메이킹.py")

    my_label = f"마이페이지 ({saved_n})" if saved_n else "마이페이지"
    if st.button(my_label, width="stretch"):
        st.switch_page("pages/2_마이페이지.py")

    if has_gemini_api_key():
        st.markdown(
            '<div class="status-pill">음원 분석 사용 가능 · API 키 확인됨</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="status-pill">지금은 제목·가수로 이용 가능 · 음원 분석은 키 설정 후</div>',
            unsafe_allow_html=True,
        )

    with st.sidebar:
        with st.expander("개발용", expanded=False):
            st.caption(f"backend `{get_llm_backend()}` · profile `{profile_kind}`")
            stats = today_stats()
            st.caption(f"usage {stats['attempts']}/{stats['success']}/{stats['fail']}")


if __name__ == "__main__":
    main()
