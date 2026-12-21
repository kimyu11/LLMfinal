"""로컬 마이페이지 저장소 CRUD."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import my_tones
from schemas import (
    Connection,
    ModuleConfig,
    ModuleName,
    Pickup,
    Section,
    Source,
    Substitution,
    ToneResult,
)


@pytest.fixture()
def tone_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(my_tones, "MY_TONES_DIR", tmp_path)
    monkeypatch.setattr(my_tones, "INDEX_PATH", tmp_path / "index.json")
    return tmp_path


def _sample_result() -> ToneResult:
    return ToneResult(
        song="Test Song",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.amp_input,
        tone_summary="테스트 요약",
        source=Source.audio,
        confidence=0.7,
        modules=[
            ModuleConfig(
                module=ModuleName.Overdrive,
                enabled=True,
                effect_name="SCREAMER 808",
                params={"gain": 5.0},
                substitution=Substitution.exact,
                reason="test",
            )
        ],
    )


def test_save_list_get_delete(tone_dir: Path):
    saved = my_tones.save_tone(
        song="Test Song",
        artist="Tester",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.amp_input,
        result=_sample_result(),
        audio_summary="밝은 크런치",
        source="audio",
    )
    assert saved.id
    assert (tone_dir / f"{saved.id}.json").exists()
    index = json.loads((tone_dir / "index.json").read_text(encoding="utf-8"))
    assert any(r["id"] == saved.id for r in index)

    listed = my_tones.list_tones()
    assert len(listed) == 1
    assert listed[0].song == "Test Song"
    assert listed[0].audio_summary == "밝은 크런치"

    got = my_tones.get_tone(saved.id)
    assert got is not None
    assert got.result.modules[0].effect_name == "SCREAMER 808"

    assert my_tones.delete_tone(saved.id) is True
    assert my_tones.get_tone(saved.id) is None
    assert my_tones.list_tones() == []


def test_overwrite_same_slot(tone_dir: Path):
    r1 = _sample_result()
    a = my_tones.save_tone(
        song="Same",
        artist="Band",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.amp_input,
        result=r1,
        source="demo",
    )
    r2 = _sample_result()
    r2.tone_summary = "두 번째"
    b = my_tones.save_tone(
        song="Same",
        artist="Band",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.amp_input,
        result=r2,
        source="title",
        overwrite_same_slot=True,
    )
    assert a.id == b.id
    assert len(my_tones.list_tones()) == 1
    assert my_tones.get_tone(a.id).result.tone_summary == "두 번째"
    assert my_tones.get_tone(a.id).source == "title"


def test_format_pedal_sheet():
    from ui.pedal import format_pedal_sheet

    sheet = format_pedal_sheet(
        _sample_result(), song="Test Song", artist="Tester", section="verse"
    )
    assert "SCREAMER 808" in sheet
    assert "오버드라이브" in sheet
    assert "gain 5" in sheet
