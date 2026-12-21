"""파이프라인 테스트 — LLM 모킹, 네트워크 금지."""

from __future__ import annotations

from typing import Any, List, Type

import pytest
from pydantic import BaseModel

from core import fx150
from core.fx150 import load_profile
from core.rules import AMP_INPUT_WARNING
from core.songs import (
    ARTIST_MISMATCH_WARNING_PREFIX,
    find_recipe,
    find_recipe_match,
    load_songs,
)
import numpy as np

from pipeline.corpus import build_corpus
from pipeline.map_fx150 import (
    CONFIDENCE_DB,
    CONFIDENCE_LLM,
    MAX_RETRIES,
    run_pipeline,
)
from pipeline.retrieve import build_index, tokenize
from schemas import (
    Ambience,
    Connection,
    Dynamics,
    GainLevel,
    LLMToneResult,
    Modulation,
    ModuleConfig,
    ModuleName,
    Pickup,
    Section,
    Source,
    Substitution,
    ToneIntent,
    ToneResult,
    tone_result_to_llm_tone_result,
)

ROOT = fx150.ROOT


class _FakeEmbedder:
    def encode(self, texts, *, normalize_embeddings: bool = True):
        rows = []
        for t in texts:
            v = np.zeros(32, dtype=np.float32)
            for tok in tokenize(t):
                v[hash(tok) % 32] += 1.0
            if normalize_embeddings:
                n = float(np.linalg.norm(v))
                if n > 0:
                    v /= n
            rows.append(v)
        return np.stack(rows, axis=0)


@pytest.fixture
def dev_profile():
    load_profile(ROOT / "data" / "fx150.dev.json")
    yield
    fx150.clear_profile()


def _intent() -> ToneIntent:
    return ToneIntent(
        genre="grunge",
        gain_level=GainLevel.crunch,
        ambience=Ambience.room,
        modulation=Modulation.none,
        dynamics=Dynamics.loose,
        reasoning="테스트용 추론",
    )


def _mod(
    name: ModuleName,
    *,
    enabled: bool = True,
    effect_name: str | None = None,
    params: dict | None = None,
    substitution: Substitution = Substitution.exact,
) -> ModuleConfig:
    return ModuleConfig(
        module=name,
        enabled=enabled,
        effect_name=effect_name,
        params=params or {},
        params_real=None,
        substitution=substitution,
        reason="테스트",
    )


def _result(
    *,
    song: str = "Smells Like Teen Spirit",
    connection: Connection = Connection.direct,
    modules: List[ModuleConfig] | None = None,
) -> ToneResult:
    if modules is None:
        modules = [
            _mod(ModuleName.NR, effect_name="DEV_NR_1", params={"threshold": 4, "decay": 5}),
            _mod(
                ModuleName.Overdrive,
                effect_name="DEV_OD_1",
                params={"gain": 5, "tone": 5, "level": 6},
            ),
            _mod(
                ModuleName.Amp,
                effect_name="DEV_AMP_1",
                params={
                    "gain": 6,
                    "bass": 5,
                    "mid": 6,
                    "treble": 5,
                    "presence": 5,
                    "master": 5,
                },
            ),
            _mod(ModuleName.Cab, effect_name="DEV_CAB_1", params={"level": 7}),
            _mod(
                ModuleName.Delay,
                effect_name="DEV_DELAY_1",
                params={"time": 4, "feedback": 3, "mix": 3},
            ),
            _mod(
                ModuleName.Reverb,
                effect_name="DEV_REVERB_1",
                params={"decay": 3, "mix": 2, "predelay": 2},
            ),
            _mod(ModuleName.FX_Loop, enabled=False, substitution=Substitution.none),
        ]
    return ToneResult(
        song=song,
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=connection,
        tone_summary="테스트 톤",
        source=Source.llm,
        confidence=0.5,
        modules=modules,
        warnings=[],
        overall_tip="테스트 팁",
    )


