# 보안 · API 키

## 필수

- `.env` / `.streamlit/secrets.toml`은 **커밋하지 않는다** (`.gitignore`에 포함).
- `GEMINI_API_KEY`가 채팅·스크린샷·로그에 노출됐다면 **즉시 Google AI Studio에서 키를 폐기하고 재발급**한 뒤 `.env`만 갱신한다.
- 재발급 전·후에 `git ls-files`에 `.env`가 없는지 확인한다.

```bash
git ls-files | findstr /i "\.env"
# (출력 없음이어야 함)
```

## 체크 기록 (로컬)

- [x] `.gitignore`에 `.env`, `data/usage.json`, `*.gguf` 포함
- [x] 첫 커밋에 `.env` 미포함 (`git ls-files` 확인)
- [ ] **사용자**: Google AI Studio에서 기존 키 폐기·재발급 후 `.env`의 `GEMINI_API_KEY`만 교체
- [ ] **사용자**: `gh auth login` 후 GitHub 원격 생성·푸시

```bash
gh auth login
gh repo create ToneLens --private --source=. --remote=origin --push
```

## usage.json

`data/usage.json`은 로컬 집계용이며 gitignore 대상이다. 호출 횟수만 담고 키는 넣지 않는다.
