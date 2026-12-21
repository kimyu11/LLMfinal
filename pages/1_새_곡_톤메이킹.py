"""새 곡 톤메이킹 — 제목·가수 우선, 음원 분석은 선택."""

from __future__ import annotations

import html
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from core.fx150 import load_resolved_profile
from core.llm import LLMError, QuotaExceededError, has_gemini_api_key
from core.my_tones import find_same_slot, save_tone
from pipeline.audio_analyze import (
    MAX_AUDIO_BYTES,
    analyze_local_audio_evidence,
    run_audio_tone_pipeline,
    save_upload_to_temp,
)
from pipeline.explain import explain_tone
from pipeline.gfx_classifier import is_gfx_available
from pipeline.reference_metrics import ffmpeg_path
from schemas import (
    Connection,
    GfxClassification,
    Pickup,
    ReferenceMetrics,
    Section,
    ToneIntent,
    ToneResult,
)
from ui.guide import (
    CONNECTION_KO,
    PATH_SOURCE_KO,
    PICKUP_KO,
    SECTION_LABEL,
    inject_css,
    render_guide,
    render_hero,
)
from ui.resolve import resolve_payload

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

st.set_page_config(
    page_title="새 곡 톤메이킹 · ToneLens",
    page_icon="🎸",
    layout="centered",
    initial_sidebar_state="collapsed",
)


def _friendly_err(exc: BaseException) -> str:
    msg = str(exc)
    low = msg.lower()
    if "api" in low and "key" in low or "GEMINI_API_KEY" in msg:
        return "API 키가 없어 음원 분석을 할 수 없어요. 「제목·가수만」을 이용해 주세요."
    if "quota" in low or "한도" in msg or "429" in msg:
        return "오늘은 AI 사용량이 꽉 찼어요. 제목·가수로 만들거나 잠시 후 다시 시도해 주세요."
    if "15mb" in low or "너무 큽니다" in msg:
        return "음원 파일이 너무 커요 (최대 15MB). 더 짧은 클립을 올려 주세요."
    if "지원하지 않는 형식" in msg:
        return "지원 형식: mp3, wav, m4a 등. 다른 파일로 시도해 주세요."
    return f"지금은 만들 수 없어요. ({type(exc).__name__})"


def _defaults() -> None:
    st.session_state.setdefault("nt_pickup", Pickup.humbucker.value)
    st.session_state.setdefault("nt_connection", Connection.amp_input.value)


def _gear_controls(prefix: str) -> tuple[str, str, str]:
    pickup_opts = list(PICKUP_KO.keys())
    conn_opts = list(CONNECTION_KO.keys())
    with st.expander("픽업·연결·구간", expanded=True):
        pl = st.radio(
            "픽업",
            [PICKUP_KO[k] for k in pickup_opts],
            index=pickup_opts.index(st.session_state["nt_pickup"]),
            horizontal=True,
            key=f"{prefix}_pickup",
        )
        pickup = pickup_opts[[PICKUP_KO[k] for k in pickup_opts].index(pl)]
        st.session_state["nt_pickup"] = pickup
        cl = st.radio(
            "연결",
            [CONNECTION_KO[k] for k in conn_opts],
            index=conn_opts.index(st.session_state["nt_connection"]),
            horizontal=True,
            key=f"{prefix}_conn",
        )
        connection = conn_opts[[CONNECTION_KO[k] for k in conn_opts].index(cl)]
        st.session_state["nt_connection"] = connection
        section = st.selectbox(
            "구간",
            options=[s.value for s in Section],
            format_func=lambda x: SECTION_LABEL[x],
            index=1,
            key=f"{prefix}_sec",
        )
    return (
        st.session_state["nt_pickup"],
        st.session_state["nt_connection"],
        st.session_state.get(f"{prefix}_sec", "verse"),
    )


