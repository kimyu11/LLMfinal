# 로컬 시연 체크리스트 (녹화 예비본)

전제: `LLM_BACKEND=none`, 가능하면 `DISABLE_DENSE=1` (느린 PC·배포 대비).

```bash
copy .env.example .env   # 키 없어도 none이면 DB/규칙 경로 동작
# .env: LLM_BACKEND=none, DISABLE_DENSE=1
streamlit run app.py
```

## 녹화 플로우 (3~5분)

1. 사이드바에 `LLM_BACKEND=none`, usage 카운터 표시 확인.
2. 시연 곡 예: `Smells Like Teen Spirit` / Nirvana → **톤 가이드 생성**.
3. 결과 탭: source=`db`, **llm_calls=0**, category/offline 배지·톤 가이드 문구.
4. **전체 구간 생성** → intro/verse/chorus/solo 탭.
5. **후속 수정** 탭에 `더 밝게` 입력 → 파라미터 변화 확인 (규칙 파서, LLM 아님).
6. 기술 트레이스: intent / retrieve / map 타이밍, `llm_calls=0`.
7. (선택) 캐시된 곡으로 한도 폴백 UI 문구만 설명 — 실 Gemini 호출은 하지 않음.

## Cloud 배포 (녹화 후 여유 시)

- `DISABLE_DENSE=1`, `LLM_BACKEND=none`, secrets에 키를 넣지 않아도 데모 가능.
- 임베딩 다운로드·한도 리스크가 있어 **로컬 녹화를 1순위로 확보**한다.