class ScriptedCaller:
    """스키마별로 큐에서 응답을 꺼내는 모킹 호출기."""

    def __init__(self, intent: ToneIntent, maps: List[ToneResult]):
        self._intent = intent
        self._maps = list(maps)
        self.calls: List[Type[BaseModel]] = []

    def __call__(self, prompt: str, schema_model: Type[BaseModel]) -> Any:
        self.calls.append(schema_model)
        if schema_model is ToneIntent:
            return self._intent
        if schema_model is LLMToneResult:
            if not self._maps:
                raise AssertionError("ToneResult 모킹 응답이 부족합니다")
            return tone_result_to_llm_tone_result(self._maps.pop(0))
        raise AssertionError(f"예상치 못한 스키마: {schema_model}")


def test_pipeline_happy_path(dev_profile):
    """3-a: 곡 DB 적중 시 LLM 0회."""
    caller = ScriptedCaller(_intent(), [_result()])
    out = run_pipeline(
        song="Smells Like Teen Spirit",
        artist="Nirvana",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        songs=load_songs()[1],
        caller=caller,
    )
    result: ToneResult = out["result"]
    assert result.source == Source.db
    assert result.confidence == CONFIDENCE_DB
    assert ModuleName.FX_Loop in [m.module for m in result.modules]
    assert result.modules[-1].module == ModuleName.FX_Loop
    od = next(m for m in result.modules if m.module == ModuleName.Overdrive)
    assert od.effect_name == "DEV_OD_1"
    assert od.params_real is not None
    gain = float(od.params.get("gain") or od.params.get("Gain"))
    assert 1.0 <= gain <= 100.0
    assert od.params_real["gain"] == pytest.approx((gain - 1.0) / 99.0 * 100.0)
    assert caller.calls == []  # DB 경로: intent·map 모두 LLM 0회
    assert out["trace"].llm_calls == 0
    assert out["trace"].timings is not None
    assert out["trace"].timings.intent_seconds is not None
    assert out["trace"].timings.map_seconds is not None
    assert out["trace"].timings.total_seconds is not None


def test_pipeline_unknown_effect_retry_then_success(dev_profile):
    bad = _result(
        modules=[
            _mod(
                ModuleName.Overdrive,
                effect_name="NOT_IN_PROFILE",
                params={"gain": 5},
            ),
            _mod(ModuleName.FX_Loop, enabled=False, substitution=Substitution.none),
        ]
    )
    good = _result(
        modules=[
            _mod(
                ModuleName.Overdrive,
                effect_name="DEV_OD_1",
                params={"gain": 5, "tone": 5, "level": 6},
            ),
            _mod(ModuleName.FX_Loop, enabled=False, substitution=Substitution.none),
        ]
    )
    caller = ScriptedCaller(_intent(), [bad, good])
    out = run_pipeline(
        song="Unknown Song",
        artist="Nobody",
        section=Section.verse,
        pickup=Pickup.single_coil,
        connection=Connection.direct,
        recipe=None,
        caller=caller,
    )
    result: ToneResult = out["result"]
    assert result.source == Source.llm
    assert result.confidence == CONFIDENCE_LLM
    od = next(m for m in result.modules if m.module == ModuleName.Overdrive)
    assert od.effect_name == "DEV_OD_1"
    assert caller.calls.count(LLMToneResult) == 2


def test_pipeline_unknown_parameter_retry_then_success(dev_profile):
    bad = _result(
        modules=[
            _mod(
                ModuleName.Overdrive,
                effect_name="DEV_OD_1",
                params={"invented": 5},
            ),
        ]
    )
    good = _result(
        modules=[
            _mod(
                ModuleName.Overdrive,
                effect_name="DEV_OD_1",
                params={"gain": 5, "tone": 5, "level": 6},
            ),
        ]
    )
    caller = ScriptedCaller(_intent(), [bad, good])
    out = run_pipeline(
        song="Unknown Song",
        artist="Nobody",
        section=Section.verse,
        pickup=Pickup.single_coil,
        connection=Connection.direct,
        recipe=None,
        caller=caller,
    )
    od = next(
        m for m in out["result"].modules if m.module == ModuleName.Overdrive
    )
    assert od.params == {"gain": 5.0, "tone": 5.0, "level": 6.0}
    assert caller.calls.count(LLMToneResult) == 2
    assert any("invented" in e for e in out["trace"].validation_errors)


