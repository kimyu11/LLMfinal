"""ToneLens Streamlit 앱 (Phase 4-D: 병렬 구간 · 디스크 캐시 · 타이밍)."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import streamlit as st
from dotenv import load_dotenv

from core.demo_cache import (
    BADGE_DEV,
    BADGE_OFFLINE,
    CATEGORY_UI_BANNER,
    QUOTA_OFFLINE_BANNER,
    QUOTA_USER_MSG,
    build_cache_meta,
    cache_badge_messages,
    find_cache_for_section,
    gemini_model_name,
    load_cached,
    make_cache_key,
    migrate_cache_dir,
    profile_content_hash,
    save_cached,
)
from core.fx150 import load_profile, load_resolved_profile
from core.llm import LLMError, QuotaExceededError, get_llm_backend
from core.songs import find_recipe_match, load_songs
from core.usage import today_stats
from pipeline.corpus import build_corpus
from pipeline.followup import apply_followup
from pipeline.map_fx150 import apply_params_real, run_pipeline
from pipeline.retrieve import build_index
from core.rules import finalize
from schemas import Connection, ModuleName, Pickup, PipelineTrace, Section, ToneResult

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

st.set_page_config(page_title="ToneLens", page_icon="🎸", layout="wide")

ALL_SECTIONS = [s.value for s in Section]


@st.cache_resource
def get_profile_bundle():
    profile, profile_kind, path = load_resolved_profile()
    return profile, profile_kind, str(path)


@st.cache_resource
def get_song_db():
    note, songs = load_songs()
    return note, songs


@st.cache_resource
def get_retrieval_index():
    """검색 인덱스 1회 빌드 (임베딩 실패 시 BM25 폴백)."""
    profile, profile_kind, path = get_profile_bundle()
    chunks = build_corpus(
        profile=profile,
        is_dev_profile=(profile_kind == "dev"),
        profile_path=Path(path),
    )
    return build_index(chunks)


def _has_api_key() -> bool:
    if os.getenv("GEMINI_API_KEY", "").strip():
        return True
    try:
        return bool(str(st.secrets.get("GEMINI_API_KEY", "")).strip())
    except Exception:
        return False


def _payload_from_cache_doc(doc: Dict[str, Any], *, cache_key: str) -> Dict[str, Any]:
    meta = doc.get("meta") or {}
    return {
        "result": doc["result"],
        "intent": doc.get("intent"),
        "trace": doc.get("trace"),
        "recipe_hit": doc.get("recipe_hit"),
        "match_kind": doc.get("match_kind", "none"),
        "index_warnings": doc.get("index_warnings") or [],
        "embed_load_seconds": doc.get("embed_load_seconds"),
        "dense_ok": doc.get("dense_ok"),
        "from_cache": True,
        "cache_key": cache_key,
        "cache_meta": meta,
        "generated_by": meta.get("generated_by"),
        "profile_kind": meta.get("profile_kind"),
    }


def _run_pipeline_payload(
    *,
    song: str,
    artist: str,
    section: str,
    pickup: str,
    connection: str,
    retrieval_mode: str,
    profile_path: str,
    songs: list,
    index,
) -> Dict[str, Any]:
    """스레드 안전: Streamlit 캐시 객체를 인자로 받아 파이프라인만 실행."""
    load_profile(profile_path)
    match = find_recipe_match(songs, song, artist)
    out = run_pipeline(
        song=song,
        artist=artist,
        section=section,
        pickup=pickup,
        connection=connection,
        recipe=match.recipe,
        match=match,
        songs=songs,
        index=index,
        retrieval_mode=retrieval_mode,
    )
    result: ToneResult = out["result"]
    intent = out["intent"]
    trace: PipelineTrace = out["trace"]
    return {
        "result": result.model_dump(mode="json"),
        "intent": intent.model_dump(mode="json"),
        "trace": trace.model_dump(mode="json"),
        "recipe_hit": match.recipe is not None,
        "match_kind": match.match_kind,
        "index_warnings": list(index.warnings),
        "embed_load_seconds": index.embed_load_seconds,
        "dense_ok": index.dense_ok,
    }


def resolve_payload(
    *,
    song: str,
    artist: str,
    section: str,
    pickup: str,
    connection: str,
    retrieval_mode: str = "hybrid",
    use_disk_cache: bool = True,
    write_disk_cache: bool = True,
) -> Dict[str, Any]:
    """디스크 캐시 우선 조회 후 미스 시 파이프라인. 한도 초과 시 캐시 폴백."""
    _, p_kind, profile_path = get_profile_bundle()
    _, songs = get_song_db()
    index = get_retrieval_index()
    p_hash = profile_content_hash(profile_path)
    model = gemini_model_name()
    backend = get_llm_backend()
    key = make_cache_key(
        song=song,
        artist=artist,
        section=section,
        pickup=pickup,
        connection=connection,
        profile_hash=p_hash,
        model=model,
        profile_kind=p_kind,
    )

    if use_disk_cache:
        hit = load_cached(key)
        if hit is not None and hit.get("result") is not None:
            return _payload_from_cache_doc(hit, cache_key=key)

    can_run_offline = backend in ("", "none")
    if not can_run_offline and not _has_api_key():
        alt = find_cache_for_section(song=song, artist=artist, section=section)
        if alt is not None:
            return _payload_from_cache_doc(alt, cache_key=str(alt.get("cache_key") or key))
        raise LLMError(
            "캐시 미스인데 API 키가 없습니다. `.env`의 GEMINI_API_KEY를 설정하거나 "
            "LLM_BACKEND=none / scripts/prewarm.py를 사용하세요."
        )

    try:
        payload = _run_pipeline_payload(
            song=song,
            artist=artist,
            section=section,
            pickup=pickup,
            connection=connection,
            retrieval_mode=retrieval_mode,
            profile_path=profile_path,
            songs=songs,
            index=index,
        )
    except QuotaExceededError:
        alt = load_cached(key) or find_cache_for_section(
            song=song, artist=artist, section=section
        )
        if alt is not None and alt.get("result") is not None:
            out = _payload_from_cache_doc(
                alt, cache_key=str(alt.get("cache_key") or key)
            )
            out["quota_fallback"] = True
            out["generated_by"] = "offline_recipe"
            meta = dict(out.get("cache_meta") or {})
            meta["generated_by"] = "offline_recipe"
            out["cache_meta"] = meta
            return out
        raise

    llm_calls = int((payload.get("trace") or {}).get("llm_calls") or 0)
    generated_by = "offline_recipe" if llm_calls == 0 else "llm"

    if write_disk_cache:
        save_cached(
            key,
            payload=payload,
            meta=build_cache_meta(
                song=song,
                artist=artist,
                section=section,
                pickup=pickup,
                connection=connection,
                profile_hash=p_hash,
                model=model,
                generated_by=generated_by,  # type: ignore[arg-type]
                profile_kind=p_kind,
                retrieval_mode=retrieval_mode,
            ),
        )
    payload["from_cache"] = False
    payload["cache_key"] = key
    payload["generated_by"] = generated_by
    payload["profile_kind"] = p_kind
    payload["cache_meta"] = {
        "generated_by": generated_by,
        "profile_kind": p_kind,
        "model": model,
    }
    return payload


def _render_result(result: ToneResult, payload: dict) -> None:
    _, live_kind, _ = get_profile_bundle()
    kind = (
        payload.get("profile_kind")
        or (payload.get("cache_meta") or {}).get("profile_kind")
        or result.profile_kind
        or live_kind
    )
    badges = cache_badge_messages(
        from_cache=bool(payload.get("from_cache")),
        generated_by=payload.get("generated_by")
        or (payload.get("cache_meta") or {}).get("generated_by"),
        profile_kind=kind,
    )
    if not payload.get("from_cache"):
        if live_kind == "dev" and BADGE_DEV not in badges:
            badges = list(badges) + [BADGE_DEV]

    if payload.get("quota_fallback"):
        if BADGE_OFFLINE not in badges:
            badges = list(badges) + [BADGE_OFFLINE]
        st.warning(QUOTA_OFFLINE_BANNER)
        st.error(QUOTA_USER_MSG)

    for b in badges:
        if b.startswith("⚠️") or "오프라인" in b:
            st.warning(b)
        else:
            st.info(f"📦 **{b}**")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("source", result.source.value)
    c2.metric("confidence", f"{result.confidence:.2f}")
    c3.metric("곡 DB", payload.get("match_kind", "-"))
    llm_calls = (payload.get("trace") or {}).get("llm_calls")
    c4.metric("llm_calls", llm_calls if llm_calls is not None else "-")
    st.write(result.tone_summary)
    st.write(f"**팁:** {result.overall_tip}")

    if result.warnings:
        st.subheader("Warnings")
        for w in result.warnings:
            st.warning(w)

    st.subheader("모듈")
    category_mode = kind == "category_only"
    for mod in result.modules:
        if mod.module == ModuleName.FX_Loop:
            st.markdown(
                f"### {mod.module.value}  "
                f"{'🟢 ON' if mod.enabled else '⚪ OFF'}"
            )
            st.info("FX_Loop 위치는 장비에서 직접 설정하세요.")
            if mod.reason:
                st.caption(mod.reason)
            continue

        badge = mod.substitution.value
        st.markdown(
            f"### {mod.module.value}  "
            f"{'🟢 ON' if mod.enabled else '⚪ OFF'}  "
            f"`{badge}`"
        )
        if category_mode and mod.effect_name:
            st.write(f"**effect:** {mod.effect_name} 계열")
            st.caption("실제 이펙트명 아님")
        else:
            st.write(f"**effect:** {mod.effect_name or '(없음)'}")
        cols = st.columns(2)
        cols[0].write("**params (0~10)**")
        cols[0].json(mod.params or {})
        cols[1].write("**params_real**")
        cols[1].json(mod.params_real if mod.params_real is not None else {})
        if mod.reason:
            st.caption(mod.reason)

    with st.expander("원본 JSON"):
        st.code(
            json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2),
            language="json",
        )


def _render_trace(payload: dict) -> None:
    if not payload.get("trace"):
        st.warning("트레이스 없음")
        return
    trace = PipelineTrace.model_validate(payload["trace"])
    st.subheader("Tone Intent")
    st.json(trace.intent.model_dump(mode="json"))

    st.subheader("소요 시간")
    if trace.timings is not None:
        t = trace.timings
        cols = st.columns(4)
        cols[0].metric("intent", f"{(t.intent_seconds or 0):.2f}s")
        cols[1].metric("retrieve", f"{(t.retrieve_seconds or 0):.2f}s")
        cols[2].metric("map", f"{(t.map_seconds or 0):.2f}s")
        cols[3].metric("total", f"{(t.total_seconds or 0):.2f}s")
    else:
        st.caption("(타이밍 정보 없음 — 캐시가 구버전이면 재생성하세요)")

    st.subheader("검색")
    st.write(f"**mode:** `{trace.retrieval_mode}`")
    st.write(f"**query:** {trace.query}")
    if payload.get("index_warnings"):
        for w in payload["index_warnings"]:
            st.warning(w)
    st.caption(
        f"dense_ok={payload.get('dense_ok')} / "
        f"embed_load_seconds={payload.get('embed_load_seconds')}"
    )

    if trace.hits:
        rows = []
        for i, h in enumerate(trace.hits, start=1):
            rows.append(
                {
                    "순위": i,
                    "id": h.id,
                    "source": h.source,
                    "bm25": h.bm25_score,
                    "dense": h.dense_score,
                    "rrf": h.rrf_score,
                    "rerank": h.rerank_score,
                    "text": (h.text[:80] + "…") if len(h.text) > 80 else h.text,
                }
            )
        st.dataframe(rows, use_container_width=True)
    else:
        st.info("검색 히트 없음")

    st.subheader("검증")
    st.write(f"**시도 횟수:** {trace.attempts}")
    st.write(f"**llm_calls:** {trace.llm_calls}")
    if trace.validation_errors:
        st.write("오류 목록:")
        for e in trace.validation_errors:
            st.code(e)
    else:
        st.success("검증 오류 없음")

    st.subheader("폴백 모듈")
    if trace.fallback_modules:
        st.write(", ".join(trace.fallback_modules))
    else:
        st.write("(없음)")

    with st.expander("trace JSON"):
        st.code(
            json.dumps(trace.model_dump(mode="json"), ensure_ascii=False, indent=2),
            language="json",
        )


def _show_payload_tabs(payload: dict, *, label: str = "", key_prefix: str = "") -> None:
    if label:
        st.markdown(f"### {label}")
    result = ToneResult.model_validate(payload["result"])
    tab_result, tab_trace, tab_edit = st.tabs(["결과", "기술 트레이스", "후속 수정"])
    with tab_result:
        _render_result(result, payload)
    with tab_trace:
        _render_trace(payload)
    with tab_edit:
        st.caption("LLM 없이 키워드 규칙으로 파라미터를 조정합니다. 예: 더 밝게, 게인 올려")
        edit_key = f"{key_prefix}followup_text"
        text = st.text_input("수정 요청", value="", key=edit_key)
        if st.button("적용", key=f"{key_prefix}followup_apply") and text.strip():
            edited, actions = apply_followup(result, text)
            if not actions:
                st.warning("인식된 수정 규칙이 없습니다.")
            else:
                edited = apply_params_real(edited)
                edited = finalize(edited)
                payload["result"] = edited.model_dump(mode="json")
                applied = [a.detail for a in actions if a.applied]
                st.success(
                    "적용: "
                    + (", ".join(applied) if applied else "(매칭만, 파라미터 변화 없음)")
                )
                _render_result(edited, payload)


def _run_all_sections_parallel(
    *,
    song: str,
    artist: str,
    pickup: str,
    connection: str,
    retrieval_mode: str,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    """4구간 병렬 생성. 반환: (성공 section→payload, 실패 section→error)."""
    results: Dict[str, Dict[str, Any]] = {}
    errors: Dict[str, str] = {}

    get_profile_bundle()
    get_song_db()
    get_retrieval_index()

    progress = st.progress(0.0, text="전체 구간 생성 중…")
    status = st.empty()
    done = 0
    total = len(ALL_SECTIONS)

    def _one(section: str) -> Tuple[str, Optional[Dict[str, Any]], Optional[str]]:
        try:
            payload = resolve_payload(
                song=song,
                artist=artist,
                section=section,
                pickup=pickup,
                connection=connection,
                retrieval_mode=retrieval_mode,
            )
            return section, payload, None
        except QuotaExceededError as e:
            return section, None, str(e)
        except Exception as e:
            return section, None, f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(_one, sec): sec for sec in ALL_SECTIONS}
        for fut in as_completed(futures):
            section, payload, err = fut.result()
            done += 1
            progress.progress(done / total, text=f"{done}/{total} 구간 완료")
            if err:
                errors[section] = err
                status.warning(f"`{section}` 실패: {err}")
            else:
                assert payload is not None
                results[section] = payload
                tag = "캐시" if payload.get("from_cache") else "생성"
                status.info(f"`{section}` {tag} 완료")

    progress.progress(1.0, text="완료")
    return results, errors


def main() -> None:
    _, profile_kind, profile_path = get_profile_bundle()

    st.title("ToneLens")
    if profile_kind == "category_only":
        st.caption("곡·구간 → FX150 톤 가이드 (카테고리 수준 · Hybrid RAG)")
    else:
        st.caption("곡·구간 → FX150 톤 가이드 (Hybrid RAG · 데모 캐시)")

    note, _ = get_song_db()
    index = get_retrieval_index()
    migrate_cache_dir(default_profile_kind=profile_kind)  # type: ignore[arg-type]

    if profile_kind == "category_only":
        st.info(CATEGORY_UI_BANNER)
    elif profile_kind == "dev":
        st.warning(
            "⚠️ 개발용 더미 프로파일 사용 중 — 실제 FX150 값이 아닙니다 "
            f"(`{profile_path}`)"
        )
    if not index.dense_ok:
        st.warning("밀집 임베딩 인덱스 없음 — BM25 단독으로 동작합니다.")
    if note:
        st.info(note)

    with st.sidebar:
        st.header("입력")
        st.caption(f"LLM_BACKEND=`{get_llm_backend()}`")
        stats = today_stats()
        st.markdown(
            f"오늘 usage — 시도 **{stats['attempts']}** / "
            f"성공 **{stats['success']}** / "
            f"실패 **{stats['fail']}** "
            f"(429: **{stats['fail_429']}**)"
        )
        song = st.text_input("곡명", value="Smells Like Teen Spirit")
        artist = st.text_input("아티스트", value="Nirvana")
        section = st.selectbox("구간", options=ALL_SECTIONS, index=1)
        pickup = st.selectbox("픽업", options=[p.value for p in Pickup], index=1)
        connection = st.selectbox(
            "연결 방식", options=[c.value for c in Connection], index=0
        )
        retrieval_mode = st.selectbox(
            "검색 모드",
            options=["hybrid", "bm25", "dense"],
            index=0,
            help="bm25 / dense / hybrid 비교",
        )
        run_one = st.button("톤 가이드 생성", type="primary")
        run_all = st.button("전체 구간 생성")

    if not run_one and not run_all:
        st.markdown(
            "왼쪽에서 입력을 고른 뒤 **톤 가이드 생성** 또는 **전체 구간 생성**을 누르세요."
        )
        return

    if run_all:
        try:
            results, errors = _run_all_sections_parallel(
                song=song,
                artist=artist,
                pickup=pickup,
                connection=connection,
                retrieval_mode=retrieval_mode,
            )
        except Exception as e:
            st.error(f"전체 구간 생성 실패: {e}")
            return

        if any(QUOTA_USER_MSG in e or "한도" in e for e in errors.values()):
            st.error(QUOTA_USER_MSG)

        if not results and errors:
            st.error("모든 구간 생성에 실패했습니다.")
            for sec, err in errors.items():
                st.code(f"{sec}: {err}")
            return

        order = [s for s in ALL_SECTIONS if s in results]
        tabs = st.tabs([s for s in order] + (["실패"] if errors else []))
        for i, sec in enumerate(order):
            with tabs[i]:
                _show_payload_tabs(results[sec], label=sec, key_prefix=f"{sec}_")
        if errors:
            with tabs[-1]:
                for sec, err in errors.items():
                    st.error(f"**{sec}**: {err}")
        return

    try:
        with st.spinner("Intent → RAG → 톤 가이드 매핑 중…"):
            payload = resolve_payload(
                song=song,
                artist=artist,
                section=section,
                pickup=pickup,
                connection=connection,
                retrieval_mode=retrieval_mode,
            )
    except QuotaExceededError as e:
        st.error(str(e) or QUOTA_USER_MSG)
        return
    except LLMError as e:
        st.error(f"LLM 호출 실패: {e}")
        return
    except Exception as e:
        st.error(f"처리 중 오류: {e}")
        return

    _show_payload_tabs(payload)


if __name__ == "__main__":
    main()
