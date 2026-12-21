"""데모/시연용 resolve_payload (디스크 캐시 포함)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

import streamlit as st
from dotenv import load_dotenv

from core.demo_cache import (
    build_cache_meta,
    find_cache_for_section,
    gemini_model_name,
    load_cached,
    make_cache_key,
    profile_content_hash,
    save_cached,
)
from core.fx150 import load_profile, load_resolved_profile
from core.llm import LLMError, QuotaExceededError, get_llm_backend
from core.songs import find_recipe_match, load_songs
from pipeline.corpus import build_corpus
from pipeline.map_fx150 import run_pipeline
from pipeline.retrieve import build_index

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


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
    return {
        "result": out["result"].model_dump(mode="json"),
        "intent": out["intent"].model_dump(mode="json"),
        "trace": out["trace"].model_dump(mode="json"),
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
        alt = find_cache_for_section(
            song=song,
            artist=artist,
            section=section,
            pickup=pickup,
            connection=connection,
            profile_hash=p_hash,
            profile_kind=p_kind,
            model=model,
        )
        if alt is not None:
            return _payload_from_cache_doc(alt, cache_key=str(alt.get("cache_key") or key))
        raise LLMError(
            "캐시 미스인데 API 키가 없습니다. LLM_BACKEND=none 또는 캐시를 사용하세요."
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
            song=song,
            artist=artist,
            section=section,
            pickup=pickup,
            connection=connection,
            profile_hash=p_hash,
            profile_kind=p_kind,
            model=model,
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
