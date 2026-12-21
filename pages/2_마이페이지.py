"""마이페이지 — 저장·수정·덮어쓰기·삭제."""

from __future__ import annotations

from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from core.fx150 import load_resolved_profile
from core.my_tones import delete_tone, get_tone, list_tones, save_tone
from schemas import ToneResult
from ui.guide import PATH_SOURCE_KO, SECTION_LABEL, inject_css, render_guide, render_hero

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

st.set_page_config(
    page_title="마이페이지 · ToneLens",
    page_icon="🎸",
    layout="centered",
    initial_sidebar_state="collapsed",
)


def _payload_key(tone_id: str) -> str:
    return f"mp_payload_{tone_id}"


def main() -> None:
    inject_css()
    try:
        load_resolved_profile()
    except Exception:
        pass

    render_hero(
        headline="마이페이지",
        subtitle="저장한 톤을 다시 보고, 수정·덮어쓰기·삭제할 수 있어요. 음원 파일은 보관하지 않습니다.",
    )

    n1, n2 = st.columns(2)
    with n1:
        if st.button("← 홈", width="stretch", key="mp_home"):
            st.switch_page("app.py")
    with n2:
        if st.button("새 곡 만들기 →", type="primary", width="stretch", key="mp_new"):
            st.switch_page("pages/1_새_곡_톤메이킹.py")

    tones = list_tones()
    if not tones:
        st.markdown(
            """
            <div class="how">
              아직 저장된 톤이 없어요.<br/>
              톤메이킹에서 가이드를 만든 뒤 <b>마이페이지에 저장</b>을 눌러 주세요.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    st.caption(f"총 {len(tones)}개 · 같은 곡·구간은 저장 시 자동 덮어쓰기")

    for t in tones:
        sec_ko = SECTION_LABEL.get(t.section.value, t.section.value)
        src = PATH_SOURCE_KO.get(t.source, t.source)
        pk = _payload_key(t.id)
        if pk not in st.session_state:
            st.session_state[pk] = {
                "result": t.result.model_dump(mode="json"),
                "profile_kind": t.result.profile_kind,
                "audio_summary": t.audio_summary,
                "reference_metrics": (
                    t.reference_metrics.model_dump(mode="json")
                    if t.reference_metrics
                    else None
                ),
                "gfx_classification": (
                    t.gfx_classification.model_dump(mode="json")
                    if t.gfx_classification
                    else None
                ),
                "local_warnings": list(t.local_warnings),
                "song": t.song,
                "artist": t.artist,
                "section": t.section.value,
                "source": t.source,
                "pickup": t.pickup.value,
                "connection": t.connection.value,
            }

        expanded = t.id == st.session_state.get("just_saved_id")
        with st.expander(
            f"{t.song} — {t.artist} · {sec_ko} · {t.created_at[:10]} · {src}",
            expanded=expanded,
        ):
            if t.audio_summary:
                st.write(t.audio_summary)

            render_guide(
                st.session_state[pk],
                state_key=pk,
                show_followup=True,
                key_prefix=f"mp_{t.id}",
            )
            payload = st.session_state[pk]
            result = ToneResult.model_validate(payload["result"])

            b1, b2, b3 = st.columns(3)
            with b1:
                if st.button(
                    "수정 저장", type="primary", key=f"save_{t.id}", width="stretch"
                ):
                    save_tone(
                        song=t.song,
                        artist=t.artist,
                        section=t.section,
                        pickup=t.pickup,
                        connection=t.connection,
                        result=result,
                        audio_summary=t.audio_summary,
                        reference_metrics=t.reference_metrics,
                        gfx_classification=t.gfx_classification,
                        local_warnings=t.local_warnings,
                        source=t.source,
                        tone_id=t.id,
                        overwrite_same_slot=True,
                    )
                    st.session_state["just_saved_id"] = t.id
                    st.success("덮어썼어요.")
                    st.rerun()
            with b2:
                if st.button("원래대로", key=f"reset_{t.id}", width="stretch"):
                    fresh = get_tone(t.id)
                    if fresh:
                        st.session_state[pk] = {
                            "result": fresh.result.model_dump(mode="json"),
                            "profile_kind": fresh.result.profile_kind,
                            "audio_summary": fresh.audio_summary,
                            "reference_metrics": (
                                fresh.reference_metrics.model_dump(mode="json")
                                if fresh.reference_metrics
                                else None
                            ),
                            "gfx_classification": (
                                fresh.gfx_classification.model_dump(mode="json")
                                if fresh.gfx_classification
                                else None
                            ),
                            "local_warnings": list(fresh.local_warnings),
                            "song": fresh.song,
                            "artist": fresh.artist,
                            "section": fresh.section.value,
                            "source": fresh.source,
                            "pickup": fresh.pickup.value,
                            "connection": fresh.connection.value,
                        }
                    st.rerun()
            with b3:
                if st.button("삭제", key=f"del_{t.id}", width="stretch"):
                    delete_tone(t.id)
                    st.session_state.pop(pk, None)
                    st.session_state.pop("just_saved_id", None)
                    st.rerun()


main()
