"""데모용 디스크 캐시 (data/demo_cache/). API 키·개인정보 저장 금지."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / "data" / "demo_cache"
CACHE_SCHEMA_VERSION = 2

GeneratedBy = Literal["llm", "offline_recipe"]
ProfileKind = Literal["verified", "category_only", "names_only", "guide_params", "dev"]

BADGE_LLM_CACHE = "캐시된 결과 (LLM 생성)"
BADGE_OFFLINE = "⚠️ 오프라인 변환 결과 (LLM 미사용)"
BADGE_DEV = "⚠️ 더미 프로파일"
BADGE_CATEGORY = "카테고리 수준 가이드"
BADGE_NAMES_ONLY = "매뉴얼 이펙트명 · 절대값 미확인"
BADGE_GUIDE_PARAMS = "1~100 상대 가이드 · 기기 절대값 미확인"
QUOTA_USER_MSG = "API 한도 초과 - 캐시된 곡을 선택하세요"
QUOTA_OFFLINE_BANNER = "한도 초과로 오프라인 결과를 표시 중"
CATEGORY_UI_BANNER = (
    "카테고리 수준 가이드입니다. 값은 1~100 상대값이며, FX150에서 해당 모듈의 "
    "비슷한 이펙트를 선택하고 화면의 값 범위에 맞춰 환산하세요."
)

_SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|secret|token|password|authorization)",
    re.IGNORECASE,
)


def ensure_cache_dir() -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR


def profile_content_hash(profile_path: Path | str) -> str:
    """프로파일 파일 바이트 SHA-256 (앞 16자). 파일이 바뀌면 캐시 키도 바뀐다."""
    path = Path(profile_path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest[:16]


def gemini_model_name() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"


def profile_kind_from_flag(is_dev: bool) -> ProfileKind:
    """하위 호환: bool → kind (True=dev, False=verified)."""
    return "dev" if is_dev else "verified"


def make_cache_key(
    *,
    song: str,
    artist: str,
    section: str,
    pickup: str,
    connection: str,
    profile_hash: str,
    model: Optional[str] = None,
    profile_kind: Optional[str] = None,
) -> str:
    """요청 조건·프로파일·모델·캐시 스키마 → SHA-256."""
    model_name = model or gemini_model_name()
    kind = (profile_kind or "dev").strip()
    raw = "|".join(
        [
            song.strip(),
            artist.strip(),
            str(section).strip(),
            str(pickup).strip(),
            str(connection).strip(),
            profile_hash.strip(),
            model_name,
            kind,
            f"schema:{CACHE_SCHEMA_VERSION}",
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cache_file_path(cache_key: str) -> Path:
    return ensure_cache_dir() / f"{cache_key}.json"


def _assert_no_secrets(obj: Any, path: str = "root") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if _SECRET_KEY_RE.search(str(k)):
                raise ValueError(f"캐시에 비밀 키 필드를 넣을 수 없습니다: {path}.{k}")
            _assert_no_secrets(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _assert_no_secrets(v, f"{path}[{i}]")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_cache_meta(
    *,
    song: str,
    artist: str,
    section: str,
    pickup: str,
    connection: str,
    profile_hash: str,
    model: str,
    generated_by: GeneratedBy,
    profile_kind: ProfileKind,
    retrieval_mode: str = "hybrid",
    generated_at: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    meta: Dict[str, Any] = {
        "song": song,
        "artist": artist,
        "section": section,
        "pickup": pickup,
        "connection": connection,
        "profile_hash": profile_hash,
        "model": model,
        "generated_by": generated_by,
        "generated_at": generated_at or _utc_now_iso(),
        "profile_kind": profile_kind,
        "retrieval_mode": retrieval_mode,
        "cache_schema": CACHE_SCHEMA_VERSION,
    }
    if extra:
        meta.update(extra)
    return meta


def infer_generated_by(meta: Dict[str, Any], payload: Optional[Dict[str, Any]] = None) -> GeneratedBy:
    """기존 캐시 마이그레이션용: offline 표시가 있으면 offline_recipe."""
    if meta.get("generated_by") in ("llm", "offline_recipe"):
        return meta["generated_by"]  # type: ignore[return-value]
    if meta.get("offline_prewarm") is True:
        return "offline_recipe"
    tip = ""
    if payload and isinstance(payload.get("result"), dict):
        tip = str(payload["result"].get("overall_tip") or "")
        summary = str(payload["result"].get("tone_summary") or "")
        if "offline" in tip.lower() or "offline" in summary.lower() or "오프라인" in tip:
            return "offline_recipe"
    return "llm"


def normalize_meta(
    meta: Dict[str, Any],
    *,
    payload: Optional[Dict[str, Any]] = None,
    default_profile_kind: ProfileKind = "dev",
) -> Dict[str, Any]:
    """필수 메타 필드를 채운 복사본을 반환."""
    out = dict(meta)
    out["generated_by"] = infer_generated_by(out, payload)
    if not out.get("generated_at"):
        out["generated_at"] = out.get("saved_at") or _utc_now_iso()
    if not out.get("model"):
        out["model"] = gemini_model_name()
    if not isinstance(out.get("cache_schema"), int):
        out["cache_schema"] = 1
    if out.get("profile_kind") not in (
        "dev",
        "verified",
        "category_only",
        "names_only",
        "guide_params",
    ):
        out["profile_kind"] = default_profile_kind
    return out


def load_cached(cache_key: str) -> Optional[Dict[str, Any]]:
    path = cache_file_path(cache_key)
    if not path.is_file():
        return None
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        return None
    return data


def save_cached(
    cache_key: str,
    *,
    payload: Dict[str, Any],
    meta: Dict[str, Any],
) -> Path:
    """result/intent/trace 등만 저장. 메타·payload에 키·개인정보 금지."""
    ensure_cache_dir()
    _assert_no_secrets(payload, "payload")
    _assert_no_secrets(meta, "meta")
    normalized = normalize_meta(meta, payload=payload)
    body = {
        "cache_key": cache_key,
        "meta": {
            **normalized,
            "saved_at": _utc_now_iso(),
        },
        "result": payload.get("result"),
        "intent": payload.get("intent"),
        "trace": payload.get("trace"),
        "match_kind": payload.get("match_kind"),
        "recipe_hit": payload.get("recipe_hit"),
        "index_warnings": payload.get("index_warnings", []),
        "embed_load_seconds": payload.get("embed_load_seconds"),
        "dense_ok": payload.get("dense_ok"),
    }
    _assert_no_secrets(body)
    path = cache_file_path(cache_key)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


def migrate_cache_file(
    path: Path,
    *,
    default_profile_kind: ProfileKind = "dev",
) -> bool:
    """파일 하나를 마이그레이션. 변경되면 True."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    meta = dict(data.get("meta") or {})
    before = json.dumps(meta, sort_keys=True)
    normalized = normalize_meta(
        meta,
        payload=data,
        default_profile_kind=default_profile_kind,
    )
    # 레거시 플래그 정리
    normalized.pop("offline_prewarm", None)
    after = json.dumps(normalized, sort_keys=True)
    if before == after and meta.get("generated_by") in ("llm", "offline_recipe"):
        # generated_at/model/profile_kind도 이미 있으면 스킵
        if all(k in meta for k in ("generated_by", "generated_at", "model", "profile_kind")):
            return False
    data["meta"] = {**normalized, "saved_at": meta.get("saved_at") or _utc_now_iso()}
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return True


