"""GEMINI_THINKING_BUDGET 파싱 테스트 (네트워크 없음)."""

import pytest

from core.llm import LLMError, _thinking_budget_from_env


def test_thinking_budget_unset(monkeypatch):
    monkeypatch.delenv("GEMINI_THINKING_BUDGET", raising=False)
    assert _thinking_budget_from_env() is None


def test_thinking_budget_empty(monkeypatch):
    monkeypatch.setenv("GEMINI_THINKING_BUDGET", "  ")
    assert _thinking_budget_from_env() is None


def test_thinking_budget_int(monkeypatch):
    monkeypatch.setenv("GEMINI_THINKING_BUDGET", "0")
    assert _thinking_budget_from_env() == 0
    monkeypatch.setenv("GEMINI_THINKING_BUDGET", "1024")
    assert _thinking_budget_from_env() == 1024


def test_thinking_budget_invalid(monkeypatch):
    monkeypatch.setenv("GEMINI_THINKING_BUDGET", "abc")
    with pytest.raises(LLMError):
        _thinking_budget_from_env()
