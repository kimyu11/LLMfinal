"""디스크 데모 캐시 테스트."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import demo_cache
from core.demo_cache import (
    load_cached,
    make_cache_key,
    profile_content_hash,
    save_cached,
)


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    d = tmp_path / "demo_cache"
    d.mkdir()
    monkeypatch.setattr(demo_cache, "CACHE_DIR", d)
    return d


def test_cache_key_stable_and_changes_with_profile_hash():
    k1 = make_cache_key(
        song="A",
        artist="B",
        section="solo",
        pickup="humbucker",
        connection="amp_input",
        profile_hash="aaaa",
        model="gemini-2.5-flash",
        profile_kind="dev",
    )
    k2 = make_cache_key(
        song="A",
        artist="B",
        section="solo",
        pickup="humbucker",
        connection="amp_input",
        profile_hash="aaaa",
        model="gemini-2.5-flash",
        profile_kind="dev",
    )
    assert k1 == k2
    k3 = make_cache_key(
        song="A",
        artist="B",
        section="solo",
        pickup="humbucker",
        connection="amp_input",
        profile_hash="bbbb",
        model="gemini-2.5-flash",
        profile_kind="dev",
    )
    assert k1 != k3
    k4 = make_cache_key(
        song="A",
        artist="B",
        section="solo",
        pickup="humbucker",
        connection="amp_input",
        profile_hash="aaaa",
        model="gemini-2.5-flash",
        profile_kind="category_only",
    )
    assert k1 != k4


def test_profile_hash_changes_when_file_changes(tmp_path):
    p = tmp_path / "fx.json"
    p.write_text('{"x": 1}', encoding="utf-8")
    h1 = profile_content_hash(p)
    p.write_text('{"x": 2}', encoding="utf-8")
    h2 = profile_content_hash(p)
    assert h1 != h2


def test_save_load_roundtrip(cache_dir):
    key = make_cache_key(
        song="Smells Like Teen Spirit",
        artist="Nirvana",
        section="solo",
        pickup="humbucker",
        connection="amp_input",
        profile_hash="deadbeef",
        model="gemini-2.5-flash",
    )
    payload = {
        "result": {"song": "Smells Like Teen Spirit", "tone_summary": "t"},
        "intent": {"genre": "grunge"},
        "trace": {"attempts": 1},
        "match_kind": "exact",
        "recipe_hit": True,
        "index_warnings": [],
        "embed_load_seconds": 0.1,
        "dense_ok": True,
    }
    path = save_cached(
        key,
        payload=payload,
        meta={
            "song": "Smells Like Teen Spirit",
            "artist": "Nirvana",
            "section": "solo",
            "pickup": "humbucker",
            "connection": "amp_input",
            "profile_hash": "deadbeef",
            "model": "gemini-2.5-flash",
            "generated_by": "llm",
            "profile_kind": "dev",
        },
    )
    assert path.is_file()
    hit = load_cached(key)
    assert hit is not None
    assert hit["result"]["tone_summary"] == "t"
    assert hit["match_kind"] == "exact"
    assert hit["meta"]["generated_by"] == "llm"
    assert hit["meta"]["profile_kind"] == "dev"
    assert hit["meta"]["generated_at"]
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert "GEMINI_API_KEY" not in json.dumps(raw)


def test_reject_secret_fields(cache_dir):
    key = "abc"
    with pytest.raises(ValueError, match="비밀"):
        save_cached(
            key,
            payload={"result": {"ok": True}, "api_key": "SECRET"},
            meta={"song": "x"},
        )
