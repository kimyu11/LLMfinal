"""하이브리드 검색: BM25 + FAISS(정규화 L2) + RRF, 옵션 리랭크."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence

import numpy as np
from rank_bm25 import BM25Okapi

from pipeline.corpus import Chunk, build_corpus
from schemas import RetrievalHit, ToneIntent

DEFAULT_EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_RERANK_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
RRF_K = 60


class Embedder(Protocol):
    def encode(
        self, texts: Sequence[str], *, normalize_embeddings: bool = True
    ) -> np.ndarray: ...


EmbedderFactory = Callable[[], Embedder]


def tokenize(text: str) -> List[str]:
    """공백 토큰 + 문자 bigram (형태소 분석기 없음)."""
    text = text.lower().strip()
    # 영숫자·한글 연속을 토큰으로, 나머지는 공백
    parts = re.findall(r"[0-9a-zA-Z가-힣]+", text)
    tokens: List[str] = []
    for p in parts:
        tokens.append(p)
        if len(p) >= 2:
            tokens.extend(p[i : i + 2] for i in range(len(p) - 1))
    return tokens


def rrf_fuse(
    ranked_lists: List[List[str]],
    *,
    k: int = RRF_K,
) -> Dict[str, float]:
    """여러 순위 리스트를 RRF로 결합. id → score."""
    scores: Dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, doc_id in enumerate(ranked, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return scores


def build_retrieval_query(
    *,
    song: str,
    section: str,
    pickup: str,
    intent: ToneIntent,
) -> str:
    """곡명 + 구간 + 픽업 + ToneIntent 요약."""
    return (
        f"{song} {section} {pickup} "
        f"{intent.genre} {intent.gain_level.value} {intent.ambience.value} "
        f"{intent.modulation.value} {intent.dynamics.value} {intent.reasoning}"
    )


@dataclass
class HybridIndex:
    chunks: List[Chunk]
    bm25: BM25Okapi
    tokenized_corpus: List[List[str]]
    embeddings: Optional[np.ndarray] = None
    faiss_index: Any = None
    embedder: Optional[Embedder] = None
    dense_ok: bool = False
    warnings: List[str] = field(default_factory=list)
    embed_load_seconds: Optional[float] = None
    id_to_chunk: Dict[str, Chunk] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.id_to_chunk = {c.id: c for c in self.chunks}


def _try_load_sentence_transformer(model_name: str) -> tuple[Optional[Embedder], float, Optional[str]]:
    t0 = time.perf_counter()
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(model_name)
        elapsed = time.perf_counter() - t0
        return model, elapsed, None
    except Exception as e:
        elapsed = time.perf_counter() - t0
        return None, elapsed, str(e)


def dense_disabled() -> bool:
    """DISABLE_DENSE=1/true 이면 밀집 임베딩·FAISS를 건너뛴다."""
    return os.getenv("DISABLE_DENSE", "").strip().lower() in ("1", "true", "yes", "on")


def build_index(
    chunks: List[Chunk],
    *,
    embedder: Optional[Embedder] = None,
    embed_model: Optional[str] = None,
) -> HybridIndex:
    """코퍼스 색인. 임베딩 실패 시 BM25만."""
    tokenized = [tokenize(c.text) for c in chunks]
    bm25 = BM25Okapi(tokenized)
    warnings: List[str] = []
    embeddings = None
    faiss_index = None
    dense_ok = False
    load_sec: Optional[float] = None

    model_name = embed_model or os.getenv("EMBED_MODEL", DEFAULT_EMBED_MODEL)

    if embedder is None and dense_disabled():
        warnings.append("DISABLE_DENSE=1: 밀집 인덱스 생략 → BM25 단독")
        load_sec = 0.0
    elif embedder is None:
        embedder, load_sec, err = _try_load_sentence_transformer(model_name)
        if err:
            warnings.append(
                f"임베딩 모델 로딩 실패 → BM25 단독 폴백: {err}"
            )
            embedder = None
    else:
        load_sec = 0.0

    if embedder is not None and chunks:
        try:
            import faiss

            texts = [c.text for c in chunks]
            emb = embedder.encode(texts, normalize_embeddings=True)
            emb = np.asarray(emb, dtype=np.float32)
            if emb.ndim == 1:
                emb = emb.reshape(1, -1)
            # 정규화 임베딩 + IndexFlatL2 (내적≈코사인 동치)
            faiss.normalize_L2(emb)
            index = faiss.IndexFlatL2(emb.shape[1])
            index.add(emb)
            embeddings = emb
            faiss_index = index
            dense_ok = True
        except Exception as e:
            warnings.append(f"FAISS/임베딩 색인 실패 → BM25 단독 폴백: {e}")
            embedder = None
            dense_ok = False

    return HybridIndex(
        chunks=chunks,
        bm25=bm25,
        tokenized_corpus=tokenized,
        embeddings=embeddings,
        faiss_index=faiss_index,
        embedder=embedder,
        dense_ok=dense_ok,
        warnings=warnings,
        embed_load_seconds=load_sec,
    )


def _bm25_search(index: HybridIndex, query: str, top_n: int) -> List[tuple[str, float]]:
    q = tokenize(query)
    if not q or not index.chunks:
        return []
    scores = index.bm25.get_scores(q)
    order = np.argsort(scores)[::-1][:top_n]
    # 소형 코퍼스에서 IDF=0으로 점수가 0이어도 순위는 반환한다.
    return [(index.chunks[i].id, float(scores[i])) for i in order]


def _dense_search(index: HybridIndex, query: str, top_n: int) -> List[tuple[str, float]]:
    if not index.dense_ok or index.embedder is None or index.faiss_index is None:
        return []
    import faiss

    q = index.embedder.encode([query], normalize_embeddings=True)
    q = np.asarray(q, dtype=np.float32)
    if q.ndim == 1:
        q = q.reshape(1, -1)
    faiss.normalize_L2(q)
    dists, idxs = index.faiss_index.search(q, min(top_n, len(index.chunks)))
    out: List[tuple[str, float]] = []
    for dist, ix in zip(dists[0], idxs[0]):
        if ix < 0:
            continue
        # L2 on normalized vec: smaller is better → similarity proxy = -dist
        out.append((index.chunks[int(ix)].id, float(-dist)))
    return out


def _maybe_rerank(
    query: str,
    hits: List[RetrievalHit],
    *,
    enabled: bool,
) -> tuple[List[RetrievalHit], List[str]]:
    warnings: List[str] = []
    if not enabled or not hits:
        return hits, warnings
    model_name = os.getenv("RERANK_MODEL", DEFAULT_RERANK_MODEL)
    try:
        from sentence_transformers import CrossEncoder

        model = CrossEncoder(model_name)
        pairs = [[query, h.text] for h in hits]
        scores = model.predict(pairs)
        for h, s in zip(hits, scores):
            h.rerank_score = float(s)
        hits = sorted(hits, key=lambda h: h.rerank_score or 0.0, reverse=True)
    except Exception as e:
        warnings.append(f"리랭커 로딩/실행 실패 → 건너뜀: {e}")
    return hits, warnings


def search(
    index: HybridIndex,
    query: str,
    *,
    mode: str = "hybrid",
    top_k: int = 4,
    rerank: Optional[bool] = None,
    candidate_n: int = 20,
) -> tuple[List[RetrievalHit], List[str]]:
    """검색. 반환: (hits, warnings)."""
    mode = (mode or "hybrid").lower()
    if mode not in ("bm25", "dense", "hybrid"):
        mode = "hybrid"

    if rerank is None:
        rerank = os.getenv("RERANK", "0").strip() not in ("0", "", "false", "False")

    warnings: List[str] = list(index.warnings)
    effective_mode = mode

    if mode in ("dense", "hybrid") and not index.dense_ok:
        warnings.append("밀집 검색 불가 — BM25로 폴백합니다.")
        effective_mode = "bm25"

    bm25_hits = _bm25_search(index, query, candidate_n)
    dense_hits = (
        _dense_search(index, query, candidate_n)
        if effective_mode in ("dense", "hybrid")
        else []
    )

    bm25_map = {i: s for i, s in bm25_hits}
    dense_map = {i: s for i, s in dense_hits}

    if effective_mode == "bm25":
        ranked_ids = [i for i, _ in bm25_hits]
        rrf_scores = {i: float(s) for i, s in bm25_hits}
    elif effective_mode == "dense":
        ranked_ids = [i for i, _ in dense_hits]
        rrf_scores = {i: float(s) for i, s in dense_hits}
    else:
        rrf_scores = rrf_fuse(
            [[i for i, _ in bm25_hits], [i for i, _ in dense_hits]],
            k=RRF_K,
        )
        ranked_ids = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)

    hits: List[RetrievalHit] = []
    for doc_id in ranked_ids[: max(top_k * 3, top_k)]:
        chunk = index.id_to_chunk.get(doc_id)
        if chunk is None:
            continue
        hits.append(
            RetrievalHit(
                id=chunk.id,
                text=chunk.text,
                source=chunk.source,
                bm25_score=bm25_map.get(doc_id),
                dense_score=dense_map.get(doc_id),
                rrf_score=rrf_scores.get(doc_id),
                rerank_score=None,
            )
        )

    hits, rw = _maybe_rerank(query, hits, enabled=bool(rerank))
    warnings.extend(rw)
    return hits[:top_k], warnings


def format_hits_for_prompt(hits: List[RetrievalHit]) -> str:
    if not hits:
        return "(검색 결과 없음)"
    blocks = []
    for h in hits:
        blocks.append(f"[{h.id}] ({h.source})\n{h.text}")
    return "\n\n".join(blocks)


def build_default_index(
    *,
    profile: Optional[Dict[str, Any]] = None,
    is_dev_profile: bool = True,
    profile_path: Optional[Any] = None,
    embedder: Optional[Embedder] = None,
) -> HybridIndex:
    chunks = build_corpus(
        profile=profile,
        is_dev_profile=is_dev_profile,
        profile_path=profile_path,
    )
    return build_index(chunks, embedder=embedder)