def test_pipeline_retry_exhausted_fallback(dev_profile):
    bad_maps = [
        _result(
            modules=[
                _mod(
                    ModuleName.Overdrive,
                    effect_name="GHOST_PEDAL",
                    params={"gain": 5},
                ),
                _mod(ModuleName.NR, effect_name="DEV_NR_1", params={"threshold": 3, "decay": 3}),
                _mod(ModuleName.FX_Loop, enabled=False, substitution=Substitution.none),
            ]
        )
        for _ in range(MAX_RETRIES + 1)
    ]
    caller = ScriptedCaller(_intent(), bad_maps)
    out = run_pipeline(
        song="X",
        artist="Y",
        section=Section.chorus,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        recipe=None,
        caller=caller,
    )
    result: ToneResult = out["result"]
    od = next(m for m in result.modules if m.module == ModuleName.Overdrive)
    assert od.effect_name is None
    assert od.substitution == Substitution.none
    assert od.enabled is False
    assert any("폴백" in w or "검증 실패" in w for w in result.warnings)
    nr = next(m for m in result.modules if m.module == ModuleName.NR)
    assert nr.effect_name == "DEV_NR_1"
    assert caller.calls.count(LLMToneResult) == MAX_RETRIES + 1


def test_pipeline_amp_input_forces_amp_cab_off(dev_profile):
    out = run_pipeline(
        song="Smells Like Teen Spirit",
        artist="Nirvana",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.amp_input,
        songs=load_songs()[1],
        caller=ScriptedCaller(_intent(), []),
    )
    result: ToneResult = out["result"]
    by_name = {m.module: m for m in result.modules}
    assert by_name[ModuleName.Amp].enabled is False
    assert by_name[ModuleName.Cab].enabled is False
    assert AMP_INPUT_WARNING in result.warnings
    assert result.modules[-1].module == ModuleName.FX_Loop
    assert out["trace"].llm_calls == 0


def test_songs_db_loads_sixty_verified():
    note, songs = load_songs()
    assert "60곡" in note
    assert "verified=true" in note
    assert len(songs) == 60
    assert all(s.verified is True for s in songs)
    assert all(set(s.sections) >= {"intro", "verse", "chorus", "solo"} for s in songs)
    hit = find_recipe(songs, "Sultans of Swing", "Dire Straits")
    assert hit is not None
    assert "solo" in hit.sections
    verse = hit.sections["verse"]
    values = [v for step in verse.ideal_chain for v in step.params.values()]
    assert values
    assert all(1.0 <= float(v) <= 100.0 for v in values)


def test_artist_mismatch_adds_warning(dev_profile):
    songs = load_songs()[1]
    match = find_recipe_match(songs, "Smells Like Teen Spirit", "Wrong Artist")
    assert match.match_kind == "song_only"
    assert match.recipe is not None

    out = run_pipeline(
        song="Smells Like Teen Spirit",
        artist="Wrong Artist",
        section=Section.verse,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        match=match,
        recipe=match.recipe,
        caller=ScriptedCaller(_intent(), []),
    )
    result: ToneResult = out["result"]
    assert any(ARTIST_MISMATCH_WARNING_PREFIX in w for w in result.warnings)
    assert result.source == Source.db
    assert out["trace"].llm_calls == 0


def test_pipeline_trace_and_rag_source(dev_profile):
    chunks = build_corpus(profile=None, is_dev_profile=True)
    index = build_index(chunks, embedder=_FakeEmbedder())
    caller = ScriptedCaller(_intent(), [_result(song="Totally Unknown")])
    out = run_pipeline(
        song="Totally Unknown",
        artist="Nobody",
        section=Section.solo,
        pickup=Pickup.humbucker,
        connection=Connection.direct,
        recipe=None,
        index=index,
        retrieval_mode="hybrid",
        caller=caller,
    )
    result: ToneResult = out["result"]
    trace = out["trace"]
    assert result.source == Source.rag
    assert result.confidence > CONFIDENCE_LLM
    assert trace.query
    assert trace.retrieval_mode == "hybrid"
    assert len(trace.hits) > 0
    assert trace.attempts >= 1
    assert trace.llm_calls >= 2  # intent + map
    assert isinstance(trace.validation_errors, list)
    assert isinstance(trace.fallback_modules, list)
