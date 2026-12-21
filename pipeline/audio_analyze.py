"""음원 업로드 → Gemini 분석 → FX150 톤 가이드."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Optional, Tuple, Union

from pydantic import ValidationError

from core.fx150 import get_profile_kind, load_resolved_profile
from core.llm import (
    AudioGenerateFn,
    LLMError,
    QuotaExceededError,
    generate_structured_with_audio,
)
from core.rules import finalize
from pipeline.explain import explain_tone
from pipeline.gfx_classifier import format_gfx_evidence, try_classify_gfx
from pipeline.map_fx150 import apply_params_real
from pipeline.none_rules import map_from_keywords
from pipeline.reference_metrics import (
    format_reference_evidence,
    try_analyze_reference_metrics,
)
from schemas import (
    AudioToneAnalysis,
    Connection,
    Pickup,
    Section,
    Source,
    ToneResult,
)

ROOT = Path(__file__).resolve().parents[1]
PROMPT_PATH = ROOT / "prompts" / "audio_analyze.md"
MAX_AUDIO_BYTES = 15 * 1024 * 1024
MAX_RETRIES = 2
ALLOWED_SUFFIX = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}


def _load_prompt(
    *,
    song: str,
    artist: str,
    section_hint: str,
    local_evidence: str = "",
) -> str:
    raw = PROMPT_PATH.read_text(encoding="utf-8")
    return (
        raw.replace("{song}", song)
        .replace("{artist}", artist)
        .replace("{section_hint}", section_hint or "(없음)")
        .replace("{local_evidence}", local_evidence or "(로컬 보조 근거 없음)")
    )


def save_upload_to_temp(
    data: bytes,
    *,
    filename: str,
) -> Path:
    """업로드 바이트를 임시 파일로 저장. 호출측에서 unlink 권장."""
    if len(data) > MAX_AUDIO_BYTES:
        raise LLMError(
            f"파일이 너무 큽니다 (최대 {MAX_AUDIO_BYTES // (1024 * 1024)}MB)."
        )
    suffix = Path(filename).suffix.lower() or ".mp3"
    if suffix not in ALLOWED_SUFFIX:
        raise LLMError(
            f"지원하지 않는 형식입니다: {suffix}. mp3/wav/m4a 등을 사용하세요."
        )
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        tmp.write(data)
        tmp.flush()
    finally:
        tmp.close()
    return Path(tmp.name)


def analyze_audio(
    *,
    audio_path: Union[str, Path],
    song: str,
    artist: str,
    section_hint: str = "",
    local_evidence: str = "",
    caller: Optional[AudioGenerateFn] = None,
) -> Tuple[AudioToneAnalysis, int]:
    """음원 분석. 반환: (analysis, llm_calls)."""
    prompt = _load_prompt(
        song=song,
        artist=artist,
        section_hint=section_hint,
        local_evidence=local_evidence,
    )
    last_err: Optional[Exception] = None
    llm_calls = 0
    for attempt in range(MAX_RETRIES + 1):
        try:
            analysis = generate_structured_with_audio(
                prompt,
                audio_path,
                AudioToneAnalysis,
                caller=caller,
            )
            llm_calls += 1
            return analysis, llm_calls
        except QuotaExceededError:
            raise
        except (ValidationError, LLMError, Exception) as e:
            last_err = e
            if isinstance(e, LLMError) and "LLM_BACKEND" in str(e):
                raise
            if attempt >= MAX_RETRIES:
                break
    raise LLMError(f"음원 분석 실패 (재시도 소진): {last_err}") from last_err


def analyze_local_audio_evidence(
    audio_path: Union[str, Path],
) -> dict:
    """Gemini와 독립적으로 ToneForge/GFX 로컬 근거를 측정한다."""
    reference_metrics, reference_warning = try_analyze_reference_metrics(audio_path)
    gfx_classification, gfx_warning = try_classify_gfx(audio_path)
    evidence = []
    if reference_metrics is not None:
        evidence.append(format_reference_evidence(reference_metrics))
    if gfx_classification is not None:
        evidence.append(format_gfx_evidence(gfx_classification))
    return {
        "reference_metrics": reference_metrics,
        "gfx_classification": gfx_classification,
        "local_warnings": [
            warning
            for warning in (reference_warning, gfx_warning)
            if warning
        ],
        "prompt_evidence": "\n".join(evidence),
    }


def run_audio_tone_pipeline(
    *,
    audio_path: Union[str, Path],
    song: str,
    artist: str,
    pickup: Pickup | str,
    connection: Connection | str,
    section: Optional[Section | str] = None,
    caller: Optional[AudioGenerateFn] = None,
) -> dict:
    """분석 → 코드 맵핑 → finalize.

    맵핑은 LLM을 한 번 더 쓰지 않고, 분석된 ToneIntent + none_rules로 확정한다.
    """
    # 프로파일 로드 보장
    load_resolved_profile()

    pu = pickup if isinstance(pickup, Pickup) else Pickup(pickup)
    conn = connection if isinstance(connection, Connection) else Connection(connection)
    hint = ""
    if section is not None:
        hint = section.value if isinstance(section, Section) else str(section)

    local = analyze_local_audio_evidence(audio_path)
    reference_metrics = local["reference_metrics"]
    gfx_classification = local["gfx_classification"]

    analysis, llm_calls = analyze_audio(
        audio_path=audio_path,
        song=song,
        artist=artist,
        section_hint=hint,
        local_evidence=local["prompt_evidence"],
        caller=caller,
    )
    intent = analysis.to_intent()
    if section is not None:
        sec = section if isinstance(section, Section) else Section(section)
    else:
        sec = analysis.suggested_section

    result = map_from_keywords(
        song=song,
        section=sec,
        pickup=pu,
        connection=conn,
        intent=intent,
    )
    result.source = Source.audio
    result.confidence = 0.7
    result.tone_summary = analysis.audio_summary or result.tone_summary
    result.warnings = [
        w
        for w in result.warnings
        if "LLM_BACKEND=none" not in w and "키워드 규칙" not in w
    ]
    result.warnings.insert(
        0,
        "음원 분석(Gemini) + FX150 코드 맵핑. 원본 음원은 저장하지 않습니다.",
    )
    if reference_metrics is not None:
        result.warnings.append(
            "ToneForge 기반 로컬 DSP 측정치를 ToneIntent 보조 근거로 사용했습니다."
        )
    if gfx_classification is not None:
        result.warnings.append(
            "gfx-classifier 결과는 실험적 드라이브 계열 근거이며 FX150 설정으로 직접 변환하지 않았습니다."
        )
    result.profile_kind = get_profile_kind()
    result = explain_tone(intent, result)
    if analysis.audio_summary:
        result.tone_summary = analysis.audio_summary
    result = apply_params_real(result)
    result = finalize(result)

    return {
        "analysis": analysis,
        "intent": intent,
        "result": result,
        "llm_calls": llm_calls,
        "section": sec,
        "reference_metrics": reference_metrics,
        "gfx_classification": gfx_classification,
        "local_warnings": local["local_warnings"],
    }
