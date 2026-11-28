"""검색 모드별 Recall@3 비교. 사용: python eval/run_retrieval_eval.py"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.corpus import build_corpus
from pipeline.retrieve import build_index, search


def recall_at_k(hits, relevant, k=3) -> float:
    top = {h.id for h in hits[:k]}
    if not relevant:
        return 0.0
    return len(top & set(relevant)) / len(set(relevant))


def main() -> None:
    qpath = ROOT / "eval" / "queries.json"
    data = json.loads(qpath.read_text(encoding="utf-8"))
    queries = data["queries"]
    chunks = build_corpus(profile=None, is_dev_profile=True)
    index = build_index(chunks)

    modes = [
        ("bm25", "bm25", False),
        ("dense", "dense", False),
        ("hybrid", "hybrid", False),
        ("hybrid+rerank", "hybrid", True),
    ]
    lines = [
        "# Retrieval Eval (Recall@3)",
        "",
        f"_note: {data.get('_note', '')}",
        f"dense_ok={index.dense_ok}, embed_load_seconds={index.embed_load_seconds}",
        "",
        "| mode | Recall@3 |",
        "|---|---|",
    ]
    print(f"dense_ok={index.dense_ok}, load={index.embed_load_seconds}")
    for label, mode, rerank in modes:
        scores = []
        for q in queries:
            hits, _ = search(
                index, q["query"], mode=mode, top_k=3, rerank=rerank
            )
            scores.append(recall_at_k(hits, q["relevant"], 3))
        avg = sum(scores) / len(scores) if scores else 0.0
        lines.append(f"| {label} | {avg:.3f} |")
        print(f"{label}: Recall@3={avg:.3f}")

    out = ROOT / "eval" / "results.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
