"""데모 캐시 프리워밍: 곡 목록 × 4구간을 data/demo_cache/에 저장.

기본: LLM 호출 결과만 저장 (generated_by=llm).
오프라인(songs.json 레시피 변환): --offline 플래그 시에만 (generated_by=offline_recipe).

사용 예:
  python scripts/prewarm.py "Smells Like Teen Spirit|Nirvana"
  python scripts/prewarm.py --offline "Smells Like Teen Spirit|Nirvana"
"""

from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from core.demo_cache import (  # noqa: E402
    build_cache_meta,
    gemini_model_name,
    load_cached,
    make_cache_key,
    migrate_cache_dir,
    profile_content_hash,
    save_cached,
)
from core.fx150 import get_profile, load_profile, load_resolved_profile  # noqa: E402
from core.llm import QuotaExceededError  # noqa: E402
from core.rules import finalize  # noqa: E402
from core.songs import find_recipe_match, load_songs  # noqa: E402
from pipeline.corpus import build_corpus  # noqa: E402
from pipeline.map_fx150 import apply_params_real, run_pipeline  # noqa: E402
from pipeline.retrieve import build_index  # noqa: E402
from schemas import (  # noqa: E402
    Connection,
    ModuleConfig,
    ModuleName,
    Pickup,
    PipelineTrace,
    Section,
    Source,
    StepTimings,
    Substitution,
    ToneResult,
)

SECTIONS = [s.value for s in Section]

_MODULE_MAP = {
    "NR": ModuleName.NR,
    "FX": ModuleName.FX,
    "Overdrive": ModuleName.Overdrive,
    "Amp": ModuleName.Amp,
    "Cab": ModuleName.Cab,
    "EQ": ModuleName.EQ,
    "Mod": ModuleName.Mod,
    "Delay": ModuleName.Delay,
    "Reverb": ModuleName.Reverb,
}


def _parse_song_spec(spec: str) -> tuple[str, str]:
    if "|" not in spec:
        raise ValueError(f"형식은 '곡명|아티스트' 입니다: {spec!r}")
    song, artist = spec.split("|", 1)
    song, artist = song.strip(), artist.strip()
    if not song or not artist:
        raise ValueError(f"곡명·아티스트가 비어 있습니다: {spec!r}")
    return song, artist


def _build_llm_payload(
    *,
    song: str,
    artist: str,
    section: str,
    pickup: str,
    connection: str,
    retrieval_mode: str,
    profile_path: Path,
    songs,
    index,
) -> dict:
    load_profile(profile_path)
    match = find_recipe_match(songs, song, artist)
    out = run_pipeline(
        song=song,
        artist=artist,
        section=section,
        pickup=pickup,
        connection=connection,
        recipe=match.recipe,
        match=match,
        songs=songs,
        index=index,
        retrieval_mode=retrieval_mode,
    )
    result: ToneResult = out["result"]
    intent = out["intent"]
    trace: PipelineTrace = out["trace"]
    return {
        "result": result.model_dump(mode="json"),
        "intent": intent.model_dump(mode="json"),
        "trace": trace.model_dump(mode="json"),
        "recipe_hit": match.recipe is not None,
        "match_kind": match.match_kind,
        "index_warnings": list(index.warnings),
        "embed_load_seconds": index.embed_load_seconds,
        "dense_ok": index.dense_ok,
    }


