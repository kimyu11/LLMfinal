"""검색 히트는 트레이스/자세히 패널용. 사용자 tip에는 붙이지 않는다."""

from __future__ import annotations

from typing import List

from schemas import ModuleName, RetrievalHit, ToneResult


def attach_evidence(result: ToneResult, hits: List[RetrievalHit]) -> ToneResult:
    """모듈 reason에 짧은 [K#] 태그만 남기고, overall_tip에는 근거 문구를 넣지 않는다."""
    if not hits:
        return result

    enabled = [
        m
        for m in result.modules
        if m.enabled and m.module != ModuleName.FX_Loop
    ]
    for idx, mod in enumerate(enabled):
        tag = f"[K{(idx % len(hits)) + 1}]"
        reason = (mod.reason or "").strip()
        # 사용자용 reason이 이미 깔끔하면 태그로 덮지 않음
        if reason and not reason.startswith("[K") and " · " in reason:
            continue
        if tag not in reason:
            mod.reason = f"{tag} {reason}".strip() if reason else tag

    # overall_tip에 붙은 과거 근거 덩어리 제거
    tip = result.overall_tip or ""
    if "| 근거" in tip:
        result.overall_tip = tip.split("| 근거")[0].strip(" |")
    if "[K1]" in tip and "근거" in tip:
        result.overall_tip = tip.split("근거")[0].strip(" |")

    return result
