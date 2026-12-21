# ToneLens Tasks

## Phase 0: 스캐폴딩
- [x] 폴더 구조 및 빈 파일 생성
- [x] requirements.txt / .gitignore / .env.example
- [x] docs/TASKS.md, docs/PRD.md, README.md
- [x] data/fx150.json 빈 템플릿 (`_status: TODO`)
- [x] data/songs.json, data/knowledge/

## Phase 1: 스키마와 코어 로직
- [x] schemas.py (Pydantic v2, Enum, confidence 0~1)
- [x] core/rules.py — sort_modules, enforce_connection
- [x] core/fx150.py — load_profile, validate_effect, normalize_to_real
- [x] tests/ (정렬, 연결 규칙, 범위 변환 경계값, 미등록 이펙트 거부)
- [x] pytest 통과

## Phase 2: 모드 A 최소 동작
- [x] Phase 1 보완 (ProfileMissingError, finalize, cache_resource)
- [x] data/fx150.dev.json + FX150_PROFILE 폴백
- [x] ToneIntent / params_real / SongRecipe 스키마
- [x] songs.json 60곡 (사용자 요청으로 임의 생성, verified=true)
- [x] core/llm.py 구조화 출력 + 의존성 주입
- [x] intent → map → 검증 파이프라인 (LCEL, 최대 2회 재시도)
- [x] Streamlit 결과 카드 (app.py) + st.cache_data
- [x] prompts/intent.md, prompts/map_fx150.md
- [x] 모킹 파이프라인 pytest

## Phase 3: 하이브리드 RAG + 기술 트레이스
- [x] songs 아티스트 불일치 warning (3-0)
- [x] data/knowledge/ effects_ko.md, usage_ko.md
- [x] BM25 + FAISS 하이브리드 (RRF) + 모드 선택
- [x] 리랭킹 on/off (RERANK, 실패 시 건너뜀)
- [x] pipeline/retrieve.py, corpus.py
- [x] map 프롬프트에 [K번호] 주입 + reason 근거 표기
- [x] source/confidence + PipelineTrace
- [x] Streamlit [결과]/[기술 트레이스] 탭
- [x] 가짜 임베더 pytest
- [x] eval queries.json + run_retrieval_eval.py (3-B 초안)

## Phase 4: 구간 탭 UI · 메모리 · 캐싱
- [x] 4-D 응답 시간·데모 안정화 (병렬 구간, timings, thinking_budget, disk cache, prewarm)
- [ ] 구간(intro/verse/chorus/solo) 탭 UI (단일+전체 생성은 4-D에서 제공)
- [x] LLM_BACKEND=none 기본 + DB 경로 LLM 0회 매핑 + 템플릿 explain
- [x] none 키워드 규칙·후속 수정 파서 + usage attempts/success/fail UI
- [x] DISABLE_DENSE + 시연/보안/레시피 검수 문서
- [x] LLM_BACKEND=local (ToneIntent만, 체인=none_rules)
- [ ] 대화 메모리 후속 수정 (최근 k턴) — 규칙 파서 1차 완료
- [ ] Streamlit Cloud 배포 (로컬 녹화 이후)
- [x] 디스크 캐시 `data/demo_cache/` + 캐시 배지
- [x] pytest 추가 (demo_cache, thinking budget)

## Phase 5 (선택)
- [ ] FX150 화면 사진 판독 (pipeline/screen_read.py)
- [ ] 웹 검색 에이전트 (곡 검색)
- [ ] pytest 추가
