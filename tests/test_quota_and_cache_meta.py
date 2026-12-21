"""한도 오류 분리 · 캐시 메타/배지 분기 테스트."""

from __future__ import annotations

from typing import Any, List, Type

import pytest
from pydantic import BaseModel

from core.demo_cache import (
    BADGE_DEV,
    BADGE_LLM_CACHE,
    BADGE_OFFLINE,
    CACHE_SCHEMA_VERSION,
    build_cache_meta,
    cache_badge_messages,
    find_cache_for_section,
    infer_generated_by,
    migrate_cache_file,
    save_cached,
    load_cached,
)
from core import demo_cache
from core.fx150 import load_profile, clear_profile
from core import fx150
from core.llm import QuotaExceededError, is_quota_error
from pipeline.map_fx150 import MAX_RETRIES, map_with_validation
from schemas import Connection, LLMToneResult, Pickup, Section
from tests.test_pipeline import _intent


ROOT = fx150.ROOT


@pytest.fixture
def dev_profile():
    load_profile(ROOT / "data" / "fx150.dev.json")
    yield
    clear_profile()


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    d = tmp_path / "demo_cache"
    d.mkdir()
    monkeypatch.setattr(demo_cache, "CACHE_DIR", d)
    return d


def test_is_quota_error_detection():
    assert is_quota_error(Exception("429 RESOURCE_EXHAUSTED quota exceeded"))
    assert is_quota_error(Exception("You exceeded your current quota"))
    assert not is_quota_error(Exception("validation failed"))


def test_quota_error_not_retried(dev_profile):
    calls: List[Type[BaseModel]] = []

    def caller(prompt: str, schema_model: Type[BaseModel]) -> Any:
        calls.append(schema_model)
        raise QuotaExceededError("API 한도 초과 — 캐시된 곡을 선택하세요")

    with pytest.raises(QuotaExceededError):
        map_with_validation(
            song="X",
            artist="Y",
            section=Section.verse,
            pickup=Pickup.humbucker,
            connection=Connection.direct,
            intent=_intent(),
            recipe=None,
            hits=[],
            caller=caller,
        )
    # 한도 오류는 검증 재시도(최대 2회)와 분리 — 1회만 호출
    assert len(calls) == 1
    assert calls[0] is LLMToneResult


def test_validation_still_retries(dev_profile):
    """일반 파싱 실패는 기존처럼 재시도한다."""
    n = {"i": 0}

    def caller(prompt: str, schema_model: Type[BaseModel]) -> Any:
        n["i"] += 1
        raise ValueError("boom parse")

    with pytest.raises(ValueError):
        map_with_validation(
            song="X",
            artist="Y",
            section=Section.verse,
            pickup=Pickup.humbucker,
            connection=Connection.direct,
            intent=_intent(),
            recipe=None,
            hits=[],
            caller=caller,
        )
    assert n["i"] == MAX_RETRIES + 1


def test_badge_llm_vs_offline_vs_dev():
    assert cache_badge_messages(
        from_cache=True, generated_by="llm", profile_kind="verified"
    ) == [BADGE_LLM_CACHE]
    assert cache_badge_messages(
        from_cache=True, generated_by="offline_recipe", profile_kind="verified"
    ) == [BADGE_OFFLINE]
    assert BADGE_DEV in cache_badge_messages(
        from_cache=True, generated_by="llm", profile_kind="dev"
    )
    assert cache_badge_messages(
        from_cache=False, generated_by=None, profile_kind="verified"
    ) == []


def test_infer_offline_from_legacy_flag():
    assert infer_generated_by({"offline_prewarm": True}) == "offline_recipe"
    assert infer_generated_by({}) == "llm"


def test_normalize_and_migrate(cache_dir, tmp_path):
    key = "abc123"
    path = save_cached(
        key,
        payload={"result": {"tone_summary": "t"}, "intent": {}, "trace": {}},
        meta=build_cache_meta(
            song="S",
            artist="A",
            section="solo",
            pickup="humbucker",
            connection="amp_input",
            profile_hash="h",
            model="gemini-2.5-flash",
            generated_by="llm",
            profile_kind="dev",
        ),
    )
    hit = load_cached(key)
    assert hit is not None
    meta = hit["meta"]
    assert meta["generated_by"] == "llm"
    assert meta["profile_kind"] == "dev"
    assert meta["model"]
    assert meta["generated_at"]
    assert meta["cache_schema"] == CACHE_SCHEMA_VERSION

    # 레거시 파일 마이그레이션
    legacy = cache_dir / "legacy.json"
    legacy.write_text(
        '{"cache_key":"legacy","meta":{"song":"S","artist":"A","section":"verse",'
        '"offline_prewarm":true,"saved_at":"2020-01-01T00:00:00+00:00"},'
        '"result":{"overall_tip":"offline"}}',
        encoding="utf-8",
    )
    assert migrate_cache_file(legacy, default_profile_kind="dev")
    import json

    migrated = json.loads(legacy.read_text(encoding="utf-8"))
    assert migrated["meta"]["generated_by"] == "offline_recipe"
    assert "offline_prewarm" not in migrated["meta"]
    assert migrated["meta"]["profile_kind"] == "dev"
    assert migrated["meta"]["cache_schema"] == 1


def test_cache_fallback_requires_all_request_conditions(cache_dir):
    save_cached(
        "exact",
        payload={"result": {"tone_summary": "t"}},
        meta=build_cache_meta(
            song="S",
            artist="A",
            section="verse",
            pickup="humbucker",
            connection="direct",
            profile_hash="hash",
            model="model",
            generated_by="offline_recipe",
            profile_kind="names_only",
        ),
    )
    base = dict(
        song="S",
        artist="A",
        section="verse",
        connection="direct",
        profile_hash="hash",
        profile_kind="names_only",
        model="model",
    )
    assert find_cache_for_section(**base, pickup="humbucker") is not None
    assert find_cache_for_section(**base, pickup="single_coil") is None


def test_usage_counter(tmp_path, monkeypatch):
    from core import usage
    from datetime import date

    p = tmp_path / "usage.json"
    monkeypatch.setattr(usage, "USAGE_PATH", p)
    d = date(2026, 1, 2)
    assert usage.today_call_count(on=d) == 0
    assert usage.record_llm_call(on=d) == 1
    assert usage.record_llm_call(on=d) == 2
    assert usage.today_call_count(on=d) == 2
    usage.record_attempt(on=d)
    usage.record_fail(on=d, is_429=True)
    stats = usage.today_stats(on=d)
    assert stats["success"] == 2
    assert stats["attempts"] >= 1
    assert stats["fail_429"] == 1