def _set_payload_from_resolve(
    *,
    song: str,
    artist: str,
    section: str,
    pickup: str,
    connection: str,
    source: str,
) -> None:
    payload = resolve_payload(
        song=song,
        artist=artist,
        section=section,
        pickup=pickup,
        connection=connection,
    )
    result = ToneResult.model_validate(payload["result"])
    if payload.get("intent"):
        intent = ToneIntent.model_validate(payload["intent"])
        result = explain_tone(intent, result)
        payload["result"] = result.model_dump(mode="json")
    payload["song"] = song
    payload["artist"] = artist
    payload["section"] = section
    payload["pickup"] = pickup
    payload["connection"] = connection
    payload["source"] = source
    payload["audio_summary"] = ""
    payload["dirty"] = True
    st.session_state["new_tone_payload"] = payload
    st.session_state.pop("just_saved_id", None)


def _save_current_payload() -> None:
    payload = st.session_state.get("new_tone_payload")
    if not payload:
        st.warning("먼저 톤 가이드를 만들어 주세요.")
        return
    result = ToneResult.model_validate(payload["result"])
    song = payload.get("song") or result.song
    artist = payload.get("artist") or ""
    section = payload.get("section") or result.section
    existing = find_same_slot(song=song, artist=artist, section=section)
    saved = save_tone(
        song=song,
        artist=artist,
        section=section,
        pickup=payload.get("pickup") or result.pickup,
        connection=payload.get("connection") or result.connection,
        result=result,
        audio_summary=payload.get("audio_summary") or "",
        reference_metrics=(
            ReferenceMetrics.model_validate(payload["reference_metrics"])
            if payload.get("reference_metrics")
            else None
        ),
        gfx_classification=(
            GfxClassification.model_validate(payload["gfx_classification"])
            if payload.get("gfx_classification")
            else None
        ),
        local_warnings=list(payload.get("local_warnings") or []),
        source=payload.get("source") or "title",
        overwrite_same_slot=True,
    )
    payload["dirty"] = False
    st.session_state["new_tone_payload"] = payload
    st.session_state["just_saved_id"] = saved.id
    st.session_state["just_saved_title"] = f"{saved.song} — {saved.artist}"
    st.session_state["just_saved_overwrite"] = existing is not None


