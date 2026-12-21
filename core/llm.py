"""LLM 백엔드 라우팅 (none | gemini | local). 호출부는 테스트에서 모킹 가능.

기본 LLM_BACKEND=none — 실제 Gemini를 호출하지 않는다.
local은 ToneIntent만 생성하고 체인 맵핑은 코드 규칙을 쓴다.
오디오 분석은 Gemini 전용 (generate_structured_with_audio).
"""

from __future__ import annotations

import mimetypes
import os
from pathlib import Path
from typing import Callable, Optional, Type, TypeVar, Union

from pydantic import BaseModel

from core.usage import record_attempt, record_fail, record_success

T = TypeVar("T", bound=BaseModel)

# (prompt, schema_model) -> 파싱된 모델. 테스트에서 주입.
GenerateFn = Callable[[str, Type[BaseModel]], BaseModel]
# (prompt, audio_path, schema_model) -> 파싱된 모델
AudioGenerateFn = Callable[[str, Union[str, Path], Type[BaseModel]], BaseModel]


def _resolve_api_key() -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        try:
            import streamlit as st

            api_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
        except Exception:
            api_key = ""
    return api_key


def has_gemini_api_key() -> bool:
    return bool(_resolve_api_key())


def _audio_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if mime and mime.startswith("audio/"):
        return mime
    ext = path.suffix.lower()
    return {
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".aac": "audio/aac",
        ".ogg": "audio/ogg",
        ".flac": "audio/flac",
    }.get(ext, "audio/mpeg")


class LLMError(RuntimeError):
    """API 키 없음 또는 호출 실패."""


class QuotaExceededError(LLMError):
    """API 한도(429 / RESOURCE_EXHAUSTED) — 검증 재시도 대상이 아님."""


def get_llm_backend() -> str:
    """LLM_BACKEND: none(기본) | gemini | local(ToneIntent만)."""
    return (os.getenv("LLM_BACKEND", "none") or "none").strip().lower()


def is_quota_error(exc: BaseException) -> bool:
    blob = f"{type(exc).__name__}: {exc}".lower()
    markers = (
        "429",
        "resource_exhausted",
        "quota exceeded",
        "rate limit",
        "ratelimit",
        "exceeded your current quota",
    )
    return any(m in blob for m in markers)


def _thinking_budget_from_env() -> Optional[int]:
    raw = os.getenv("GEMINI_THINKING_BUDGET", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as e:
        raise LLMError(
            f"GEMINI_THINKING_BUDGET은 정수여야 합니다 (현재: {raw!r})"
        ) from e


def _default_gemini_caller(prompt: str, schema_model: Type[BaseModel]) -> BaseModel:
    api_key = _resolve_api_key()
    if not api_key:
        raise LLMError(
            "GEMINI_API_KEY가 없습니다. .env 또는 st.secrets에 키를 설정하세요."
        )

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    try:
        from google import genai
        from google.genai import types
    except ImportError as e:
        raise LLMError("google-genai 패키지가 필요합니다. pip install google-genai") from e

    config_kwargs: dict = {
        "response_mime_type": "application/json",
        "response_schema": schema_model,
    }
    budget = _thinking_budget_from_env()
    if budget is not None:
        config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=budget)

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta"),
    )
    record_attempt()
    try:
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )
    except Exception as e:
        record_fail(is_429=is_quota_error(e))
        if is_quota_error(e):
            raise QuotaExceededError(
                "API 한도 초과 - 캐시된 곡을 선택하세요"
            ) from e
        raise LLMError(f"Gemini 호출 실패: {e}") from e

    record_success()

    text = getattr(response, "text", None)
    if not text:
        raise LLMError("Gemini 응답이 비어 있습니다.")

    return schema_model.model_validate_json(text)


def _default_gemini_audio_caller(
    prompt: str,
    audio_path: Union[str, Path],
    schema_model: Type[BaseModel],
) -> BaseModel:
    api_key = _resolve_api_key()
    if not api_key:
        raise LLMError(
            "음원 분석에는 GEMINI_API_KEY가 필요합니다. .env에 키를 넣고 "
            "LLM_BACKEND=gemini 로 설정하세요."
        )

    path = Path(audio_path)
    if not path.exists():
        raise LLMError(f"오디오 파일이 없습니다: {path}")

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    try:
        from google import genai
        from google.genai import types
    except ImportError as e:
        raise LLMError("google-genai 패키지가 필요합니다. pip install google-genai") from e

    config_kwargs: dict = {
        "response_mime_type": "application/json",
        "response_schema": schema_model,
    }
    budget = _thinking_budget_from_env()
    if budget is not None:
        config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=budget)

    audio_bytes = path.read_bytes()
    mime = _audio_mime(path)
    contents = [
        types.Part.from_bytes(data=audio_bytes, mime_type=mime),
        prompt,
    ]

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta"),
    )
    record_attempt()
    try:
        response = client.models.generate_content(
            model=model_name,
            contents=contents,
            config=types.GenerateContentConfig(**config_kwargs),
        )
    except Exception as e:
        record_fail(is_429=is_quota_error(e))
        if is_quota_error(e):
            raise QuotaExceededError(
                "API 한도 초과 — 잠시 후 다시 시도하거나 제목·가수 경로를 사용하세요"
            ) from e
        raise LLMError(f"Gemini 오디오 분석 실패: {e}") from e

    record_success()
    text = getattr(response, "text", None)
    if not text:
        raise LLMError("Gemini 오디오 응답이 비어 있습니다.")
    return schema_model.model_validate_json(text)


def _none_backend_caller(prompt: str, schema_model: Type[BaseModel]) -> BaseModel:
    raise LLMError(
        "LLM_BACKEND=none 입니다. DB 매핑·키워드 규칙을 사용하거나 "
        "caller를 주입하세요. 실제 API는 호출하지 않습니다."
    )


def resolve_default_caller() -> GenerateFn:
    backend = get_llm_backend()
    if backend in ("", "none"):
        return _none_backend_caller
    if backend == "gemini":
        return _default_gemini_caller
    if backend == "local":
        from core.local_llm import local_generate_structured

        return local_generate_structured
    raise LLMError(f"알 수 없는 LLM_BACKEND: {backend!r}")


def generate_structured(
    prompt: str,
    schema_model: Type[T],
    *,
    caller: Optional[GenerateFn] = None,
) -> T:
    """프롬프트를 보내고 schema_model로 검증된 객체를 반환한다."""
    fn = caller or resolve_default_caller()
    result = fn(prompt, schema_model)
    if not isinstance(result, schema_model):
        result = schema_model.model_validate(result.model_dump())
    return result  # type: ignore[return-value]


def generate_structured_with_audio(
    prompt: str,
    audio_path: Union[str, Path],
    schema_model: Type[T],
    *,
    caller: Optional[AudioGenerateFn] = None,
) -> T:
    """오디오+프롬프트로 구조화 출력을 받는다. Gemini 전용.

    LLM_BACKEND가 none이어도 API 키가 있으면 음원 분석만 Gemini로 호출한다.
    """
    if caller is not None:
        result = caller(prompt, audio_path, schema_model)
    else:
        if not _resolve_api_key():
            raise LLMError(
                "음원 분석에는 GEMINI_API_KEY가 필요합니다. "
                ".env에 키를 넣거나 제목·가수 경로를 이용하세요."
            )
        result = _default_gemini_audio_caller(prompt, audio_path, schema_model)
    if not isinstance(result, schema_model):
        result = schema_model.model_validate(result.model_dump())
    return result  # type: ignore[return-value]