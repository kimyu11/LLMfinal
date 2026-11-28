"""프로파일 검증 체크리스트 (data/profile_checklist.json).

draft(unverified) → 수동 확인 → verified 진행 상태를 모듈별로 추적한다.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
CHECKLIST_PATH = ROOT / "data" / "profile_checklist.json"
MODULE_KEYS = [
    "FX",
    "Overdrive",
    "Amp",
    "Cab",
    "FX_Loop",
    "NR",
    "EQ",
    "Mod",
    "Delay",
    "Reverb",
]


def _empty() -> Dict[str, Any]:
    return {
        "_note": "모듈별 프로파일 수집·검증 상태. draft는 fx150.draft.json과 연결된다.",
        "updated_at": None,
        "modules": {
            m: {"status": "empty", "effect_count": 0, "source": None}
            for m in MODULE_KEYS
        },
    }


def load_checklist(path: Optional[Path] = None) -> Dict[str, Any]:
    path = path or CHECKLIST_PATH
    if not path.is_file():
        return _empty()
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if "modules" not in data:
        data = _empty()
    return data


def save_checklist(data: Dict[str, Any], path: Optional[Path] = None) -> Path:
    path = path or CHECKLIST_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dict(data)
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


def update_from_draft(
    draft: Dict[str, Any],
    *,
    checklist_path: Optional[Path] = None,
    draft_label: str = "fx150.draft.json",
) -> Dict[str, Any]:
    """draft 프로파일에 채워진 모듈을 checklist에 drafted로 반영. 추측하지 않음."""
    cl = load_checklist(checklist_path)
    modules = cl.setdefault("modules", {})
    for key in MODULE_KEYS:
        mod = draft.get(key)
        if not isinstance(mod, dict):
            continue
        effects = mod.get("effects") or {}
        if not isinstance(effects, dict):
            continue
        n = len(effects)
        entry = modules.setdefault(key, {})
        if n > 0:
            entry["status"] = "drafted"
            entry["effect_count"] = n
            entry["source"] = draft_label
        elif entry.get("status") in (None, "empty"):
            entry["status"] = "empty"
            entry["effect_count"] = 0
            entry["source"] = None
    cl["_status"] = draft.get("_status", "unverified")
    save_checklist(cl, checklist_path)
    return cl


def summary_lines(data: Optional[Dict[str, Any]] = None) -> List[str]:
    data = data or load_checklist()
    lines = []
    for key in MODULE_KEYS:
        m = (data.get("modules") or {}).get(key) or {}
        lines.append(f"{key}: {m.get('status', 'empty')} (effects={m.get('effect_count', 0)})")
    return lines
