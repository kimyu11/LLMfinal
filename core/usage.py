"""LLM 호출 일별 집계 (data/usage.json). 시도·성공·실패(429) 분리. 커밋 제외."""

from __future__ import annotations

import json
import threading
from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
USAGE_PATH = ROOT / "data" / "usage.json"

_lock = threading.Lock()

_EMPTY_DAY = {"attempts": 0, "success": 0, "fail": 0, "fail_429": 0}


def _read() -> Dict[str, Any]:
    if not USAGE_PATH.is_file():
        return {}
    try:
        raw = json.loads(USAGE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _write(data: Dict[str, Any]) -> None:
    USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    USAGE_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _day_bucket(data: Dict[str, Any], day: str) -> Dict[str, int]:
    raw = data.get(day)
    # 구버전: {"2026-01-01": 3} → attempts/success 로 승격
    if isinstance(raw, int):
        bucket = {
            "attempts": int(raw),
            "success": int(raw),
            "fail": 0,
            "fail_429": 0,
        }
        data[day] = bucket
        return bucket
    if not isinstance(raw, dict):
        bucket = dict(_EMPTY_DAY)
        data[day] = bucket
        return bucket
    for k, v in _EMPTY_DAY.items():
        raw.setdefault(k, v)
        try:
            raw[k] = int(raw[k])
        except (TypeError, ValueError):
            raw[k] = v
    return raw  # type: ignore[return-value]


def record_attempt(*, on: date | None = None) -> Dict[str, int]:
    day = (on or date.today()).isoformat()
    with _lock:
        data = _read()
        b = _day_bucket(data, day)
        b["attempts"] = int(b["attempts"]) + 1
        _write(data)
        return dict(b)


def record_success(*, on: date | None = None) -> Dict[str, int]:
    day = (on or date.today()).isoformat()
    with _lock:
        data = _read()
        b = _day_bucket(data, day)
        b["success"] = int(b["success"]) + 1
        _write(data)
        return dict(b)


def record_fail(*, is_429: bool = False, on: date | None = None) -> Dict[str, int]:
    day = (on or date.today()).isoformat()
    with _lock:
        data = _read()
        b = _day_bucket(data, day)
        b["fail"] = int(b["fail"]) + 1
        if is_429:
            b["fail_429"] = int(b["fail_429"]) + 1
        _write(data)
        return dict(b)


def today_stats(*, on: date | None = None) -> Dict[str, int]:
    day = (on or date.today()).isoformat()
    with _lock:
        data = _read()
        return dict(_day_bucket(data, day))


def today_call_count(*, on: date | None = None) -> int:
    """하위 호환: 성공 호출 수."""
    return int(today_stats(on=on).get("success", 0))


# 하위 호환 별칭
def record_llm_call(*, on: date | None = None) -> int:
    """성공 1회 기록 (구 API). attempts는 호출부에서 따로 올린다."""
    return int(record_success(on=on).get("success", 0))
