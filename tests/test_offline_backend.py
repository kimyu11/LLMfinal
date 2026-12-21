"""LLM_BACKEND=none / DB 경로 / explain / followup — 실제 API 금지."""

from __future__ import annotations

from datetime import date

import pytest

from core import fx150
from core.fx150 import load_profile
from core.llm import get_llm_backend
from core.songs import load_songs
from pipeline.db_map import map_from_db_recipe
from pipeline.explain import explain_tone
from pipeline.followup import apply_followup, parse_followup
from pipeline.map_fx150 import run_pipeline
from pipeline.none_rules import intent_from_keywords, map_from_keywords
from schemas import (
    Ambience,
    Connection,
    Dynamics,
    GainLevel,
    Modulation,
    ModuleName,
    Pickup,
    Section,
    Source,
    ToneIntent,
    ToneResult,
)

ROOT = fx150.ROOT


@pytest.fixture
def dev_profile():
    load_profile(ROOT / "data" / "fx150.dev.json")
    yield
    fx150.clear_profile()


@pytest.fixture
def category_profile():
    load_profile(ROOT / "data" / "fx150.category.json")
    yield
    fx150.clear_profile()


def test_default_backend_is_none(monkeypatch):
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    assert get_llm_backend() == "none"


def test_db_path_zero_llm_calls(dev_profile):
    songs = load_songs()[1]
    recipe = next(s for s in songs if s.song == "Smells Like Teen Spirit")
    out = run_pipeline(
        song=recipe.song,
        artist=recipe.artist,
        section=Section.chorus,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        recipe=recipe,
        # caller 있어도 DB면 호출하지 않음
        caller=lambda p, s: (_ for _ in ()).throw(AssertionError("LLM 호출 금지")),
    )
    assert out["trace"].llm_calls == 0
    assert out["result"].source == Source.db
    assert any(m.module == ModuleName.Overdrive and m.enabled for m in out["result"].modules)


def test_db_map_param_remap_category(category_profile):
    songs = load_songs()[1]
    recipe = next(s for s in songs if s.song == "Smells Like Teen Spirit")
    intent, result = map_from_db_recipe(
        song=recipe.song,
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        recipe=recipe,
    )
    assert intent.genre
    od = next(m for m in result.modules if m.module == ModuleName.Overdrive)
    assert od.effect_name == "Overdrive"
    # gain → Drive
    assert "Drive" in od.params
    assert od.params_real is None  # category는 apply 전


def test_explain_fills_summary(dev_profile):
    intent = ToneIntent(
        genre="grunge",
        gain_level=GainLevel.crunch,
        ambience=Ambience.room,
        modulation=Modulation.none,
        dynamics=Dynamics.loose,
        reasoning="t",
    )
    result = ToneResult(
        song="X",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        tone_summary="",
        source=Source.db,
        confidence=0.85,
        modules=[],
        overall_tip="",
    )
    explained = explain_tone(intent, result)
    assert "그런지" in explained.tone_summary or "grunge" in explained.tone_summary
    assert explained.overall_tip
    assert "amp_input" not in explained.overall_tip
    assert "[K" not in explained.overall_tip


def test_none_keyword_pipeline(dev_profile, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "none")
    out = run_pipeline(
        song="Unknown Metal Riff",
        artist="Nobody",
        section=Section.solo,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        recipe=None,
        caller=None,
    )
    assert out["trace"].llm_calls == 0
    assert out["intent"].gain_level in (GainLevel.high_gain, GainLevel.crunch)
    assert out["result"].modules
    assert out["result"].modules[-1].module == ModuleName.FX_Loop


def test_none_intent_keywords():
    intent = intent_from_keywords(
        song="Jazz Ballad",
        artist="",
        section=Section.verse,
        pickup=Pickup.single_coil,
        connection=Connection.amp_input,
    )
    assert intent.gain_level == GainLevel.clean


def test_followup_brighter_gain(dev_profile):
    songs = load_songs()[1]
    recipe = next(s for s in songs if s.song == "Sultans of Swing")
    out = run_pipeline(
        song=recipe.song,
        artist=recipe.artist,
        section=Section.solo,
        pickup=Pickup.single_coil,
        connection=Connection.direct,
        recipe=recipe,
        caller=None,
    )
    result: ToneResult = out["result"]
    amp = next(m for m in result.modules if m.module == ModuleName.Amp)
    before = float(amp.params.get("treble") or amp.params.get("Treble") or 5)
    edited, actions = apply_followup(result, "더 밝게, 게인 올려")
    assert any(a.kind == "brighter" for a in actions)
    assert any(a.kind == "gain_up" for a in actions)
    amp2 = next(m for m in edited.modules if m.module == ModuleName.Amp)
    key = "treble" if "treble" in amp2.params else "Treble"
    assert float(amp2.params[key]) >= before


