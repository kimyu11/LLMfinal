"""실 Gemini API로 ToneLens 파이프라인 스모크 테스트.

API 키 값은 절대 출력하지 않는다.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

# .env 로드 (키 값은 절대 출력하지 않음). override로 셸 빈 값을 덮어쓴다.
load_dotenv(ROOT / ".env", override=True)


def _api_key_set() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def _classify_error(exc: BaseException) -> str:
    msg = str(exc).lower()
    full = f"{type(exc).__name__}: {exc}".lower()
    blob = full + "\n" + traceback.format_exc().lower()

    if any(
        x in blob
        for x in (
            "api key",
            "api_key",
            "unauthorized",
            "permission_denied",
            "401",
            "403",
            "invalid_argument.*key",
            "gemini_api_key",
            "인증",
        )
    ):
        return "인증"

    if any(
        x in blob
        for x in (
            "model",
            "not found",
            "404",
            "gemini_model",
            "model_name",
        )
    ) and "schema" not in blob:
        # model not found vs schema — prefer model if explicit
        if "model" in msg or "not found" in msg or "404" in msg:
            return "모델명"

    if any(
        x in blob
        for x in (
            "additionalproperties",
            "response_schema",
            "dict[str",
            "unsupported",
            "invalid schema",
            "schema",
            "properties.*additional",
            "type.*object",
        )
    ) and any(
        x in blob
        for x in (
            "schema",
            "additionalproperties",
            "dict[",
            "unsupported",
            "invalid_argument",
        )
    ):
        return "구조화 출력 스키마 거부"

    if any(
        x in blob
        for x in (
            "validationerror",
            "model_validate",
            "jsondecode",
            "expecting value",
            "parse",
            "파싱",
            "구조화 출력/파싱 실패",
        )
    ):
        return "응답 파싱"

    if any(
        x in blob
        for x in (
            "unknown effect",
            "검증 실패",
            "validate_effect",
            "profile",
        )
    ):
        return "검증 실패"

    # Gemini HTTP 에러 재분류
    if "invalid_argument" in blob or "400" in blob:
        if "schema" in blob or "dict" in blob or "additional" in blob:
            return "구조화 출력 스키마 거부"
        return "모델명"

    return "기타(미분류)"


def run_once(*, quiet: bool = False) -> dict:
    """한 번 실행. quiet=True면 상세 출력 생략(연속 실행용)."""
    from core.fx150 import load_resolved_profile, load_profile
    from core.songs import find_recipe_match, load_songs
    from pipeline.corpus import build_corpus
    from pipeline.intent import infer_intent
    from pipeline.map_fx150 import map_with_validation
    from pipeline.retrieve import (
        build_index,
        build_retrieval_query,
        search,
    )
    from schemas import Connection, Pickup, Section

    song = "Smells Like Teen Spirit"
    artist = "Nirvana"
    section = Section.solo
    pickup = Pickup.humbucker
    connection = Connection.amp_input

    timings: dict[str, float] = {}
    t0 = time.perf_counter()

    profile, profile_kind, path = load_resolved_profile()
    load_profile(path)
    _, songs = load_songs()
    match = find_recipe_match(songs, song, artist)
    recipe = match.recipe

    chunks = build_corpus(
        profile=profile,
        is_dev_profile=(profile_kind == "dev"),
        profile_path=path,
    )
    index = build_index(chunks)
    timings["setup"] = time.perf_counter() - t0

    # (a) ToneIntent
    t1 = time.perf_counter()
    intent = infer_intent(
        song=song,
        artist=artist,
        section=section,
        pickup=pickup,
        connection=connection,
        recipe=recipe,
    )
    timings["intent"] = time.perf_counter() - t1

    if not quiet:
        print("\n=== (a) ToneIntent ===")
        print(intent.model_dump_json(indent=2, ensure_ascii=False))

    # (b) 검색 히트
    t2 = time.perf_counter()
    query = build_retrieval_query(
        song=song,
        section=section.value,
        pickup=pickup.value,
        intent=intent,
    )
    hits, ret_warnings = search(index, query, mode="hybrid", top_k=4)
    timings["retrieve"] = time.perf_counter() - t2

    hit_ids = [h.id for h in hits]
    if not quiet:
        print("\n=== (b) 검색 히트 id 목록 ===")
        print(json.dumps(hit_ids, ensure_ascii=False, indent=2))
        if ret_warnings:
            print("retrieve warnings:", ret_warnings)

    # (c)(d) map + validation
    t3 = time.perf_counter()
    result, attempts, validation_errors, fallback_modules, _llm_calls = map_with_validation(
        song=song,
        artist=artist,
        section=section,
        pickup=pickup,
        connection=connection,
        intent=intent,
        recipe=recipe,
        hits=hits,
    )
    timings["map"] = time.perf_counter() - t3
    timings["total_llm_pipeline"] = timings["intent"] + timings["retrieve"] + timings["map"]

    # retries = attempts - 1 (첫 시도 제외)
    retries = max(0, attempts - 1)

    if not quiet:
        print("\n=== (c) 최종 ToneResult JSON ===")
        print(result.model_dump_json(indent=2, ensure_ascii=False))

        print("\n=== (d) 재시도 / validation_errors ===")
        print(f"attempts={attempts}  retries={retries}")
        print(f"validation_errors={json.dumps(validation_errors, ensure_ascii=False)}")
        print(f"fallback_modules={fallback_modules}")

        print("\n=== (e) 단계별 소요 시간 (초) ===")
        for k, v in timings.items():
            print(f"  {k}: {v:.3f}")

    return {
        "ok": True,
        "intent": intent.model_dump(),
        "hit_ids": hit_ids,
        "result": result.model_dump(),
        "attempts": attempts,
        "retries": retries,
        "validation_errors": validation_errors,
        "fallback_modules": fallback_modules,
        "timings": timings,
        "schema_ok": True,
    }


def _run_thinking_compare(*, budget: str = "0", rounds: int = 2) -> int:
    """미설정 vs GEMINI_THINKING_BUDGET 설정 시 소요시간·검증 통과율 비교."""
    print("=== thinking budget compare ===")
    print(f"설정값(비교군): GEMINI_THINKING_BUDGET={budget!r}, rounds={rounds}")
    rows = []

    def _batch(label: str, set_budget: bool):
        if set_budget:
            os.environ["GEMINI_THINKING_BUDGET"] = budget
        else:
            os.environ.pop("GEMINI_THINKING_BUDGET", None)
        for i in range(1, rounds + 1):
            t0 = time.perf_counter()
            try:
                out = run_once(quiet=True)
                elapsed = time.perf_counter() - t0
                schema_ok = True
                retries = out["retries"]
                val_n = len(out["validation_errors"])
                err = None
            except Exception as e:
                elapsed = time.perf_counter() - t0
                schema_ok = False
                retries = None
                val_n = None
                err = f"{type(e).__name__}: {e}"
            rows.append(
                {
                    "mode": label,
                    "run": i,
                    "schema_ok": schema_ok,
                    "retries": retries,
                    "validation_errors_n": val_n,
                    "elapsed_s": round(elapsed, 2),
                    "error": err,
                }
            )
            print(
                f"{label} run{i}: ok={schema_ok} "
                f"elapsed={elapsed:.2f}s retries={retries} err={err}"
            )

    _batch("unset", set_budget=False)
    _batch(f"set={budget}", set_budget=True)
    # 비교 후 환경 정리 (미설정 기본)
    os.environ.pop("GEMINI_THINKING_BUDGET", None)

    print("\n| mode | run | schema_ok | retries | validation_errors | elapsed_s |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        print(
            f"| {r['mode']} | {r['run']} | {r['schema_ok']} | {r['retries']} | "
            f"{r['validation_errors_n']} | {r['elapsed_s']} |"
        )

    def _stats(mode: str):
        xs = [r for r in rows if r["mode"] == mode]
        ok_n = sum(1 for r in xs if r["schema_ok"])
        avg = sum(r["elapsed_s"] for r in xs) / max(1, len(xs))
        return ok_n, len(xs), avg

    u_ok, u_n, u_avg = _stats("unset")
    s_ok, s_n, s_avg = _stats(f"set={budget}")
    print(
        f"\n요약: unset 통과율 {u_ok}/{u_n} avg={u_avg:.2f}s | "
        f"set={budget} 통과율 {s_ok}/{s_n} avg={s_avg:.2f}s"
    )
    if s_ok < u_ok:
        print("권장: 품질(통과율) 저하 → 기본값은 미설정 유지")
    elif s_avg < u_avg * 0.85 and s_ok >= u_ok:
        print("참고: 설정 시 더 빠름. 그래도 기본은 미설정(품질 우선) 가능")
    else:
        print("권장: 기본값은 미설정 유지 (기존 동작)")
    return 0 if (u_ok == u_n and s_ok == s_n) else 1


def _run_rounds(rounds: int, *, save_json: Path | None = None) -> int:
    """동일 입력으로 N회 실행 후 표 출력. 첫 성공 결과를 save_json에 저장."""
    from core.fx150 import load_resolved_profile

    _, kind, path = load_resolved_profile()
    print(f"profile_kind={kind} path={path.name}")
    rows = []
    first_ok = None
    for i in range(1, rounds + 1):
        t0 = time.perf_counter()
        try:
            out = run_once(quiet=True)
            elapsed = time.perf_counter() - t0
            row = {
                "run": i,
                "schema_ok": True,
                "retries": out["retries"],
                "attempts": out["attempts"],
                "elapsed_s": round(elapsed, 2),
                "error": None,
            }
            if first_ok is None:
                first_ok = out
            print(
                f"RUN {i}: OK schema_ok=True retries={out['retries']} "
                f"elapsed={elapsed:.2f}s"
            )
        except Exception as e:
            elapsed = time.perf_counter() - t0
            row = {
                "run": i,
                "schema_ok": False,
                "retries": None,
                "attempts": None,
                "elapsed_s": round(elapsed, 2),
                "error": f"{type(e).__name__}: {e}",
            }
            err_s = f"{type(e).__name__}: {e}".encode("ascii", "replace").decode("ascii")
            print(f"RUN {i}: FAIL elapsed={elapsed:.2f}s err={err_s}")
        rows.append(row)

    print("\n| run | schema_ok | retries | elapsed_s |")
    print("|---|---|---|---|")
    for r in rows:
        print(
            f"| {r['run']} | {r['schema_ok']} | {r['retries']} | {r['elapsed_s']} |"
        )

    if save_json is not None and first_ok is not None:
        save_json.parent.mkdir(parents=True, exist_ok=True)
        save_json.write_text(
            json.dumps(first_ok["result"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\nsaved first OK result -> {save_json}")

    ok_n = sum(1 for r in rows if r["schema_ok"])
    return 0 if ok_n == rounds else 1


def main() -> int:
    import argparse

    # 실행 직전에 다시 로드 (키 미출력)
    load_dotenv(ROOT / ".env", override=True)

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--thinking-compare",
        action="store_true",
        help="GEMINI_THINKING_BUDGET 미설정/설정 소요시간·통과율 비교",
    )
    parser.add_argument(
        "--thinking-budget",
        default="0",
        help="비교 시 설정할 budget (기본 0=thinking off)",
    )
    parser.add_argument(
        "--rounds",
        type=int,
        default=1,
        help="동일 입력 반복 횟수 (1이면 상세 1회, >1이면 quiet 표)",
    )
    parser.add_argument(
        "--save-json",
        type=Path,
        default=None,
        help="첫 성공 ToneResult JSON 저장 경로 (--rounds>1 또는 단독)",
    )
    args = parser.parse_args()

    print("ToneLens smoke_test")
    print(f"GEMINI_API_KEY set: {_api_key_set()}")
    print(f"GEMINI_MODEL: {os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')}")
    if not _api_key_set():
        print("ERROR: GEMINI_API_KEY가 .env에 없습니다.", file=sys.stderr)
        return 2

    if args.thinking_compare:
        return _run_thinking_compare(budget=args.thinking_budget, rounds=args.rounds)

    if args.rounds > 1:
        save = args.save_json or (ROOT / "eval" / "_category_only_live.json")
        return _run_rounds(args.rounds, save_json=save)

    try:
        out = run_once(quiet=False)
        if args.save_json is not None:
            args.save_json.parent.mkdir(parents=True, exist_ok=True)
            args.save_json.write_text(
                json.dumps(out["result"], ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print("\n[SMOKE] OK")
        return 0
    except Exception as e:
        print("\n[SMOKE] FAILED", file=sys.stderr)
        print("--- 오류 메시지 전문 ---", file=sys.stderr)
        traceback.print_exc()
        category = _classify_error(e)
        print(f"\n원인 분류: {category}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
