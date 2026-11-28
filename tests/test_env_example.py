"""보안: .env.example에 실제 API 키가 없어야 한다."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_env_example_gemini_api_key_empty():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    found = False
    for line in text.splitlines():
        if line.strip().startswith("#"):
            continue
        if line.startswith("GEMINI_API_KEY="):
            found = True
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            assert value == "", f".env.example의 GEMINI_API_KEY가 비어 있어야 합니다 (len={len(value)})"
    assert found, ".env.example에 GEMINI_API_KEY= 줄이 필요합니다"
