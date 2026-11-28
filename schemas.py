"""ToneLens 출력 스키마 (Pydantic v2)."""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class ModuleName(str, Enum):
    FX = "FX"
    Overdrive = "Overdrive"
    Amp = "Amp"
    Cab = "Cab"
    FX_Loop = "FX_Loop"
    NR = "NR"
    EQ = "EQ"
    Mod = "Mod"
    Delay = "Delay"
    Reverb = "Reverb"


class Section(str, Enum):
    intro = "intro"
    verse = "verse"
    chorus = "chorus"
    solo = "solo"


class Pickup(str, Enum):
    single_coil = "single_coil"
    humbucker = "humbucker"


class Connection(str, Enum):
    amp_input = "amp_input"
    direct = "direct"


class Source(str, Enum):
    db = "db"
    rag = "rag"
    llm = "llm"


class Substitution(str, Enum):
    exact = "exact"
    approximate = "approximate"
    none = "none"


class GainLevel(str, Enum):
    clean = "clean"
    crunch = "crunch"
    high_gain = "high_gain"


class Ambience(str, Enum):
    dry = "dry"
    room = "room"
    hall = "hall"


class Modulation(str, Enum):
    none = "none"
    light = "light"
    heavy = "heavy"


class Dynamics(str, Enum):
    loose = "loose"
    tight = "tight"


class ToneIntent(BaseModel):
    genre: str
    gain_level: GainLevel
    ambience: Ambience
    modulation: Modulation
    dynamics: Dynamics
    reasoning: str


class ModuleConfig(BaseModel):
    module: ModuleName
    enabled: bool
    effect_name: Optional[str] = None
    params: Dict[str, float] = Field(default_factory=dict)
    # LLM은 params(0~10)만 출력. params_real은 코드가 변환해 채운다.
    params_real: Optional[Dict[str, float]] = None
    substitution: Substitution = Substitution.none
    reason: str = ""


class ToneResult(BaseModel):
    song: str
    section: Section
    pickup: Pickup
    connection: Connection
    tone_summary: str
    source: Source
    confidence: float = Field(ge=0.0, le=1.0)
    modules: List[ModuleConfig]
    warnings: List[str] = Field(default_factory=list)
    overall_tip: str = ""
    # verified | category_only | dev — 코드가 채움 (LLM 출력 아님)
    profile_kind: Optional[str] = None


# --- Gemini 구조화 출력용 (dict[str,float] = additionalProperties 거부 회피) ---


class ParamKV(BaseModel):
    name: str
    value: float


class LLMModuleConfig(BaseModel):
    module: ModuleName
    enabled: bool
    effect_name: Optional[str] = None
    params: List[ParamKV] = Field(default_factory=list)
    substitution: Substitution = Substitution.none
    reason: str = ""


class LLMToneResult(BaseModel):
    """API response_schema 전용. 코드 내부는 ToneResult(dict params)로 변환한다."""

    song: str
    section: Section
    pickup: Pickup
    connection: Connection
    tone_summary: str
    source: Source
    confidence: float = Field(ge=0.0, le=1.0)
    modules: List[LLMModuleConfig]
    warnings: List[str] = Field(default_factory=list)
    overall_tip: str = ""


def llm_tone_result_to_tone_result(llm: LLMToneResult) -> ToneResult:
    modules: List[ModuleConfig] = []
    for m in llm.modules:
        params = {p.name: float(p.value) for p in m.params}
        modules.append(
            ModuleConfig(
                module=m.module,
                enabled=m.enabled,
                effect_name=m.effect_name,
                params=params,
                params_real=None,
                substitution=m.substitution,
                reason=m.reason,
            )
        )
    return ToneResult(
        song=llm.song,
        section=llm.section,
        pickup=llm.pickup,
        connection=llm.connection,
        tone_summary=llm.tone_summary,
        source=llm.source,
        confidence=llm.confidence,
        modules=modules,
        warnings=list(llm.warnings),
        overall_tip=llm.overall_tip,
    )


def tone_result_to_llm_tone_result(result: ToneResult) -> LLMToneResult:
    """테스트 모킹용: ToneResult → LLM 스키마."""
    modules: List[LLMModuleConfig] = []
    for m in result.modules:
        params = [ParamKV(name=k, value=float(v)) for k, v in m.params.items()]
        modules.append(
            LLMModuleConfig(
                module=m.module,
                enabled=m.enabled,
                effect_name=m.effect_name,
                params=params,
                substitution=m.substitution,
                reason=m.reason,
            )
        )
    return LLMToneResult(
        song=result.song,
        section=result.section,
        pickup=result.pickup,
        connection=result.connection,
        tone_summary=result.tone_summary,
        source=result.source,
        confidence=result.confidence,
        modules=modules,
        warnings=list(result.warnings),
        overall_tip=result.overall_tip,
    )


class IdealChainStep(BaseModel):
    type: str
    params: Dict[str, float] = Field(default_factory=dict)


class SectionRecipe(BaseModel):
    tone_intent: ToneIntent
    ideal_chain: List[IdealChainStep] = Field(default_factory=list)


class SongRecipe(BaseModel):
    song: str
    artist: str
    verified: bool = False
    sections: Dict[str, SectionRecipe] = Field(default_factory=dict)


# --- RAG / 트레이스 (LLM 입출력 스키마가 아님. 코드가 채워 UI에 전달) ---


class RetrievalHit(BaseModel):
    id: str
    text: str
    source: str
    bm25_score: Optional[float] = None
    dense_score: Optional[float] = None
    rrf_score: Optional[float] = None
    rerank_score: Optional[float] = None


class StepTimings(BaseModel):
    """파이프라인 단계별 소요 시간(초)."""

    intent_seconds: Optional[float] = None
    retrieve_seconds: Optional[float] = None
    map_seconds: Optional[float] = None
    total_seconds: Optional[float] = None


class PipelineTrace(BaseModel):
    intent: ToneIntent
    query: str
    retrieval_mode: str
    hits: List[RetrievalHit] = Field(default_factory=list)
    attempts: int = 1
    # 실제 LLM generate 호출 횟수 (DB/none 경로=0)
    llm_calls: int = 0
    validation_errors: List[str] = Field(default_factory=list)
    fallback_modules: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    timings: Optional[StepTimings] = None