def migrate_cache_dir(*, default_profile_kind: ProfileKind = "dev") -> int:
    """캐시 디렉터리 전체 마이그레이션. 변경된 파일 수 반환."""
    ensure_cache_dir()
    n = 0
    for path in CACHE_DIR.glob("*.json"):
        if migrate_cache_file(path, default_profile_kind=default_profile_kind):
            n += 1
    return n


def list_cache_entries() -> List[Dict[str, Any]]:
    """캐시 파일 메타 요약 목록."""
    ensure_cache_dir()
    rows: List[Dict[str, Any]] = []
    for path in sorted(CACHE_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        meta = normalize_meta(dict(data.get("meta") or {}), payload=data)
        rows.append(
            {
                "file": path.name,
                "song": meta.get("song", ""),
                "artist": meta.get("artist", ""),
                "section": meta.get("section", ""),
                "generated_by": meta.get("generated_by", ""),
                "profile_kind": meta.get("profile_kind", ""),
                "model": meta.get("model", ""),
                "generated_at": meta.get("generated_at", ""),
            }
        )
    return rows


def find_cache_for_section(
    *,
    song: str,
    artist: str,
    section: str,
    pickup: Optional[str] = None,
    connection: Optional[str] = None,
    profile_hash: Optional[str] = None,
    profile_kind: Optional[str] = None,
    model: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """동일 요청 조건의 현재 스키마 캐시를 찾아 반환."""
    song_k = song.strip().lower()
    artist_k = artist.strip().lower()
    section_k = str(section).strip().lower()
    for path in ensure_cache_dir().glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        meta = data.get("meta") or {}
        if (
            meta.get("cache_schema") == CACHE_SCHEMA_VERSION
            and str(meta.get("song", "")).strip().lower() == song_k
            and str(meta.get("artist", "")).strip().lower() == artist_k
            and str(meta.get("section", "")).strip().lower() == section_k
            and (
                pickup is None
                or str(meta.get("pickup", "")).strip() == str(pickup).strip()
            )
            and (
                connection is None
                or str(meta.get("connection", "")).strip()
                == str(connection).strip()
            )
            and (
                profile_hash is None
                or str(meta.get("profile_hash", "")).strip()
                == str(profile_hash).strip()
            )
            and (
                profile_kind is None
                or str(meta.get("profile_kind", "")).strip()
                == str(profile_kind).strip()
            )
            and (
                model is None
                or str(meta.get("model", "")).strip() == str(model).strip()
            )
            and data.get("result") is not None
        ):
            return data
    return None


def cache_badge_messages(
    *,
    from_cache: bool,
    generated_by: Optional[str],
    profile_kind: Optional[str],
) -> List[str]:
    """UI 배지 문구 목록."""
    badges: List[str] = []
    if from_cache:
        if generated_by == "offline_recipe":
            badges.append(BADGE_OFFLINE)
        else:
            badges.append(BADGE_LLM_CACHE)
    if profile_kind == "dev":
        badges.append(BADGE_DEV)
    if profile_kind == "category_only":
        badges.append(BADGE_CATEGORY)
    if profile_kind == "names_only":
        badges.append(BADGE_NAMES_ONLY)
    if profile_kind == "guide_params":
        badges.append(BADGE_GUIDE_PARAMS)
    return badges
