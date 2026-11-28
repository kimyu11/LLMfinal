"""하이브리드 RAG 테스트 — 가짜 임베더, 네트워크 금지."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from pipeline.corpus import Chunk, build_corpus, parse_md_chunks
from pipeline.retrieve import (
    build_index,
    build_retrieval_query,
    rrf_fuse,
    search,
    tokenize,
)
from schemas import (
    Ambience,
    Dynamics,
    GainLevel,
    Modulation,
    ToneIntent,
)


class FakeEmbedder:
    """결정적 가짜 임베더 (다운로드/네트워크 없음)."""

    def __init__(self, dim: int = 32):
        self.dim = dim

    def encode(self, texts, *, normalize_embeddings: bool = True):
        rows = []
        for t in texts:
            v = np.zeros(self.dim, dtype=np.float32)
            for tok in tokenize(t):
                v[hash(tok) % self.dim] += 1.0
            if normalize_embeddings:
                n = float(np.linalg.norm(v))
                if n > 0:
                    v /= n
            rows.append(v)
        return np.stack(rows, axis=0)


class BrokenEmbedder:
    def encode(self, texts, *, normalize_embeddings: bool = True):
        raise RuntimeError("simulated embed failure")


ROOT = Path(__file__).resolve().parents[1]


def test_tokenize_whitespace_and_bigram():
    toks = tokenize("딜레이 솔로")
    assert "딜레이" in toks
    assert "솔로" in toks
    # 문자 bigram
    assert "딜레" in toks or "레이" in toks


def test_parse_md_chunks_effects():
    path = ROOT / "data" / "knowledge" / "effects_ko.md"
    chunks = parse_md_chunks(path)
    ids = [c.id for c in chunks]
    assert "K1" in ids
    assert "K3" in ids
    assert "K10" in ids
    delay = next(c for c in chunks if c.id == "K1")
    assert "시간차" in delay.text


def test_rrf_fusion_ranking():
    # A: x,b,c / B: b,y,z → b만 양쪽 상위 → 1위
    scores = rrf_fuse([["x", "b", "c"], ["b", "y", "z"]], k=60)
    ranked = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)
    assert ranked[0] == "b"
    assert scores["b"] > scores["x"]
    assert scores["b"] > scores["y"]


def test_hybrid_search_with_fake_embedder():
    chunks = [
        Chunk(id="K1", text="딜레이 원음 시간차 반복 솔로 입체감", source="t"),
        Chunk(id="K3", text="오버드라이브 따뜻한 왜곡 블루스 록", source="t"),
        Chunk(id="K11", text="험버커 드라이브 낮추고 고음", source="t"),
        Chunk(id="K13", text="앰프 입력 Amp Cab OFF", source="t"),
    ]
    index = build_index(chunks, embedder=FakeEmbedder())
    assert index.dense_ok is True
    hits, warnings = search(index, "솔로 딜레이 입체감", mode="hybrid", top_k=2)
    assert hits
    assert hits[0].id == "K1"
    assert hits[0].rrf_score is not None
    assert warnings == [] or isinstance(warnings, list)


def test_bm25_only_mode():
    chunks = build_corpus(profile=None, is_dev_profile=True)
    index = build_index(chunks, embedder=FakeEmbedder())
    hits, _ = search(index, "컴프레서 펑키 커팅", mode="bm25", top_k=3)
    assert any(h.id == "K8" for h in hits)


def test_embed_failure_falls_back_bm25():
    chunks = [
        Chunk(id="K3", text="오버드라이브 따뜻한 왜곡 블루스 록", source="t"),
        Chunk(id="K4", text="디스토션 메탈", source="t"),
    ]
    index = build_index(chunks, embedder=BrokenEmbedder())
    assert index.dense_ok is False
    assert any("폴백" in w or "실패" in w for w in index.warnings)
    hits, warnings = search(
        index, "오버드라이브 블루스 따뜻한 록", mode="hybrid", top_k=2
    )
    assert hits
    assert any(h.id == "K3" for h in hits)
    assert any("BM25" in w for w in warnings)


def test_dev_profile_not_in_corpus():
    from core.fx150 import load_profile
    from core import fx150

    profile = load_profile(ROOT / "data" / "fx150.dev.json")
    chunks = build_corpus(profile=profile, is_dev_profile=True)
    assert not any(c.id.startswith("FX_") for c in chunks)
    fx150.clear_profile()


def test_build_retrieval_query_contains_fields():
    intent = ToneIntent(
        genre="grunge",
        gain_level=GainLevel.crunch,
        ambience=Ambience.room,
        modulation=Modulation.none,
        dynamics=Dynamics.loose,
        reasoning="테스트",
    )
    q = build_retrieval_query(
        song="Teen Spirit",
        section="verse",
        pickup="humbucker",
        intent=intent,
    )
    assert "Teen Spirit" in q
    assert "verse" in q
    assert "humbucker" in q
    assert "grunge" in q
