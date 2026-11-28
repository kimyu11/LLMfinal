# ToneLens 프로젝트 개요 (발표 정합본)

## 한 줄 정의

곡과 구간을 입력하면 Flamma FX150 멀티 이펙터의 모듈 구조에 맞춘 **톤 가이드**(모듈 ON/OFF, 이펙트 계열, 0~10 상대값, 근거)를 알려주는 AI 톤 메이킹 어시스턴트.

표현 주의: 실제 이펙트명·값 범위 미확인 → **프리셋 자동 생성이 아니라 톤 가이드**.

## 시스템 경로 (LLM 최소)

| 경로 | 조건 | LLM |
|------|------|-----|
| ① DB/규칙 | 곡 DB 섹션 적중 | **0회**. `db_map` + `explain` 템플릿 + RAG 청크 |
| ② 로컬 LLM | DB 미적중 + `LLM_BACKEND=local` | Phi-3가 **ToneIntent만**, 체인은 `none_rules` |
| ③ none 규칙 | DB 미적중 + `LLM_BACKEND=none`(기본) | Intent·체인 모두 키워드 규칙 |
| ④ Gemini | `LLM_BACKEND=gemini` (기본 꺼짐) | 비교 실험용 |

원칙: **LLM은 판단, 코드는 검증** (모듈 Enum, 허용 카테고리, 정렬, 값 범위, amp_input → Amp/Cab OFF).

## 수업 기술 매핑

| 챕터 | 적용 |
|------|------|
| 6 프롬프트 | CoT·few-shot Intent, JSON 제약, Pydantic + 재시도 |
| 7 체인·메모리 | LCEL; 후속 수정은 **1차 규칙 파서** (`followup.py`). LCEL ConversationBuffer 메모리는 미도입 |
| 8 RAG | BM25 + 다국어 임베딩(FAISS) 하이브리드, 리랭크 옵션 |
| 9 멀티모달 | 후순위 (화면 사진 없음) |

## 상태 스냅샷

- Phase 0~3 + offline 스택(1~6) + DISABLE_DENSE·local Intent: 완료. **pytest 71 passed**.
- FX150 프로파일: `category_only` (실데이터 미확보).
- Gemini: 스키마 수정 후 일부 성공 → 무료 한도 소진. category_only 실응답 미검증.
- 후속 수정·구간 탭·트레이스·`llm_calls` UI: 구현됨.
- 로컬 Phi-3: `LLM_BACKEND=local` + `LOCAL_MODEL_PATH`(GGUF). Intent만.

## 한계 (발표에서 숨기지 않음)

- 0~10 상대값, 실기 환산은 사용자.
- songs.json `verified=false` 임시 데이터.
- confidence는 휴리스틱.
- Recall@3은 소규모·초안 정답 — 일반화 금지.
- Gemini 한도·로컬 모델 속도는 측정 중.

## 발표용 한 줄

공개 사양으로 확인되지 않은 값은 코드로 막고, LLM이 없어도 동작하는 결정론적 경로 위에 검색·로컬 LLM을 선택적으로 얹은 FX150 톤 가이드 서비스.