def main() -> None:
    inject_css()
    load_resolved_profile()
    _defaults()

    render_hero(
        headline="톤메이킹",
        subtitle="곡 제목과 가수만 입력해도 바로 시작할 수 있어요. 음원을 직접 분석할 때만 API 키가 필요합니다.",
    )

    n1, n2 = st.columns(2)
    with n1:
        if st.button("← 홈", width="stretch"):
            st.switch_page("app.py")
    with n2:
        if st.button("마이페이지 →", width="stretch"):
            st.switch_page("pages/2_마이페이지.py")

    if st.session_state.get("just_saved_id"):
        ow = st.session_state.pop("just_saved_overwrite", False)
        verb = "덮어썼어요" if ow else "저장했어요"
        st.success(f"{verb}: {st.session_state.get('just_saved_title', '')}")
        if st.button("마이페이지에서 보기", type="primary", key="goto_saved"):
            st.session_state.pop("just_saved_id", None)
            st.switch_page("pages/2_마이페이지.py")

    tab_title, tab_audio = st.tabs(["제목·가수", "음원 분석"])

    with tab_title:
        st.markdown(
            '<div class="how">제목·가수로 톤을 추정합니다. 키 없이 동작하지만, '
            "곡 DB에 없는 곡은 추측 품질이 낮을 수 있어요.</div>",
            unsafe_allow_html=True,
        )
        song = st.text_input("곡 제목", placeholder="예: Enter Sandman", key="title_song")
        artist = st.text_input("가수", placeholder="예: Metallica", key="title_artist")
        pickup, connection, section = _gear_controls("title")
        if st.button("가이드 만들기", type="primary", width="stretch", key="title_go"):
            if not (song or "").strip() or not (artist or "").strip():
                st.error("곡 제목과 가수를 입력해 주세요.")
            else:
                try:
                    with st.spinner("만드는 중…"):
                        _set_payload_from_resolve(
                            song=song.strip(),
                            artist=artist.strip(),
                            section=section,
                            pickup=pickup,
                            connection=connection,
                            source="title",
                        )
                    st.rerun()
                except Exception as e:
                    st.error(_friendly_err(e))

    with tab_audio:
        has_key = has_gemini_api_key()
        if has_key:
            st.markdown(
                '<div class="how">음원을 올리면 AI가 듣고 톤을 잡습니다. Gemini를 사용합니다.</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="how">음원 분석은 API 키가 필요합니다. '
                "키 없이 쓰려면 「제목·가수」를 이용해 주세요.</div>",
                unsafe_allow_html=True,
            )
        dsp_state = "WAV 가능" if not ffmpeg_path() else "압축 음원 포함 가능"
        gfx_state = "준비됨" if is_gfx_available() else "선택 모델 미설치"
        st.caption(
            f"로컬 정량 측정: {dsp_state} · GFX 드라이브 분류(실험): {gfx_state}"
        )
        song_a = st.text_input("곡 제목", key="audio_song")
        artist_a = st.text_input("가수", key="audio_artist")
        uploaded = st.file_uploader(
            "음원 (mp3/wav/m4a, 최대 15MB)",
            type=["mp3", "wav", "m4a", "ogg", "flac", "aac"],
            key="audio_upload",
        )
        pickup, connection, section = _gear_controls("audio")
        if st.button(
            "로컬 근거 미리보기",
            width="stretch",
            key="audio_local_preview_go",
            disabled=uploaded is None,
        ):
            data = uploaded.getvalue() if uploaded is not None else b""
            if len(data) > MAX_AUDIO_BYTES:
                st.error("음원 파일이 너무 커요 (최대 15MB).")
            else:
                tmp_path = None
                try:
                    with st.spinner("로컬에서 스펙트럼·드라이브 계열 분석 중…"):
                        tmp_path = save_upload_to_temp(
                            data, filename=uploaded.name if uploaded else "audio.wav"
                        )
                        local = analyze_local_audio_evidence(tmp_path)
                    st.session_state["audio_local_preview"] = {
                        "filename": uploaded.name if uploaded else "",
                        "reference_metrics": (
                            local["reference_metrics"].model_dump(mode="json")
                            if local.get("reference_metrics")
                            else None
                        ),
                        "gfx_classification": (
                            local["gfx_classification"].model_dump(mode="json")
                            if local.get("gfx_classification")
                            else None
                        ),
                        "local_warnings": local.get("local_warnings") or [],
                    }
                except Exception as e:
                    st.error(_friendly_err(e))
                finally:
                    if tmp_path is not None:
                        Path(tmp_path).unlink(missing_ok=True)

        preview = st.session_state.get("audio_local_preview")
        if preview and (
            uploaded is None or preview.get("filename") == uploaded.name
        ):
            metrics = preview.get("reference_metrics")
            if metrics:
                m1, m2, m3 = st.columns(3)
                m1.metric("스펙트럼 중심", f"{metrics['spectral_centroid_hz']:.0f} Hz")
                m2.metric("95% rolloff", f"{metrics['rolloff95_hz']:.0f} Hz")
                m3.metric("기울기", f"{metrics['slope_db_per_oct']:.1f} dB/oct")
            gfx = preview.get("gfx_classification")
            if gfx and gfx.get("top"):
                labels = " · ".join(
                    f"{item['label']} {item['confidence']:.0%}"
                    for item in gfx["top"]
                )
                st.caption(f"GFX CNN 실험 근거: {labels}")
            for warning in preview.get("local_warnings") or []:
                st.caption(f"로컬 분석 제한: {warning}")

        if st.button(
            "음원으로 가이드 만들기",
            type="primary",
            width="stretch",
            key="audio_go",
            disabled=not has_key,
        ):
            if not (song_a or "").strip() or not (artist_a or "").strip():
                st.error("곡 제목과 가수를 입력해 주세요.")
            elif uploaded is None:
                st.error("음원 파일을 첨부해 주세요.")
            else:
                data = uploaded.getvalue()
                if len(data) > MAX_AUDIO_BYTES:
                    st.error("음원 파일이 너무 커요 (최대 15MB).")
                else:
                    tmp_path = None
                    try:
                        with st.spinner("음원 듣는 중…"):
                            tmp_path = save_upload_to_temp(
                                data, filename=uploaded.name
                            )
                            out = run_audio_tone_pipeline(
                                audio_path=tmp_path,
                                song=song_a.strip(),
                                artist=artist_a.strip(),
                                pickup=pickup,
                                connection=connection,
                                section=section,
                            )
                        result = out["result"]
                        st.session_state["new_tone_payload"] = {
                            "result": result.model_dump(mode="json"),
                            "intent": out["intent"].model_dump(mode="json"),
                            "llm_calls": out["llm_calls"],
                            "profile_kind": result.profile_kind,
                            "audio_summary": out["analysis"].audio_summary,
                            "reference_metrics": (
                                out["reference_metrics"].model_dump(mode="json")
                                if out.get("reference_metrics")
                                else None
                            ),
                            "gfx_classification": (
                                out["gfx_classification"].model_dump(mode="json")
                                if out.get("gfx_classification")
                                else None
                            ),
                            "local_warnings": out.get("local_warnings") or [],
                            "section": out["section"].value,
                            "song": song_a.strip(),
                            "artist": artist_a.strip(),
                            "pickup": pickup,
                            "connection": connection,
                            "source": "audio",
                            "dirty": True,
                        }
                        st.session_state.pop("just_saved_id", None)
                        st.rerun()
                    except QuotaExceededError as e:
                        st.error(_friendly_err(e))
                    except LLMError as e:
                        st.error(_friendly_err(e))
                    except Exception as e:
                        st.error(_friendly_err(e))
                    finally:
                        if tmp_path is not None:
                            try:
                                Path(tmp_path).unlink(missing_ok=True)
                            except Exception:
                                pass

    payload = st.session_state.get("new_tone_payload")
    if payload:
        st.divider()
        if payload.get("dirty", True):
            st.caption("아직 저장하지 않았어요. 새로고침하면 결과가 사라질 수 있습니다.")
        sec = payload.get("section") or ""
        st.markdown(
            f"""
            <div class="result-head">
              <div>
                <h3>{html.escape(str(payload.get('song') or ''))} · {html.escape(SECTION_LABEL.get(sec, sec))}</h3>
                <p>{html.escape(str(payload.get('artist') or ''))} · {html.escape(str(PATH_SOURCE_KO.get(payload.get('source'), payload.get('source'))))}</p>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        render_guide(payload, state_key="new_tone_payload", key_prefix="new")
        # follow-up marks dirty
        if st.session_state.get("new_tone_payload") is not payload:
            st.session_state["new_tone_payload"]["dirty"] = True

        c1, c2 = st.columns(2)
        with c1:
            same = find_same_slot(
                song=str(payload.get("song") or ""),
                artist=str(payload.get("artist") or ""),
                section=str(payload.get("section") or "verse"),
            )
            save_label = "같은 곡 덮어쓰기" if same else "마이페이지에 저장"
            if st.button(save_label, type="primary", width="stretch", key="save_new"):
                try:
                    _save_current_payload()
                    st.rerun()
                except Exception as e:
                    st.error(_friendly_err(e))
        with c2:
            if st.button("결과 지우기", width="stretch", key="clear_new"):
                st.session_state.pop("new_tone_payload", None)
                st.session_state.pop("just_saved_id", None)
                st.rerun()


main()
