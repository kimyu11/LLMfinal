"""곡 레시피 DB 로드·조회."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from schemas import Section, SongRecipe

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SONGS = ROOT / "data" / "songs.json"

ARTIST_MISMATCH_WARNING_PREFIX = (
    "곡명은 DB에 있으나 아티스트가 일치하지 않아 곡명만으로 매칭했습니다"
)


@dataclass
class RecipeMatch:
    recipe: Optional[SongRecipe]
    # exact: 곡+아티스트 / song_only: 곡명만 / none: 미적중
    match_kind: str

    @property
    def artist_mismatch_warning(self) -> Optional[str]:
        if self.match_kind != "song_only" or self.recipe is None:
            return None
        return (
            f"{ARTIST_MISMATCH_WARNING_PREFIX} "
            f"(DB 아티스트: {self.recipe.artist})."
        )


def load_songs(path: Optional[Path] = None) -> Tuple[str, List[SongRecipe]]:
    """(_note, recipes) 반환."""
    path = path or DEFAULT_SONGS
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    note = str(raw.get("_note", ""))
    songs = [SongRecipe.model_validate(s) for s in raw.get("songs", [])]
    return note, songs


def find_recipe_match(
    songs: List[SongRecipe],
    song: str,
    artist: str = "",
) -> RecipeMatch:
    """곡명·아티스트 매칭 결과와 종류를 반환한다."""
    s_key = song.strip().lower()
    a_key = artist.strip().lower()

    song_hits = [r for r in songs if r.song.strip().lower() == s_key]
    if not song_hits:
        return RecipeMatch(recipe=None, match_kind="none")

    if a_key:
        for r in song_hits:
            if r.artist.strip().lower() == a_key:
                return RecipeMatch(recipe=r, match_kind="exact")
        # 곡명만 일치, 아티스트 불일치
        return RecipeMatch(recipe=song_hits[0], match_kind="song_only")

    return RecipeMatch(recipe=song_hits[0], match_kind="exact")


def find_recipe(
    songs: List[SongRecipe],
    song: str,
    artist: str = "",
) -> Optional[SongRecipe]:
    """곡명(및 선택적 아티스트)으로 레시피 검색. 대소문자·공백 무시."""
    return find_recipe_match(songs, song, artist).recipe


def section_recipe_text(recipe: SongRecipe, section: Section | str) -> str:
    """few-shot 주입용 텍스트."""
    key = section.value if isinstance(section, Section) else str(section)
    sec = recipe.sections.get(key)
    if sec is None:
        return f"(곡 DB에 '{recipe.song}'의 {key} 구간 레시피 없음)"
    return sec.model_dump_json(indent=2)
