"""로컬 단일 사용자 톤 가이드 저장소 (data/my_tones/)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from schemas import (
    Connection,
    GfxClassification,
    Pickup,
    ReferenceMetrics,
    SavedTone,
    Section,
    ToneResult,
    migrate_legacy_relative_params,
)

ROOT = Path(__file__).resolve().parents[1]
MY_TONES_DIR = ROOT / "data" / "my_tones"
INDEX_PATH = MY_TONES_DIR / "index.json"


def _ensure_dir() -> None:
    MY_TONES_DIR.mkdir(parents=True, exist_ok=True)
    if not INDEX_PATH.exists():
        INDEX_PATH.write_text("[]", encoding="utf-8")


def _read_index() -> List[dict]:
    _ensure_dir()
    try:
        data = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return data if isinstance(data, list) else []


def _write_index(rows: List[dict]) -> None:
    _ensure_dir()
    INDEX_PATH.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _detail_path(tone_id: str) -> Path:
    return MY_TONES_DIR / f"{tone_id}.json"


def list_tones() -> List[SavedTone]:
    """최신순 목록. 상세가 없는 인덱스 항목은 건너뛴다."""
    out: List[SavedTone] = []
    for row in _read_index():
        tid = str(row.get("id") or "")
        if not tid:
            continue
        tone = get_tone(tid)
        if tone is not None:
            out.append(tone)
    out.sort(key=lambda t: t.created_at, reverse=True)
    return out


def get_tone(tone_id: str) -> Optional[SavedTone]:
    path = _detail_path(tone_id)
    if not path.exists():
        return None
    try:
        tone = SavedTone.model_validate_json(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    for mod in tone.result.modules:
        mod.params = migrate_legacy_relative_params(mod.params)
    return tone


def find_same_slot(
    *,
    song: str,
    artist: str,
    section: Section | str,
) -> Optional[SavedTone]:
    """같은 곡·가수·구간이 있으면 가장 최근 저장본."""
    sec = section if isinstance(section, Section) else Section(section)
    song_n = song.strip().lower()
    artist_n = artist.strip().lower()
    for t in list_tones():
        if (
            t.song.strip().lower() == song_n
            and t.artist.strip().lower() == artist_n
            and t.section == sec
        ):
            return t
    return None


def save_tone(
    *,
    song: str,
    artist: str,
    section: Section | str,
    pickup: Pickup | str,
    connection: Connection | str,
    result: ToneResult,
    audio_summary: str = "",
    reference_metrics: Optional[ReferenceMetrics] = None,
    gfx_classification: Optional[GfxClassification] = None,
    local_warnings: Optional[List[str]] = None,
    source: str = "audio",
    tone_id: Optional[str] = None,
    overwrite_same_slot: bool = True,
) -> SavedTone:
    """톤 가이드를 저장하고 SavedTone을 반환한다.

    overwrite_same_slot=True이면 같은 곡·가수·구간은 덮어쓴다.
    """
    _ensure_dir()
    sec = section if isinstance(section, Section) else Section(section)
    pu = pickup if isinstance(pickup, Pickup) else Pickup(pickup)
    conn = connection if isinstance(connection, Connection) else Connection(connection)

    existing = None
    if tone_id:
        existing = get_tone(tone_id)
    elif overwrite_same_slot:
        existing = find_same_slot(song=song, artist=artist, section=sec)

    tid = (existing.id if existing else None) or tone_id or uuid.uuid4().hex[:12]
    created = (
        existing.created_at
        if existing
        else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    # 덮어쓰기여도 목록 상단으로
    touched = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    record = SavedTone(
        id=tid,
        created_at=touched if existing else created,
        song=song.strip(),
        artist=artist.strip(),
        section=sec,
        pickup=pu,
        connection=conn,
        audio_summary=audio_summary or "",
        reference_metrics=reference_metrics,
        gfx_classification=gfx_classification,
        local_warnings=list(local_warnings or []),
        result=result,
        source=source,
    )
    _detail_path(tid).write_text(
        record.model_dump_json(indent=2),
        encoding="utf-8",
    )
    index = [r for r in _read_index() if str(r.get("id")) != tid]
    index.insert(
        0,
        {
            "id": tid,
            "created_at": record.created_at,
            "song": record.song,
            "artist": record.artist,
            "section": record.section.value,
            "source": source,
        },
    )
    _write_index(index)
    return record


def delete_tone(tone_id: str) -> bool:
    """삭제 성공 시 True."""
    path = _detail_path(tone_id)
    existed = path.exists()
    if existed:
        path.unlink()
    index = [r for r in _read_index() if str(r.get("id")) != tone_id]
    _write_index(index)
    return existed
