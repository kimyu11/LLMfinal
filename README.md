# ToneLens

곡·구간·픽업·연결 방식을 입력하면 Flamma FX150용 **톤 가이드**를 제안하는
AI 톤 메이킹 어시스턴트입니다. (category_only 모드에서는 0~10 상대값 가이드이며
기기에 바로 넣는 프리셋이 아닙니다.)

발표용 요약: [docs/OVERVIEW.md](docs/OVERVIEW.md) · 시연: [docs/DEMO_CHECKLIST.md](docs/DEMO_CHECKLIST.md) ·
키 보안: [docs/SECURITY.md](docs/SECURITY.md) · 곡 검수: [docs/RECIPE_VERIFY.md](docs/RECIPE_VERIFY.md)

## 빠른 시작

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# 기본 LLM_BACKEND=none → API 키 없이 DB/규칙 경로로 시연 가능
pytest
streamlit run app.py
```

환경변수:
- `LLM_BACKEND` — 기본 `none` (DB·키워드). `local`=ToneIntent만 로컬 LLM. `gemini`=실호출(기본 꺼짐)
- `LOCAL_MODEL_PATH` — `local`일 때 GGUF 경로 (Phi-3 등). `pip install llama-cpp-python`
- `DISABLE_DENSE` — `1`이면 밀집 임베딩 생략(BM25만). 시연·Cloud 권장
- `GEMINI_API_KEY` — `gemini`일 때만 필요
- `GEMINI_MODEL` — 기본 `gemini-2.5-flash`
- `GEMINI_THINKING_BUDGET` — 선택. **기본은 미설정**
- `FX150_PROFILE` — 기본 `data/fx150.json` (비어 있으면 category → dev 폴백)

데모 캐시:
- `data/demo_cache/` — 커밋 대상. `python scripts/prewarm.py "곡|아티스트"`
- 캐시 키 = 곡/아티스트/구간/픽업/연결 + 프로파일 해시 + 모델명 + profile_kind

## 시연 (녹화 우선)

1. `.env`에 `LLM_BACKEND=none`, `DISABLE_DENSE=1`
2. [docs/DEMO_CHECKLIST.md](docs/DEMO_CHECKLIST.md) 순서대로 3~5분 녹화
3. DB 곡에서 트레이스 **llm_calls=0**, 후속 수정 `더 밝게` 확인

## 가정

1. **`data/fx150.json`은 TODO 빈 템플릿**이다. 앱은 effects가 비면 **category → dev** 순으로 폴백한다.
2. **`sort_modules`는 FX_Loop를 제외**하고, **`finalize`가 FX_Loop를 목록 끝에 부착**한 뒤 `enforce_connection`을 적용한다.
3. **`normalize_to_real`은 min/max null이면 `ProfileMissingError`**를 발생시킨다. 파이프라인이 잡아 `params_real=None` + warning 처리한다.
4. **`load_profile` 후 모듈 전역 상태**에 프로파일을 보관한다. 앱은 `st.cache_resource`로 경로를 한 번 resolve하고, 실행 시 `load_profile`로 상태를 맞춘다.
5. **선형 변환**: `min + (v/10)*(max-min)` (0→min, 10→max).
6. **confidence**: DB `0.85` / RAG `0.50+0.30*min(1, best_rrf/RRF_REF)` / LLM `0.45`.
7. **source**: DB 적중=`db`, 검색 히트 사용=`rag`, 그 외=`llm`.
8. **검증 재시도**: 맵핑 실패 시 최대 2회 재시도(총 3회). 소진 시 해당 모듈 `substitution=none` 폴백.
9. **songs.json 레시피는 verified=false 임시 예시**이다. `verified=true`는 팀 검수 후에만 ([docs/RECIPE_VERIFY.md](docs/RECIPE_VERIFY.md)).
10. **아티스트 불일치 시** 곡명만 매칭하고 warnings에 안내를 넣는다.
11. **BM25 토크나이저**: 공백 토큰 + 문자 bigram (형태소 분석기 없음).
12. **dev fx150 프로파일은 RAG 색인에서 제외**. 실데이터(effects 있음, DEV 아님)만 색인.
13. 런타임이 Python 3.11이 아닐 수 있다(개발 환경에 따름).
14. **`GEMINI_THINKING_BUDGET` 기본은 미설정**(동적 thinking).
15. **데모 캐시**는 API 키·개인정보를 저장하지 않는다.
16. **전체 구간 생성**은 ThreadPoolExecutor(max_workers=4)로 병렬 호출한다.
17. **프로파일 우선순위**: verified > category_only > dev.
18. **category_only**는 `params_real` 변환을 하지 않는다. 값은 0~10 상대 가이드이다.
19. **`LLM_BACKEND` 기본은 `none`**. 곡 DB 섹션 적중 시 intent·map LLM 0회.
20. **usage.json**은 날짜별 `attempts` / `success` / `fail` / `fail_429`.
21. **한도 초과 폴백** UI는 `한도 초과로 오프라인 결과를 표시 중` + offline 배지.
22. **후속 수정**은 규칙 파서(`pipeline/followup.py`). LCEL 대화 메모리는 미도입.
23. **`LLM_BACKEND=local`**: ToneIntent만 로컬(GGUF/llama-cpp), 체인 맵핑은 `none_rules`.
24. **`DISABLE_DENSE=1`**: 밀집 인덱스 생략, BM25만.
25. **채팅/로그에 키가 노출되면** Google AI Studio에서 폐기·재발급 후 `.env`만 갱신 ([docs/SECURITY.md](docs/SECURITY.md)).

## 스택

Python 3.11+, Streamlit, google-genai (선택), LangChain LCEL,
sentence-transformers + faiss-cpu + rank_bm25, Pydantic v2, pytest.
로컬 LLM(선택): llama-cpp-python + Phi-3 GGUF.
