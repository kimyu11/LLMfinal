"""ToneIntent → retrieve → ToneResult 매핑 (LangChain LCEL) + 검증·재시도."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_core.runnables import RunnableLambda, RunnablePassthrough
from pydantic import ValidationError

from core.fx150 import (
    CATEGORY_ONLY_WARNING,
    GUIDE_PARAMS_WARNING,
    NAMES_ONLY_WARNING,
    ParameterRangeError,
    ProfileMissingError,
    UnknownEffectError,
    UnknownParameterError,
    get_profile,
    get_profile_kind,
    list_effects_for_prompt,
    normalize_to_real,
    validate_effect,
    validate_params,
)
from core.llm import GenerateFn, QuotaExceededError, generate_structured, get_llm_backend
from core.rules import finalize
from core.songs import RecipeMatch, find_recipe_match, section_recipe_text
from pipeline.db_map import map_from_db_recipe
from pipeline.evidence import attach_evidence
from pipeline.explain import explain_tone
from pipeline.intent import infer_intent, intent_from_recipe
from pipeline.retrieve import (
    HybridIndex,
    build_retrieval_query,
    format_hits_for_prompt,
    search,
)
from schemas import (
    Connection,
    LLMToneResult,
    ModuleConfig,
    Pickup,
    PipelineTrace,
    RetrievalHit,
    Section,
    SongRecipe,
    Source,
    StepTimings,
    Substitution,
    ToneIntent,
    ToneResult,
    llm_tone_result_to_tone_result,
)

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
MAX_RETRIES = 2  # 초기 1회 + 재시도 2회 = 최대 3회 시도

# confidence 산식 (주석 명시):
# 1) source=db (곡 DB 적중, exact|song_only): 0.85
# 2) source=rag (DB 미적중 + 검색 히트 사용):
#      0.50 + 0.30 * min(1.0, best_rrf / RRF_REF)
#      RRF_REF = 2/(60+1) ≈ 0.0328  (hybrid에서 양 리스트 1위일 때 대략값)
# 3) source=llm (검색 없음/실패): 0.45
CONFIDENCE_DB = 0.85
CONFIDENCE_LLM = 0.45
CONFIDENCE_RAG_BASE = 0.50
CONFIDENCE_RAG_SPAN = 0.30
RRF_REF = 2.0 / (60.0 + 1.0)


def _load_map_prompt() -> str:
    return (PROMPTS_DIR / "map_fx150.md").read_text(encoding="utf-8")


def compute_source_and_confidence(
    *,
    recipe: Optional[SongRecipe],
    hits: List[RetrievalHit],
) -> tuple[Source, float]:
    if recipe is not None:
        return Source.db, CONFIDENCE_DB
    if hits:
        best = max((h.rrf_score or 0.0) for h in hits)
        conf = CONFIDENCE_RAG_BASE + CONFIDENCE_RAG_SPAN * min(1.0, best / RRF_REF)
        return Source.rag, float(min(0.95, conf))
    return Source.llm, CONFIDENCE_LLM


def build_map_prompt(
    *,
    song: str,
    artist: str,
    section: Section,
    pickup: Pickup,
    connection: Connection,
    intent: ToneIntent,
    recipe: Optional[SongRecipe],
    source: Source,
    confidence: float,
    knowledge_chunks: str = "(검색 결과 없음)",
    validation_errors: str = "(없음)",
    profile_kind: Optional[str] = None,
) -> str:
    template = _load_map_prompt()
    if recipe is not None:
        ideal = section_recipe_text(recipe, section)
    else:
        ideal = "(없음)"

    kind = profile_kind or get_profile_kind()
    if kind == "category_only":
        mode_rules = (
            "## category_only 모드 추가 규칙\n"
            "- 프로파일에 없는 카테고리(effect_name)는 사용 금지.\n"
            "- params에는 해당 이펙트에 등록된 파라미터명만 사용한다.\n"
            "- 값은 1~100 상대값만 사용. params_real은 출력하지 마라.\n"
            "- 실제 제품 모델명·이펙트 고유명·구체 수치(ms, Hz, dB 등)를 "
            "tone_summary/reason에 지어내지 마라.\n"
            "- 이것은 기기에 바로 넣는 프리셋이 아니라 **톤 가이드**다.\n"
            "- amp_input이면 Amp·Cab을 목록에 넣고 enabled=false.\n"
        )
    elif kind == "names_only":
        mode_rules = (
            "## names_only 모드 추가 규칙\n"
            "- effect_name은 프로파일에 있는 매뉴얼 이펙트명만 사용.\n"
            "- 파라미터 스키마가 비어 있으므로 params는 빈 리스트로 출력한다.\n"
            "- params_real·파라미터명·절대 단위를 지어내지 마라.\n"
            "- amp_input이면 Amp·Cab을 목록에 넣고 enabled=false.\n"
        )
    elif kind == "guide_params":
        mode_rules = (
            "## guide_params 모드 추가 규칙\n"
            "- effect_name은 프로파일에 있는 매뉴얼 이펙트명만 사용.\n"
            "- params에는 해당 이펙트에 등록된 파라미터명만 사용한다.\n"
            "- 값은 1~100 상대값만 사용. params_real은 출력하지 마라.\n"
            "- 파라미터명은 ToneLens 상대 가이드이며 기기 화면 표기·절대 단위를 "
            "tone_summary/reason에 지어내지 마라.\n"
            "- amp_input이면 Amp·Cab을 목록에 넣고 enabled=false.\n"
        )
    else:
        mode_rules = ""

    return (
        template.replace("{{song}}", song)
        .replace("{{artist}}", artist)
        .replace("{{section}}", section.value)
        .replace("{{pickup}}", pickup.value)
        .replace("{{connection}}", connection.value)
        .replace("{{source}}", source.value)
        .replace("{{confidence}}", str(confidence))
        .replace("{{tone_intent_json}}", intent.model_dump_json(indent=2))
        .replace("{{ideal_chain_context}}", ideal)
        .replace("{{knowledge_chunks}}", knowledge_chunks)
        .replace("{{profile_effects}}", list_effects_for_prompt())
        .replace("{{validation_errors}}", validation_errors)
        .replace("{{profile_mode_rules}}", mode_rules)
    )


def _validate_modules(modules: List[ModuleConfig]) -> List[str]:
    errors: List[str] = []
    for mod in modules:
        if not mod.enabled or not mod.effect_name:
            continue
        try:
            validate_effect(mod.module.value, mod.effect_name)
            validate_params(mod.module.value, mod.effect_name, mod.params)
        except (UnknownEffectError, UnknownParameterError, ParameterRangeError) as e:
            errors.append(str(e))
    return errors


def _fallback_invalid_modules(
    result: ToneResult, errors: List[str]
) -> tuple[ToneResult, List[str]]:
    """재시도 소진 후 폴백. 폴백된 모듈명 목록도 반환."""
    fallen: List[str] = []
    for mod in result.modules:
        if not mod.effect_name:
            continue
        try:
            validate_effect(mod.module.value, mod.effect_name)
        except UnknownEffectError:
            msg = (
                f"{mod.module.value}: 이펙트 '{mod.effect_name}' 검증 실패 → "
                "effect_name=null, substitution=none 폴백"
            )
            fallen.append(mod.module.value)
            mod.effect_name = None
            mod.params = {}
            mod.params_real = None
            mod.substitution = Substitution.none
            mod.enabled = False
            mod.reason = "프로파일에 없는 이펙트로 폴백 처리됨"
            if msg not in result.warnings:
                result.warnings.append(msg)
            continue
        try:
            validate_params(mod.module.value, mod.effect_name, mod.params)
        except (UnknownParameterError, ParameterRangeError) as e:
            msg = (
                f"{mod.module.value}/{mod.effect_name}: 파라미터 검증 실패 → "
                "params 비움"
            )
            fallen.append(mod.module.value)
            mod.params = {}
            mod.params_real = None
            mod.reason = "프로파일에 없는 파라미터를 제거함"
            detail = f"{msg} ({e})"
            if detail not in result.warnings:
                result.warnings.append(detail)
    for err in errors:
        note = f"검증 실패(재시도 소진): {err}"
        if note not in result.warnings:
            result.warnings.append(note)
    return result, fallen


def apply_params_real(result: ToneResult) -> ToneResult:
    kind = get_profile_kind()
    result.profile_kind = kind
    if kind == "category_only":
        for mod in result.modules:
            mod.params_real = None
        if CATEGORY_ONLY_WARNING not in result.warnings:
            result.warnings.append(CATEGORY_ONLY_WARNING)
        return result
    if kind == "names_only":
        for mod in result.modules:
            mod.params_real = None
        if NAMES_ONLY_WARNING not in result.warnings:
            result.warnings.append(NAMES_ONLY_WARNING)
        return result
    if kind == "guide_params":
        for mod in result.modules:
            mod.params_real = None
        if GUIDE_PARAMS_WARNING not in result.warnings:
            result.warnings.append(GUIDE_PARAMS_WARNING)
        return result

    for mod in result.modules:
        if not mod.effect_name or not mod.params:
            mod.params_real = None
            continue
        real: Dict[str, float] = {}
        try:
            for pname, pval in mod.params.items():
                real[pname] = normalize_to_real(
                    mod.module.value, mod.effect_name, pname, pval
                )
            mod.params_real = real
        except ProfileMissingError as e:
            mod.params_real = None
            w = f"{mod.module.value}/{mod.effect_name}: {e}"
            if w not in result.warnings:
                result.warnings.append(w)
        except UnknownEffectError as e:
            mod.params_real = None
            w = f"{mod.module.value}: {e}"
            if w not in result.warnings:
                result.warnings.append(w)
    return result


def _has_section_recipe(recipe: Optional[SongRecipe], section: Section) -> bool:
    if recipe is None:
        return False
    return section.value in recipe.sections


def map_with_validation(
    *,
    song: str,
    artist: str,
    section: Section,
    pickup: Pickup,
    connection: Connection,
    intent: ToneIntent,
    recipe: Optional[SongRecipe],
    hits: List[RetrievalHit],
    caller: Optional[GenerateFn] = None,
) -> tuple[ToneResult, int, List[str], List[str], int]:
    """맵핑 + 검증.

    반환: (result, attempts, validation_errors, fallback_modules, llm_calls)
    """
    # 3-a: 곡 DB 섹션 적중 → LLM 0회
    if _has_section_recipe(recipe, section):
        assert recipe is not None
        _, result = map_from_db_recipe(
            song=song,
            section=section,
            pickup=pickup,
            connection=connection,
            recipe=recipe,
        )
        result = explain_tone(intent, result)
        result = attach_evidence(result, hits)
        result = apply_params_real(result)
        result = finalize(result)
        return result, 0, [], [], 0

    # 3-d / local: caller 미주입이면 체인 맵핑은 키워드 규칙
    # (local은 Intent만 LLM, map은 코드)
    if caller is None and get_llm_backend() in ("", "none", "local"):
        from pipeline.none_rules import map_from_keywords

        source, confidence = compute_source_and_confidence(recipe=None, hits=hits)
        result = map_from_keywords(
            song=song,
            section=section,
            pickup=pickup,
            connection=connection,
            intent=intent,
        )
        result.source = source
        result.confidence = confidence
        if get_llm_backend() == "local":
            w = "LLM_BACKEND=local: ToneIntent만 로컬 LLM, 체인은 규칙 테이블"
            if w not in result.warnings:
                result.warnings.append(w)
        result = explain_tone(intent, result)
        result = attach_evidence(result, hits)
        result = apply_params_real(result)
        result = finalize(result)
        return result, 0, [], [], 0

    source, confidence = compute_source_and_confidence(recipe=recipe, hits=hits)
    knowledge = format_hits_for_prompt(hits)
    validation_errors_text = "(없음)"
    last_result: Optional[ToneResult] = None
    last_errors: List[str] = []
    attempts = 0
    llm_calls = 0
    all_errors: List[str] = []
    fallback_modules: List[str] = []

    for attempt in range(MAX_RETRIES + 1):
        attempts = attempt + 1
        prompt = build_map_prompt(
            song=song,
            artist=artist,
            section=section,
            pickup=pickup,
            connection=connection,
            intent=intent,
            recipe=recipe,
            source=source,
            confidence=confidence,
            knowledge_chunks=knowledge,
            validation_errors=validation_errors_text,
            profile_kind=get_profile_kind(),
        )
        try:
            # Gemini Developer API는 dict[str,float](additionalProperties)를 거부하므로
            # LLM용 리스트 스키마로 받고 내부 ToneResult(dict)로 변환한다.
            llm_raw = generate_structured(prompt, LLMToneResult, caller=caller)
            llm_calls += 1
            raw = llm_tone_result_to_tone_result(llm_raw)
        except QuotaExceededError:
            # 한도 오류는 검증 재시도와 분리 — 즉시 전파
            raise
        except (ValidationError, Exception) as e:
            last_errors = [f"구조화 출력/파싱 실패: {e}"]
            all_errors.extend(last_errors)
            validation_errors_text = "\n".join(last_errors)
            if attempt >= MAX_RETRIES:
                raise
            continue

        raw.song = song
        raw.section = section
        raw.pickup = pickup
        raw.connection = connection
        raw.source = source
        raw.confidence = confidence

        errors = _validate_modules(raw.modules)
        last_result = raw
        last_errors = errors
        if errors:
            all_errors.extend(errors)
        if not errors:
            break
        validation_errors_text = "\n".join(errors)

    if last_result is None:
        raise RuntimeError("맵핑 결과가 비어 있습니다.")

    if last_errors:
        last_result, fallback_modules = _fallback_invalid_modules(
            last_result, last_errors
        )

    last_result = explain_tone(intent, last_result)
    last_result = attach_evidence(last_result, hits)
    last_result = apply_params_real(last_result)
    last_result = finalize(last_result)
    return last_result, attempts, all_errors, fallback_modules, llm_calls


def run_pipeline(
    *,
    song: str,
    artist: str,
    section: Section | str,
    pickup: Pickup | str,
    connection: Connection | str,
    recipe: Optional[SongRecipe] = None,
    songs: Optional[List[SongRecipe]] = None,
    caller: Optional[GenerateFn] = None,
    index: Optional[HybridIndex] = None,
    retrieval_mode: str = "hybrid",
    top_k: int = 4,
    rerank: Optional[bool] = None,
    match: Optional[RecipeMatch] = None,
) -> Dict[str, Any]:
    """LCEL: intent → retrieve → map. 반환에 trace 포함."""
    section_e = Section(section) if isinstance(section, str) else section
    pickup_e = Pickup(pickup) if isinstance(pickup, str) else pickup
    connection_e = Connection(connection) if isinstance(connection, str) else connection

    if match is None and songs is not None:
        match = find_recipe_match(songs, song, artist)
    if match is not None and recipe is None:
        recipe = match.recipe
    if match is None:
        match = RecipeMatch(recipe=recipe, match_kind="exact" if recipe else "none")

    timings: Dict[str, float] = {}
    llm_call_count = {"intent": 0, "map": 0}
    t_pipeline = time.perf_counter()

    def _do_intent(inputs: Dict[str, Any]) -> ToneIntent:
        t0 = time.perf_counter()
        recipe_in = inputs.get("recipe")
        section_in: Section = inputs["section"]
        used_db = (
            recipe_in is not None
            and intent_from_recipe(recipe_in, section_in) is not None
        )
        backend = get_llm_backend()
        used_none = (
            not used_db
            and caller is None
            and backend in ("", "none")
        )
        intent = infer_intent(
            song=inputs["song"],
            artist=inputs["artist"],
            section=section_in,
            pickup=inputs["pickup"],
            connection=inputs["connection"],
            recipe=recipe_in,
            caller=caller,
        )
        # DB·none 키워드=0, local Intent / gemini / 주입 caller=1
        llm_call_count["intent"] = 0 if (used_db or used_none) else 1
        timings["intent_seconds"] = time.perf_counter() - t0
        return intent

    def _do_retrieve(inputs: Dict[str, Any]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        intent: ToneIntent = inputs["intent"]
        query = build_retrieval_query(
            song=inputs["song"],
            section=inputs["section"].value,
            pickup=inputs["pickup"].value,
            intent=intent,
        )
        hits: List[RetrievalHit] = []
        ret_warnings: List[str] = []
        mode = inputs.get("retrieval_mode", "hybrid")
        if index is not None:
            hits, ret_warnings = search(
                index,
                query,
                mode=mode,
                top_k=int(inputs.get("top_k", 4)),
                rerank=rerank,
            )
        else:
            ret_warnings.append("검색 인덱스가 없어 retrieve를 건너뜁니다.")
        timings["retrieve_seconds"] = time.perf_counter() - t0
        return {
            "query": query,
            "hits": hits,
            "retrieval_warnings": ret_warnings,
            "retrieval_mode_used": mode,
        }

    def _after_retrieve(inputs: Dict[str, Any]) -> Dict[str, Any]:
        ret = inputs["retrieval"]
        merged = dict(inputs)
        merged.update(ret)
        return merged

    def _do_map(inputs: Dict[str, Any]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        result, attempts, val_errors, fallen, map_llm = map_with_validation(
            song=inputs["song"],
            artist=inputs["artist"],
            section=inputs["section"],
            pickup=inputs["pickup"],
            connection=inputs["connection"],
            intent=inputs["intent"],
            recipe=inputs.get("recipe"),
            hits=inputs.get("hits") or [],
            caller=caller,
        )
        llm_call_count["map"] = map_llm
        timings["map_seconds"] = time.perf_counter() - t0
        warn = match.artist_mismatch_warning if match else None
        if warn and warn not in result.warnings:
            result.warnings.append(warn)

        for w in inputs.get("retrieval_warnings") or []:
            if w not in result.warnings:
                result.warnings.append(w)

        timings["total_seconds"] = time.perf_counter() - t_pipeline
        total_llm = int(llm_call_count["intent"]) + int(llm_call_count["map"])
        trace = PipelineTrace(
            intent=inputs["intent"],
            query=inputs.get("query") or "",
            retrieval_mode=inputs.get("retrieval_mode_used") or retrieval_mode,
            hits=inputs.get("hits") or [],
            attempts=attempts,
            llm_calls=total_llm,
            validation_errors=val_errors,
            fallback_modules=fallen,
            warnings=list(result.warnings),
            timings=StepTimings(
                intent_seconds=timings.get("intent_seconds"),
                retrieve_seconds=timings.get("retrieve_seconds"),
                map_seconds=timings.get("map_seconds"),
                total_seconds=timings.get("total_seconds"),
            ),
        )
        return {"result": result, "trace": trace}

    def _finalize_out(inputs: Dict[str, Any]) -> Dict[str, Any]:
        mapped = inputs["mapped"]
        return {
            **inputs,
            "result": mapped["result"],
            "trace": mapped["trace"],
        }

    # RunnablePassthrough.assign 패턴: intent → retrieve → map
    chain = (
        RunnablePassthrough.assign(intent=RunnableLambda(_do_intent))
        .assign(retrieval=RunnableLambda(_do_retrieve))
        | RunnableLambda(_after_retrieve)
        | RunnablePassthrough.assign(mapped=RunnableLambda(_do_map))
        | RunnableLambda(_finalize_out)
    )

    out = chain.invoke(
        {
            "song": song,
            "artist": artist,
            "section": section_e,
            "pickup": pickup_e,
            "connection": connection_e,
            "recipe": recipe,
            "retrieval_mode": retrieval_mode,
            "top_k": top_k,
        }
    )
    return out


def ensure_profile_loaded() -> None:
    get_profile()
