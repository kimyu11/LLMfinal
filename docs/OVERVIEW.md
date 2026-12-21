# ToneLens 프로젝트 개요 (발표 정합본)

## 한 줄 정의

곡·구간 또는 음원을 입력하면 Flamma FX150 멀티 이펙터의 모듈 구조에 맞춘
**톤 가이드**(모듈 ON/OFF, 검증된 이펙트명, 가능한 경우 상대값, 근거)를 알려주는
AI 톤 메이킹 어시스턴트.

표현 주의: 실제 파라미터명·값 범위는 기기와 1:1이 아님 → **프리셋 자동 생성이 아니라 톤 가이드**.

## 시스템 경로 (LLM 최소)

| 경로 | 조건 | LLM |
|------|------|-----|
| ① DB/규칙 | 곡 DB 섹션 적중 | **0회**. `db_map` + `explain` 템플릿 + RAG 청크 |
| ② 로컬 LLM | DB 미적중 + `LLM_BACKEND=local` | Phi-3가 **ToneIntent만**, 체인은 `none_rules` |
| ③ none 규칙 | DB 미적중 + `LLM_BACKEND=none`(기본) | Intent·체인 모두 키워드 규칙 |
| ④ Gemini | `LLM_BACKEND=gemini` (기본 꺼짐) | 비교 실험용 |
| ⑤ 음원 분석 | Gemini 키 + 업로드 음원 | 멀티모달 `AudioToneAnalysis` 1회 후 코드 맵핑 |

원칙: **LLM은 판단, 코드는 검증** (모듈 Enum, 이펙트·파라미터 화이트리스트,
1~100 범위, 정렬, amp_input → Amp/Cab OFF).

## 수업 기술 매핑

| 챕터 | 적용 |
|------|------|
| 6 프롬프트 | CoT·few-shot Intent, JSON 제약, Pydantic + 재시도 |
| 7 체인·메모리 | LCEL; 후속 수정은 **1차 규칙 파서** (`followup.py`). LCEL ConversationBuffer 메모리는 미도입 |
| 8 RAG | BM25 + 다국어 임베딩(FAISS) 하이브리드, 리랭크 옵션 |
| 9 멀티모달 | Gemini 음원 분석 → 구조화 `AudioToneAnalysis` |

## 상태 스냅샷

- 자동 테스트: **96 passed** (`python -m pytest -q`, 2026-12-12).
- 홈·새 곡(제목/음원)·마이페이지 흐름 구현.
- FX150 프로파일: `guide_params` (매뉴얼 Effect List 이펙트명 + 1~100 상대 가이드).
- 곡 DB: 60곡, 사용자 요청으로 임의 생성 후 `verified=true`.
- Gemini: 음원 구조화 분석 및 최대 2회 재시도 구현. 실제 호출은 키·한도 필요.
- ToneForge 기반 로컬 DSP 측정과 gfx-classifier 기반 실험적 드라이브 근거 구현.
- 후속 수정·트레이스·`llm_calls` UI 구현. 전체 구간 비교 탭은 미구현.
- 로컬 Phi-3: `LLM_BACKEND=local` + `LOCAL_MODEL_PATH`(GGUF). Intent만.

## 한계 (발표에서 숨기지 않음)

- 기본 `guide_params`의 파라미터명은 ToneLens 상대 가이드이며, 기기 화면 표기·절대 범위와 1:1이 아니다.
- 검증된 프로파일을 사용할 때만 1~100 상대값을 실기 범위로 환산.
- songs.json 60곡은 임의 생성이며, `verified=true`는 원곡 청취 검수가 아니다.
- confidence는 휴리스틱.
- Recall@3은 소규모·초안 정답 — 일반화 금지.
- Gemini 한도·로컬 모델 속도는 측정 중.

## 발표용 한 줄

공개 사양으로 확인되지 않은 값은 코드로 막고, LLM이 없어도 동작하는 결정론적 경로 위에 검색·로컬 LLM을 선택적으로 얹은 FX150 톤 가이드 서비스.
