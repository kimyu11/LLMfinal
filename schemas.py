"""ToneLens 출력 스키마 (Pydantic v2)."""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Dict, List, Optional

from pydantic import BaseModel, Field

PARAM_MIN = 1.0
PARAM_MAX = 100.0

RelativeValue = Annotated[
    float,
    Field(ge=PARAM_MIN, le=PARAM_MAX, allow_inf_nan=False),
]


def migrate_legacy_relative_params(params: dict) -> dict:
    """예전 0~10 상대값을 1~100으로 올린다. 이미 1~100이면 그대로 둔다."""
    if not params:
        return params
    values = [float(v) for v in params.values()]
    if not values or max(values) > 10.0:
        return {k: float(v) for k, v in params.items()}
    out = {}
    for key, raw in params.items():
        value = float(raw)
        scaled = 1.0 if value <= 0 else min(PARAM_MAX, value * 10.0)
        out[key] = max(PARAM_MIN, scaled)
    return out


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
    audio = "audio"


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
    params: Dict[str, RelativeValue] = Field(default_factory=dict)
    # LLM은 params(1~100)만 출력. params_real은 코드가 변환해 채운다.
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
    name: str = Field(min_length=1)
    value: RelativeValue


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


class AudioToneAnalysis(BaseModel):
    """음원 청취 분석 결과 (Gemini 구조화 출력)."""

    genre: str
    gain_level: GainLevel
    ambience: Ambience
    modulation: Modulation
    dynamics: Dynamics
    reasoning: str
    suggested_section: Section = Section.verse
    audio_summary: str = Field(
        description="한국어로 2~4문장, 들은 톤 특징과 FX150 가이드 방향"
    )

    def to_intent(self) -> ToneIntent:
        return ToneIntent(
            genre=self.genre,
            gain_level=self.gain_level,
            ambience=self.ambience,
            modulation=self.modulation,
            dynamics=self.dynamics,
            reasoning=self.reasoning,
        )


class ReferenceMetrics(BaseModel):
    """로컬 DSP로 측정한 전체 믹스의 정량 특징."""

    analyzed_seconds: float = Field(ge=0.0, le=20.0)
    sample_rate: int = Field(ge=8000, le=192000)
    spectral_centroid_hz: float = Field(ge=0.0)
    rolloff95_hz: float = Field(ge=0.0)
    slope_db_per_oct: float
    low_mid_db: float
    presence_db: float
    tail_t30_s: Optional[float] = Field(default=None, ge=0.0)
    stereo_side_minus_mid_db: Optional[float] = None
    octave_bands_db: Dict[str, float] = Field(default_factory=dict)
    caveats: List[str] = Field(default_factory=list)


class GfxClassScore(BaseModel):
    label: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)


class GfxClassification(BaseModel):
    """gfx-classifier 기반 실험적 드라이브 계열 증거."""

    model_name: str
    windows: int = Field(ge=1)
    top: List[GfxClassScore] = Field(default_factory=list)
    caveat: str


class SavedTone(BaseModel):
    """로컬 마이페이지에 저장하는 톤 가이드 레코드."""

    id: str
    created_at: str
    song: str
    artist: str
    section: Section
    pickup: Pickup
    connection: Connection
    audio_summary: str = ""
    reference_metrics: Optional[ReferenceMetrics] = None
    gfx_classification: Optional[GfxClassification] = None
    local_warnings: List[str] = Field(default_factory=list)
    result: ToneResult
    source: str = "audio"  # audio | demo
