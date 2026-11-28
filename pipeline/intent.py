"""Tone Intent 추론."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from core.llm import GenerateFn, generate_structured, get_llm_backend
from core.songs import section_recipe_text
from schemas import (
    Connection,
    Pickup,
    Section,
    SongRecipe,
    ToneIntent,
)

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def _load_prompt() -> str:
    return (PROMPTS_DIR / "intent.md").read_text(encoding="utf-8")


def build_intent_prompt(
    *,
    song: str,
    artist: str,
    section: Section,
    pickup: Pickup,
    connection: Connection,
    recipe: Optional[SongRecipe] = None,
) -> str:
    template = _load_prompt()
    if recipe is not None:
        ctx = (
            f"곡 DB 적중: {recipe.song} / {recipe.artist} (verified={recipe.verified})\n"
            f"해당 구간 레시피 JSON:\n{section_recipe_text(recipe, section)}"
        )
    else:
        ctx = "(곡 DB 미적중 — 일반 지식으로 추론)"

    return (
        template.replace("{{song}}", song)
        .replace("{{artist}}", artist)
        .replace("{{section}}", section.value)
        .replace("{{pickup}}", pickup.value)
        .replace("{{connection}}", connection.value)
        .replace("{{song_recipe_context}}", ctx)
    )


def intent_from_recipe(
    recipe: SongRecipe,
    section: Section,
) -> Optional[ToneIntent]:
    """섹션 레시피가 있으면 ToneIntent를 LLM 없이 반환."""
    sec = recipe.sections.get(section.value)
    if sec is None:
        return None
    return sec.tone_intent


def infer_intent(
    *,
    song: str,
    artist: str,
    section: Section,
    pickup: Pickup,
    connection: Connection,
    recipe: Optional[SongRecipe] = None,
    caller: Optional[GenerateFn] = None,
) -> ToneIntent:
    # 3-a: DB 경로 — LLM 0회
    if recipe is not None:
        from_db = intent_from_recipe(recipe, section)
        if from_db is not None:
            return from_db

    # 3-d: none 백엔드 + 주입 caller 없음 → 키워드 규칙
    if caller is None and get_llm_backend() in ("", "none"):
        from pipeline.none_rules import intent_from_keywords

        return intent_from_keywords(
            song=song,
            artist=artist,
            section=section,
            pickup=pickup,
            connection=connection,
        )

    prompt = build_intent_prompt(
        song=song,
        artist=artist,
        section=section,
        pickup=pickup,
        connection=connection,
        recipe=recipe,
    )
    return generate_structured(prompt, ToneIntent, caller=caller)
