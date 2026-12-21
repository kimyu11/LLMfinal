# ToneLens

곡·구간·픽업·연결 방식을 입력하면 Flamma FX150용 **톤 가이드**를 제안하는
AI 톤 메이킹 어시스턴트입니다. 기본 `guide_params` 프로파일은 매뉴얼에서 확인한
이펙트명과 ToneLens 1~100 상대 가이드를 안내하며, 기기에 바로 넣는 프리셋이 아닙니다.

발표용 요약: [docs/OVERVIEW.md](docs/OVERVIEW.md) · 시연: [docs/DEMO_CHECKLIST.md](docs/DEMO_CHECKLIST.md) ·
키 보안: [docs/SECURITY.md](docs/SECURITY.md) · 곡 검수: [docs/RECIPE_VERIFY.md](docs/RECIPE_VERIFY.md)

## 빠른 시작

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# 기본 LLM_BACKEND=none → 제목·가수 경로는 API 없이 가능
# 음원 톤메이킹: LLM_BACKEND=gemini + GEMINI_API_KEY
pytest
streamlit run app.py
```

환경변수:
- `LLM_BACKEND` — 기본 `none` (제목·가수). `local`=ToneIntent만, `gemini`=전체 LLM 경로
- `LOCAL_MODEL_PATH` — `local`일 때 GGUF 경로 (Phi-3 등). `pip install llama-cpp-python`
- `DISABLE_DENSE` — `1`이면 밀집 임베딩 생략(BM25만). 시연·Cloud 권장
- `GEMINI_API_KEY` — `gemini`일 때만 필요
- `GEMINI_MODEL` — 기본 `gemini-2.5-flash`
- `GEMINI_THINKING_BUDGET` — 선택. **기본은 미설정**
- `FX150_PROFILE` — 기본 `data/fx150.json` (비어 있으면 category → dev 폴백)

데모 캐시:
- `data/demo_cache/` — 커밋 대상. `python scripts/prewarm.py "곡|아티스트"`
- 캐시 키 = 곡/아티스트/구간/픽업/연결 + 프로파일 해시 + 모델명 + profile_kind + 캐시 스키마

## 시연 (녹화 우선)

1. `.env`에 `LLM_BACKEND=none`, `DISABLE_DENSE=1`
2. [docs/DEMO_CHECKLIST.md](docs/DEMO_CHECKLIST.md) 순서대로 3~5분 녹화
3. DB 곡에서 트레이스 **llm_calls=0**, 후속 수정 `더 밝게` 확인

## 가정

1. **`data/fx150.json`은 guide_params**(매뉴얼 Effect List + 1~100 상대 가이드). effects가 비면 **category → dev** 순으로 폴백한다.
2. **`sort_modules`는 FX_Loop를 제외**하고, **`finalize`가 FX_Loop를 목록 끝에 부착**한 뒤 `enforce_connection`을 적용한다.
3. **`normalize_to_real`은 min/max null이면 `ProfileMissingError`**를 발생시킨다. 파이프라인이 잡아 `params_real=None` + warning 처리한다.
4. **`load_profile` 후 모듈 전역 상태**에 프로파일을 보관한다. 앱은 `st.cache_resource`로 경로를 한 번 resolve하고, 실행 시 `load_profile`로 상태를 맞춘다.
5. **선형 변환**: `min + ((v-1)/99)*(max-min)` (1→min, 100→max).
6. **confidence**: DB `0.85` / RAG `0.50+0.30*min(1, best_rrf/RRF_REF)` / LLM `0.45`.
7. **source**: DB 적중=`db`, 검색 히트 사용=`rag`, 그 외=`llm`.
8. **검증 재시도**: 맵핑 실패 시 최대 2회 재시도(총 3회). 소진 시 해당 모듈 `substitution=none` 폴백.
9. **songs.json은 사용자 요청으로 60곡을 임의 생성**했고, 요청에 따라 전부 `verified=true`로 표시했다. 원곡을 듣고 검수한 결과가 아니다.
10. **아티스트 불일치 시** 곡명만 매칭하고 warnings에 안내를 넣는다.
11. **BM25 토크나이저**: 공백 토큰 + 문자 bigram (형태소 분석기 없음).
12. **dev fx150 프로파일은 RAG 색인에서 제외**. 실데이터(effects 있음, DEV 아님)만 색인.
13. 런타임이 Python 3.11이 아닐 수 있다(개발 환경에 따름).
14. **`GEMINI_THINKING_BUDGET` 기본은 미설정**(동적 thinking).
15. **데모 캐시**는 API 키를 저장하지 않는다. 입력한 곡명·가수명은 캐시에 저장될 수 있다.
16. **전체 구간 병렬 생성**은 사용자 UI가 아니라 `scripts/prewarm.py`의 캐시 사전 생성 기능이다.
17. **프로파일 우선순위**: verified > guide_params/names_only(fx150.json) > category_only > dev.
18. **category_only**는 1~100 상대 가이드만 표시하고 `params_real` 변환을 하지 않는다.
19. **guide_params**: 매뉴얼 Effect List 이펙트명은 확정. 파라미터명은 Flamma 공개 표가 없어 ToneLens 1~100 상대 가이드로 작성했다. min/max 절대값은 비우며 `params_real` 변환을 하지 않는다. 기기 화면 이름·범위와 1:1이 아니다.
19b. **예전 0~10 저장본**은 마이페이지에서 값이 모두 10 이하면 1~100으로 올려 표시한다.
20. **DB 경로 이펙트 선택**: `gain_level` 힌트로 프로파일에 실제 존재하는 이름만 고른다. 파라미터는 스키마에 등록된 이름만 채운다.
21. **`LLM_BACKEND` 기본은 `none`**. 곡 DB 섹션 적중 시 intent·map LLM 0회.
22. **usage.json**은 날짜별 `attempts` / `success` / `fail` / `fail_429`.
23. **한도 초과 폴백** UI는 `한도 초과로 오프라인 결과를 표시 중` + offline 배지.
24. **후속 수정**은 규칙 파서(`pipeline/followup.py`). LCEL 대화 메모리는 미도입.
25. **`LLM_BACKEND=local`**: ToneIntent만 로컬(GGUF/llama-cpp), 체인 맵핑은 `none_rules`.
26. **`DISABLE_DENSE=1`**: 밀집 인덱스 생략, BM25만.
27. **채팅/로그에 키가 노출되면** Google AI Studio에서 폐기·재발급 후 `.env`만 갱신 ([docs/SECURITY.md](docs/SECURITY.md)).
28. **홈 UI**: 새 곡 톤메이킹 / 마이페이지. 제목·가수 또는 음원으로 생성.
29. **음원 분석**은 Gemini 멀티모달. `LLM_BACKEND=none`이어도 API 키가 있으면 음원 경로만 Gemini 호출. 맵핑은 코드(`none_rules`). 가짜 분석으로 채우지 않음.
30. **마이페이지**는 로그인 없는 로컬 `data/my_tones/` JSON. 음원 원본은 저장하지 않음(분석 요약·톤 결과만).
31. 업로드 음원 최대 **15MB**.
32. **장비에 옮기기** 치트시트·코드 박스 복사를 가이드 상단에 둔다. OFF 모듈은 기본 숨김.
33. 같은 곡·가수·구간 저장은 **덮어쓰기**. 마이페이지에서 수정 저장/원래대로/삭제.
34. 제목 경로는 키 없이 동작. 경로별 기대치(제목 추정/음원)를 UI에 표시.

## 오픈소스 음원 분석 연동

- [ToneForge](https://github.com/efesn/toneforge-hermes-plugin)의 로컬 reference
  분석 설계를 어댑트해 스펙트럼 중심·rolloff·기울기·잔향·스테레오 폭을
  ToneIntent 보조 근거로 사용한다. WAV는 추가 프로그램 없이 측정하며, 압축
  음원은 `ffmpeg` 또는 `TONELENS_FFMPEG` 설정이 필요하다.
- [gfx-classifier](https://github.com/mcomunita/gfx-classifier)의 FxNet을 선택적
  실험 근거로 사용한다. 모델 준비:

```bash
python scripts/setup_gfx_classifier.py
```

GFX 모델은 2초 단일 기타 샘플의 13종 드라이브 계열 연구 모델이다. 전체 믹스나
FX150 이펙트·파라미터를 확정하지 않으며, 최종 출력은 기존 FX150 화이트리스트
검증을 그대로 통과한다. 출처와 라이선스는
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 기록했다.

## 스택

Python 3.11+, Streamlit, google-genai (선택), LangChain LCEL,
sentence-transformers + faiss-cpu + rank_bm25, Pydantic v2, pytest.
로컬 LLM(선택): llama-cpp-python + Phi-3 GGUF.