def _build_offline_payload(
    *,
    song: str,
    artist: str,
    section: str,
    pickup: str,
    connection: str,
    profile_path: Path,
    songs,
) -> dict:
    load_profile(profile_path)
    match = find_recipe_match(songs, song, artist)
    recipe = match.recipe
    if recipe is None:
        raise ValueError(f"songs.json에 레시피가 없습니다: {song} / {artist}")
    sec = Section(section)
    sec_recipe = recipe.sections.get(section)
    if sec_recipe is None:
        raise ValueError(f"구간에 레시피가 없습니다: {song} / {section}")

    modules = []
    profile = get_profile()
    for step in sec_recipe.ideal_chain:
        mname = _MODULE_MAP.get(step.type)
        if not mname:
            continue
        effects = (profile.get(mname.value) or {}).get("effects") or {}
        effect_name = next(iter(effects.keys()), None) if effects else None
        modules.append(
            ModuleConfig(
                module=mname,
                enabled=True,
                effect_name=effect_name,
                params={k: float(v) for k, v in (step.params or {}).items()},
                substitution=Substitution.exact if effect_name else Substitution.none,
                reason=f"offline_recipe from songs.json ({section})",
            )
        )
    modules.append(
        ModuleConfig(
            module=ModuleName.FX_Loop,
            enabled=False,
            substitution=Substitution.none,
            reason="user-placed",
        )
    )
    result = ToneResult(
        song=song,
        section=sec,
        pickup=Pickup(pickup),
        connection=Connection(connection),
        tone_summary=f"{song} {section} (offline_recipe)",
        source=Source.db,
        confidence=0.85,
        modules=modules,
        warnings=[],
        overall_tip="오프라인 변환 결과 (LLM 미사용)",
    )
    result = apply_params_real(result)
    result = finalize(result)
    intent = sec_recipe.tone_intent
    trace = PipelineTrace(
        intent=intent,
        query=f"{song} {section} offline_recipe",
        retrieval_mode="offline",
        hits=[],
        attempts=1,
        validation_errors=[],
        fallback_modules=[],
        warnings=list(result.warnings),
        timings=StepTimings(
            intent_seconds=0.0,
            retrieve_seconds=0.0,
            map_seconds=0.0,
            total_seconds=0.0,
        ),
    )
    return {
        "result": result.model_dump(mode="json"),
        "intent": intent.model_dump(mode="json"),
        "trace": trace.model_dump(mode="json"),
        "recipe_hit": True,
        "match_kind": match.match_kind,
        "index_warnings": [],
        "embed_load_seconds": 0.0,
        "dense_ok": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="ToneLens demo_cache prewarm")
    parser.add_argument(
        "songs",
        nargs="+",
        help="'곡명|아티스트' 형식 (공백 포함 시 따옴표)",
    )
    parser.add_argument("--pickup", default="humbucker")
    parser.add_argument("--connection", default="amp_input")
    parser.add_argument("--retrieval-mode", default="hybrid")
    parser.add_argument(
        "--force",
        action="store_true",
        help="캐시가 있어도 다시 생성",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="병렬 워커 수 (기본 4)",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="LLM 없이 songs.json 레시피로 변환 저장 (generated_by=offline_recipe)",
    )
    args = parser.parse_args()

    if not args.offline and not os.getenv("GEMINI_API_KEY", "").strip():
        print("ERROR: GEMINI_API_KEY가 .env에 없습니다. (또는 --offline 사용)", file=sys.stderr)
        return 2

    specs = [_parse_song_spec(s) for s in args.songs]
    profile, p_kind, profile_path = load_resolved_profile()
    load_profile(profile_path)
    migrate_cache_dir(default_profile_kind=p_kind)  # type: ignore[arg-type]
    _, songs = load_songs()
    p_hash = profile_content_hash(profile_path)
    model = gemini_model_name()

    index = None
    if not args.offline:
        chunks = build_corpus(
            profile=profile,
            is_dev_profile=(p_kind == "dev"),
            profile_path=profile_path,
        )
        index = build_index(chunks)

    jobs = []
    for song, artist in specs:
        for section in SECTIONS:
            key = make_cache_key(
                song=song,
                artist=artist,
                section=section,
                pickup=args.pickup,
                connection=args.connection,
                profile_hash=p_hash,
                model=model,
                profile_kind=p_kind,
            )
            if not args.force and load_cached(key) is not None:
                print(f"SKIP cache hit: {song} / {section}")
                continue
            jobs.append((song, artist, section, key))

    if not jobs:
        print("할 작업 없음 (모두 캐시 적중). --force 로 재생성 가능.")
        return 0

    mode = "offline_recipe" if args.offline else "llm"
    print(f"prewarm {len(jobs)} jobs mode={mode} workers={args.workers}")
    ok = 0
    fail = 0

    def _job(item):
        song, artist, section, key = item
        if args.offline:
            payload = _build_offline_payload(
                song=song,
                artist=artist,
                section=section,
                pickup=args.pickup,
                connection=args.connection,
                profile_path=profile_path,
                songs=songs,
            )
            generated_by = "offline_recipe"
        else:
            payload = _build_llm_payload(
                song=song,
                artist=artist,
                section=section,
                pickup=args.pickup,
                connection=args.connection,
                retrieval_mode=args.retrieval_mode,
                profile_path=profile_path,
                songs=songs,
                index=index,
            )
            generated_by = "llm"
        path = save_cached(
            key,
            payload=payload,
            meta=build_cache_meta(
                song=song,
                artist=artist,
                section=section,
                pickup=args.pickup,
                connection=args.connection,
                profile_hash=p_hash,
                model=model,
                generated_by=generated_by,  # type: ignore[arg-type]
                profile_kind=p_kind,
                retrieval_mode=("offline" if args.offline else args.retrieval_mode),
            ),
        )
        return song, section, path

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(_job, j) for j in jobs]
        for fut in as_completed(futs):
            try:
                song, section, path = fut.result()
                ok += 1
                print(f"OK {song} / {section} -> {path.name}")
            except QuotaExceededError as e:
                fail += 1
                print(f"FAIL quota: {e}", file=sys.stderr)
            except Exception as e:
                fail += 1
                print(f"FAIL: {type(e).__name__}: {e}", file=sys.stderr)

    print(f"done ok={ok} fail={fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
