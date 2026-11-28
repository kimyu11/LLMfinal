"""로컬 LLM (Phi-3 / GGUF via llama-cpp). ToneIntent JSON만 지원.

맵핑·설명은 코드 규칙이 담당한다. 모델 파일은 LOCAL_MODEL_PATH로 지정.
"""

from __future__ import annotations

import json
import os
import re
from typing import Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from core.llm import LLMError
from core.usage import record_attempt, record_fail, record_success
from schemas import ToneIntent

T = TypeVar("T", bound=BaseModel)

_llm_instance = None


def _extract_json_object(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("로컬 LLM 응답에서 JSON 객체를 찾지 못했습니다.")
    return text[start : end + 1]


def _load_llama():
    global _llm_instance
    if _llm_instance is not None:
        return _llm_instance

    path = os.getenv("LOCAL_MODEL_PATH", "").strip()
    if not path:
        raise LLMError(
            "LLM_BACKEND=local 인데 LOCAL_MODEL_PATH가 없습니다. "
            "Phi-3 GGUF 경로를 .env에 설정하세요."
        )
    if not os.path.isfile(path):
        raise LLMError(f"LOCAL_MODEL_PATH 파일이 없습니다: {path}")

    try:
        from llama_cpp import Llama
    except ImportError as e:
        raise LLMError(
            "llama-cpp-python이 필요합니다. "
            "pip install llama-cpp-python 후 LOCAL_MODEL_PATH를 설정하세요."
        ) from e

    n_ctx = int(os.getenv("LOCAL_N_CTX", "2048") or "2048")
    n_gpu = int(os.getenv("LOCAL_N_GPU_LAYERS", "0") or "0")
    _llm_instance = Llama(
        model_path=path,
        n_ctx=n_ctx,
        n_gpu_layers=n_gpu,
        verbose=False,
    )
    return _llm_instance


def reset_local_llm_for_tests() -> None:
    global _llm_instance
    _llm_instance = None


def local_generate_structured(prompt: str, schema_model: Type[T]) -> T:
    """로컬 모델로 구조화 출력. ToneIntent만 허용."""
    if schema_model is not ToneIntent:
        raise LLMError(
            "로컬 백엔드는 ToneIntent만 생성합니다. "
            "체인 맵핑은 none_rules/db_map을 사용하세요."
        )

    llm = _load_llama()
    max_tokens = int(os.getenv("LOCAL_MAX_TOKENS", "512") or "512")
    record_attempt()
    try:
        out = llm(
            prompt
            + "\n\nRespond with a single JSON object only, matching the ToneIntent schema.",
            max_tokens=max_tokens,
            temperature=0.1,
            stop=["```\n\n", "\n\n\n"],
        )
        text = out["choices"][0]["text"]
        raw = _extract_json_object(text)
        result = schema_model.model_validate_json(raw)
    except LLMError:
        record_fail(is_429=False)
        raise
    except ValidationError as e:
        record_fail(is_429=False)
        raise LLMError(f"로컬 LLM JSON 검증 실패: {e}") from e
    except Exception as e:
        record_fail(is_429=False)
        raise LLMError(f"로컬 LLM 호출 실패: {e}") from e

    record_success()
    return result  # type: ignore[return-value]
