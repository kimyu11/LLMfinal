"""data/fx150_notes.md 메모 → data/fx150.draft.json 변환.

메모에 없는 값은 null로 두고 절대 추측하지 않는다.
텍스트 구조화는 주입 가능한 LLM 호출(caller)로 수행한다.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Type

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.fx150 import MODULE_KEYS  # noqa: E402
from core.llm import GenerateFn, generate_structured  # noqa: E402
from tools.profile_checklist import update_from_draft  # noqa: E402

NOTES_PATH = ROOT / "data" / "fx150_notes.md"
DRAFT_PATH = ROOT / "data" / "fx150.draft.json"


class DraftParam(BaseModel):
    name: str
    min: Optional[float] = None
    max: Optional[float] = None
    unit: Optional[str] = None


class DraftEffect(BaseModel):
    name: str
    params: List[DraftParam] = Field(default_factory=list)


class DraftModule(BaseModel):
    module: str
    effects: List[DraftEffect] = Field(default_factory=list)


class NotesExtraction(BaseModel):
    """메모에서 명시된 내용만. 없으면 빈 리스트."""

    modules: List[DraftModule] = Field(default_factory=list)
    notes: str = ""


def _empty_draft() -> Dict[str, Any]:
    return {
        "_status": "unverified",
        "_note": "notes.md에서 추출. 메모에 없는 값은 null. 추측 금지.",
        **{k: {"effects": {}} for k in MODULE_KEYS},
    }


def extraction_to_draft(ext: NotesExtraction) -> Dict[str, Any]:
    """추출 결과를 fx150.draft.json 형태로 변환. 명시되지 않은 모듈/값은 비움/null."""
    draft = _empty_draft()
    if ext.notes:
        draft["_note"] = (
            "notes.md에서 추출. 메모에 없는 값은 null. 추측 금지. "
            f"extractor_notes={ext.notes}"
        )
    allowed = set(MODULE_KEYS)
    for mod in ext.modules:
        if mod.module not in allowed:
            continue
        effects: Dict[str, Any] = {}
        for eff in mod.effects:
            if not eff.name:
                continue
            params: Dict[str, Any] = {}
            for p in eff.params:
                if not p.name:
                    continue
                params[p.name] = {
                    "min": p.min,  # 메모에 없으면 None — 추측 금지
                    "max": p.max,
                    "unit": p.unit,
                }
            effects[eff.name] = params
        draft[mod.module] = {"effects": effects}
    return draft


def build_notes_prompt(notes_text: str) -> str:
    return (
        "다음 메모에서 FX150 모듈별 이펙트명·파라미터명·범위를 추출하세요.\n"
        "규칙:\n"
        "1. 메모에 명시된 내용만 포함. 없으면 해당 모듈/파라미터를 비우거나 null.\n"
        "2. 절대 추측·보완하지 마세요.\n"
        "3. module은 다음만 사용: "
        + ", ".join(MODULE_KEYS)
        + "\n\n--- 메모 ---\n"
        + notes_text
    )


def extract_from_notes(
    notes_text: str,
    *,
    caller: Optional[GenerateFn] = None,
) -> NotesExtraction:
    """주입 가능한 LLM 구조화 추출."""
    prompt = build_notes_prompt(notes_text)
    return generate_structured(prompt, NotesExtraction, caller=caller)


def convert_notes_file(
    notes_path: Path = NOTES_PATH,
    draft_path: Path = DRAFT_PATH,
    *,
    caller: Optional[GenerateFn] = None,
) -> Dict[str, Any]:
    text = notes_path.read_text(encoding="utf-8")
    ext = extract_from_notes(text, caller=caller)
    draft = extraction_to_draft(ext)
    draft_path.parent.mkdir(parents=True, exist_ok=True)
    with open(draft_path, "w", encoding="utf-8") as f:
        json.dump(draft, f, ensure_ascii=False, indent=2)
        f.write("\n")
    update_from_draft(draft, draft_label=draft_path.name)
    return draft


def main() -> int:
    parser = argparse.ArgumentParser(description="fx150_notes.md → fx150.draft.json")
    parser.add_argument("--notes", type=Path, default=NOTES_PATH)
    parser.add_argument("--out", type=Path, default=DRAFT_PATH)
    args = parser.parse_args()
    if not args.notes.is_file():
        print(f"ERROR: notes 파일 없음: {args.notes}", file=sys.stderr)
        return 2
    draft = convert_notes_file(args.notes, args.out)
    n_effects = sum(
        len((draft.get(m) or {}).get("effects") or {}) for m in MODULE_KEYS
    )
    print(f"wrote {args.out} effects={n_effects} status={draft.get('_status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
