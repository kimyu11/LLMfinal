"""지식 코퍼스 빌드: md 청크 + songs + (실데이터) fx150 프로파일."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.fx150 import MODULE_KEYS, profile_has_effects
from core.songs import load_songs

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_DIR = ROOT / "data" / "knowledge"

_CHUNK_HEADER = re.compile(r"^##\s*\[([^\]]+)\]\s*(.+?)\s*$", re.MULTILINE)


@dataclass
class Chunk:
    id: str
    text: str
    source: str


def parse_md_chunks(path: Path, source: Optional[str] = None) -> List[Chunk]:
    """`## [K번호] 제목` 형식의 마크다운을 청크로 파싱한다."""
    raw = path.read_text(encoding="utf-8")
    source = source or path.name
    matches = list(_CHUNK_HEADER.finditer(raw))
    chunks: List[Chunk] = []
    for i, m in enumerate(matches):
        cid = m.group(1).strip()
        title = m.group(2).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
        body = raw[start:end].strip()
        text = f"{title}\n{body}".strip() if body else title
        chunks.append(Chunk(id=cid, text=text, source=source))
    return chunks


def songs_to_chunks(songs_path: Optional[Path] = None) -> List[Chunk]:
    """곡 레시피를 구간 단위 청크로 변환."""
    _, songs = load_songs(songs_path)
    chunks: List[Chunk] = []
    for i, song in enumerate(songs, start=1):
        for sec_name, sec in song.sections.items():
            cid = f"S{i}_{sec_name}"
            intent = sec.tone_intent
            chain = ", ".join(
                f"{step.type}({step.params})" for step in sec.ideal_chain
            )
            text = (
                f"{song.song} / {song.artist} / {sec_name}\n"
                f"genre={intent.genre}, gain={intent.gain_level.value}, "
                f"ambience={intent.ambience.value}, "
                f"modulation={intent.modulation.value}, "
                f"dynamics={intent.dynamics.value}\n"
                f"reasoning: {intent.reasoning}\n"
                f"ideal_chain: {chain}\n"
                f"verified={song.verified}"
            )
            chunks.append(Chunk(id=cid, text=text, source="songs.json"))
    return chunks


def fx150_to_chunks(
    profile: Dict[str, Any],
    *,
    is_dev: bool,
    path: Optional[Path] = None,
) -> List[Chunk]:
    """실데이터 프로파일만 청크화. dev·category_only는 제외."""
    if is_dev or not profile_has_effects(profile):
        return []
    status = str(profile.get("_status", "")).upper()
    if "CATEGORY" in status:
        return []
    if "DEV" in status or "TODO" in status:
        # TODO 빈 템플릿·DEV는 색인하지 않음
        if not profile_has_effects(profile):
            return []
        if "DEV" in status:
            return []

    chunks: List[Chunk] = []
    src = path.name if path else "fx150.json"
    for mod in MODULE_KEYS:
        data = profile.get(mod)
        if not isinstance(data, dict):
            continue
        effects = data.get("effects") or {}
        if not effects:
            continue
        lines = [f"FX150 모듈 {mod}"]
        for ename, params in effects.items():
            if isinstance(params, dict):
                plist = ", ".join(
                    f"{p}[{meta.get('min')}-{meta.get('max')}]"
                    if isinstance(meta, dict)
                    else str(p)
                    for p, meta in params.items()
                )
                lines.append(f"- {ename}: {plist}")
            else:
                lines.append(f"- {ename}")
        chunks.append(Chunk(id=f"FX_{mod}", text="\n".join(lines), source=src))
    return chunks


def build_corpus(
    *,
    knowledge_dir: Path = KNOWLEDGE_DIR,
    profile: Optional[Dict[str, Any]] = None,
    is_dev_profile: bool = True,
    profile_path: Optional[Path] = None,
) -> List[Chunk]:
    """전체 코퍼스 빌드."""
    chunks: List[Chunk] = []
    for name in ("effects_ko.md", "usage_ko.md"):
        path = knowledge_dir / name
        if path.exists():
            chunks.extend(parse_md_chunks(path, source=name))
    chunks.extend(songs_to_chunks())
    if profile is not None:
        chunks.extend(
            fx150_to_chunks(profile, is_dev=is_dev_profile, path=profile_path)
        )
    return chunks


def corpus_to_dicts(chunks: List[Chunk]) -> List[Dict[str, str]]:
    return [{"id": c.id, "text": c.text, "source": c.source} for c in chunks]