def test_parse_followup_empty():
    assert parse_followup("") == []
    assert parse_followup("아무 말") == []


def test_usage_attempt_success_fail(tmp_path, monkeypatch):
    from core import usage

    p = tmp_path / "usage.json"
    monkeypatch.setattr(usage, "USAGE_PATH", p)
    d = date(2026, 11, 29)
    assert usage.today_stats(on=d)["attempts"] == 0
    usage.record_attempt(on=d)
    usage.record_success(on=d)
    usage.record_attempt(on=d)
    usage.record_fail(on=d, is_429=True)
    stats = usage.today_stats(on=d)
    assert stats == {"attempts": 2, "success": 1, "fail": 1, "fail_429": 1}
    assert usage.today_call_count(on=d) == 1


def test_disable_dense_skips_embedder(monkeypatch):
    from pipeline.corpus import Chunk
    from pipeline.retrieve import build_index

    monkeypatch.setenv("DISABLE_DENSE", "1")

    def boom():
        raise AssertionError("임베더를 로드하면 안 됨")

    monkeypatch.setattr(
        "pipeline.retrieve._try_load_sentence_transformer",
        lambda model_name: boom(),
    )
    chunks = [
        Chunk(id="a", text="overdrive gain crunch", source="t"),
        Chunk(id="b", text="reverb hall mix", source="t"),
    ]
    idx = build_index(chunks)
    assert idx.dense_ok is False
    assert any("DISABLE_DENSE" in w for w in idx.warnings)


def test_local_backend_intent_only_map_rules(dev_profile, monkeypatch):
    """local + caller=None: Intent만 LLM, map은 규칙(LLMToneResult 호출 없음)."""
    monkeypatch.setenv("LLM_BACKEND", "local")
    intent = ToneIntent(
        genre="metal",
        gain_level=GainLevel.high_gain,
        ambience=Ambience.room,
        modulation=Modulation.none,
        dynamics=Dynamics.loose,
        reasoning="local mock",
    )
    calls: list = []

    def local_caller(prompt: str, schema_model):
        calls.append(schema_model)
        if schema_model is ToneIntent:
            return intent
        raise AssertionError("local 경로에서 map LLM 호출 금지")

    from core import llm as llm_mod
    from schemas import LLMToneResult

    monkeypatch.setattr(llm_mod, "resolve_default_caller", lambda: local_caller)
    out = run_pipeline(
        song="Totally Unknown Local",
        artist="X",
        section=Section.solo,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        recipe=None,
        caller=None,
    )
    assert out["trace"].llm_calls == 1  # intent only
    assert calls == [ToneIntent]
    assert LLMToneResult not in calls
    assert any(m.module == ModuleName.FX_Loop for m in out["result"].modules)
    assert any("local" in w.lower() or "규칙" in w for w in out["result"].warnings)


def test_local_rejects_non_intent_schema(monkeypatch):
    from core.llm import LLMError
    from core.local_llm import local_generate_structured
    from schemas import LLMToneResult

    monkeypatch.setenv("LOCAL_MODEL_PATH", "dummy.gguf")
    with pytest.raises(LLMError, match="ToneIntent만"):
        local_generate_structured("x", LLMToneResult)


def test_docs_overview_and_checklists_exist():
    root = ROOT
    for name in (
        "docs/OVERVIEW.md",
        "docs/DEMO_CHECKLIST.md",
        "docs/RECIPE_VERIFY.md",
        "docs/SECURITY.md",
    ):
        assert (root / name).is_file()


def test_attach_evidence_tags_reasons(dev_profile):
    from pipeline.evidence import attach_evidence
    from schemas import (
        Connection,
        ModuleConfig,
        Pickup,
        RetrievalHit,
        Section,
        Source,
        Substitution,
    )

    result = ToneResult(
        song="X",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        tone_summary="s",
        source=Source.db,
        confidence=0.8,
        modules=[
            ModuleConfig(
                module=ModuleName.Overdrive,
                enabled=True,
                effect_name="DEV_OD_1",
                params={"gain": 5},
                substitution=Substitution.exact,
                reason="base",
            )
        ],
        overall_tip="tip",
    )
    hits = [
        RetrievalHit(id="1", text="overdrive crunch tip", source="knowledge"),
        RetrievalHit(id="2", text="reverb mix room", source="song"),
    ]
    out = attach_evidence(result, hits)
    assert out.modules[0].reason.startswith("[K1]")
    # 사용자 tip에는 근거 덤프를 넣지 않음
    assert "근거" not in (out.overall_tip or "")
