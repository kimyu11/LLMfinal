# ToneLens PRD

## 한 줄 요약
곡·구간·픽업·연결 방식을 입력하면 Flamma FX150용 톤 가이드(모듈 ON/OFF, 이펙트, 파라미터)를 제안하는 AI 톤 메이킹 어시스턴트.

## 목표 / 비목표
- 목표: 오늘 15시까지 동작하는 최소 제품(모드 A: intent → map → 검증 → UI)
- 목표: 수업 기술(CoT/few-shot, 하이브리드 RAG, LCEL, 검증, 메모리)을 파이프라인에 매핑
- 비목표(1차): 실물 파라미터 완벽 채움, 음성 입력, 프리셋 파일 export

## 사용자 플로우
1. 곡명, 구간, 픽업, 연결 방식 입력
2. Tone Intent 추론 → 지식 검색(옵션) → FX150 매핑 → 코드 검증
3. 모듈별 ON/OFF·이펙트·파라미터·주의사항 확인
4. "더 밝게" 등 후속 수정(규칙 파서 1차; LCEL 메모리는 후속)

## 제약
- `data/fx150.json`이 장비 지식의 단일 진실 공급원 (현재 TODO 빈 템플릿)
- LLM 출력은 `schemas.py` Pydantic v2로 검증, 실패 시 최대 2회 재시도
- API 키는 `.env` / `st.secrets`만 사용
- connection=`amp_input`이면 Amp/Cab은 코드가 OFF 강제

## 성공 기준 (MVP)
- Streamlit에서 곡/구간 입력 → 스키마 준수 **톤 가이드** 카드 표시
- Amp/Cab OFF 규칙·모듈 정렬·값 범위 검증이 코드로 동작
- 기술 트레이스(Phase 3)로 중간 과정·`llm_calls` 확인 가능
- `LLM_BACKEND=none`에서 DB 곡은 LLM 0회, pytest 71+ 통과
- 자세한 개요: [OVERVIEW.md](OVERVIEW.md)
