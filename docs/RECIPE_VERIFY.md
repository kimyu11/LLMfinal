# 곡 레시피 검수 (`data/songs.json`)

시연 곡 2~3곡은 **기타를 치는 팀원이 원곡 톤을 들어본 뒤**에만 `verified=true`로 올린다.
코드/에이전트가 임의로 `verified=true`를 넣지 않는다.

## 검수 절차

1. `data/songs.json`에서 대상 곡·구간을 연다.
2. 구간별 `tone_intent`(genre, gain_level, ambience, …)가 연주감과 맞는지 표시.
3. `ideal_chain` 모듈 순서·상대값(0~10)이 합주실에서 쓸 만한지 표시.
4. 앱에서 `LLM_BACKEND=none`으로 해당 곡을 생성해 모듈 ON/OFF·params를 눈으로 확인.
5. 통과 시에만 해당 곡 객체에 `"verified": true`를 설정하고 `_note`에 검수자·날짜를 남긴다.

## 체크 항목 (곡당)

| 항목 | OK? |
|------|-----|
| 곡명·아티스트 표기 | |
| intro/verse/chorus/solo 레시피 존재 | |
| gain_level이 구간 대비 타당 | |
| Overdrive/Amp 상대값이 과하지 않음 | |
| amp_input 시연 시 Amp/Cab OFF 안내 이해 | |
| 팀원 실연주 또는 레퍼런스 대조 | |

## 관련 도구

- 프로파일(이펙트 목록) 검수: `tools/profile_checklist.py`
- 곡 레시피는 본 문서 + 수동 JSON 편집.
