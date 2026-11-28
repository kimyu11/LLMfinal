"""tools/profile_from_text.py 모킹 테스트."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Type

from pydantic import BaseModel

from tools.profile_checklist import load_checklist, update_from_draft
from tools.profile_from_text import (
    DraftEffect,
    DraftModule,
    DraftParam,
    NotesExtraction,
    convert_notes_file,
    extraction_to_draft,
)


def test_extraction_to_draft_no_guess():
    ext = NotesExtraction(
        modules=[
            DraftModule(
                module="Overdrive",
                effects=[
                    DraftEffect(
                        name="Tube Drive",
                        params=[
                            DraftParam(name="gain", min=0, max=100, unit="%"),
                            DraftParam(name="tone"),  # min/max 없음 → null
                        ],
                    )
                ],
            )
        ],
        notes="partial",
    )
    draft = extraction_to_draft(ext)
    assert draft["_status"] == "unverified"
    od = draft["Overdrive"]["effects"]["Tube Drive"]
    assert od["gain"] == {"min": 0, "max": 100, "unit": "%"}
    assert od["tone"]["min"] is None and od["tone"]["max"] is None
    assert draft["Delay"]["effects"] == {}  # 메모에 없으면 비움


def test_convert_notes_with_mock_caller(tmp_path: Path):
    notes = tmp_path / "notes.md"
    notes.write_text("## Overdrive\nFake Drive gain 0-10\n", encoding="utf-8")
    out = tmp_path / "fx150.draft.json"
    checklist = tmp_path / "checklist.json"

    def caller(prompt: str, schema_model: Type[BaseModel]) -> Any:
        assert schema_model is NotesExtraction
        assert "Fake Drive" in prompt or "Overdrive" in prompt
        return NotesExtraction(
            modules=[
                DraftModule(
                    module="Overdrive",
                    effects=[
                        DraftEffect(
                            name="Fake Drive",
                            params=[DraftParam(name="gain", min=0, max=10, unit=None)],
                        )
                    ],
                )
            ]
        )

    # checklist 경로를 임시로 쓰도록 update_from_draft를 직접 호출하도록 convert 후 연결
    draft = convert_notes_file(notes, out, caller=caller)
    assert out.is_file()
    assert draft["Overdrive"]["effects"]["Fake Drive"]["gain"]["min"] == 0
    # checklist 연결
    cl = update_from_draft(draft, checklist_path=checklist, draft_label=out.name)
    assert cl["modules"]["Overdrive"]["status"] == "drafted"
    assert cl["modules"]["Overdrive"]["effect_count"] == 1
    assert cl["modules"]["Delay"]["status"] == "empty"
