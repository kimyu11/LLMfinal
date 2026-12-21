"""후속 수정 파서 (LLM_BACKEND=none 규칙). '더 밝게' 등 → ToneResult 파라미터 조정."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Tuple

from schemas import ModuleConfig, ModuleName, ToneResult

_PARAM_DELTA = 10.0
_PARAM_MIN = 1.0
_PARAM_MAX = 100.0


@dataclass
class FollowupAction:
    kind: str
    detail: str
    applied: bool = False


def _clamp(v: float) -> float:
    return max(_PARAM_MIN, min(_PARAM_MAX, float(v)))


def _bump_params(
    mod: ModuleConfig,
    names: Tuple[str, ...],
    delta: float,
) -> bool:
    if not mod.params:
        return False
    changed = False
    lower_map = {k.lower(): k for k in mod.params}
    for want in names:
        key = lower_map.get(want.lower())
        if key is None:
            continue
        mod.params[key] = _clamp(mod.params[key] + delta)
        changed = True
    return changed


def _find_modules(result: ToneResult, *names: ModuleName) -> List[ModuleConfig]:
    return [m for m in result.modules if m.module in names]


def parse_followup(text: str) -> List[FollowupAction]:
    """자연어 한 줄을 액션 목록으로 분해 (매칭 실패 시 빈 리스트)."""
    t = (text or "").strip().lower()
    if not t:
        return []

    actions: List[FollowupAction] = []

    rules: List[Tuple[str, FollowupAction]] = [
        (r"더\s*밝|밝게|브라이트|treble\s*up|bright", FollowupAction("brighter", "고음↑")),
        (r"더\s*어둡|어둡게|다크|dark|덜\s*밝", FollowupAction("darker", "고음↓")),
        (
            r"게인\s*(올|높|키)|드라이브\s*(올|높)|더\s*더러|더\s*헤비|gain\s*up",
            FollowupAction("gain_up", "게인↑"),
        ),
        (
            r"게인\s*(내|낮|줄)|드라이브\s*(내|낮)|덜\s*더러|clean\s*up|gain\s*down",
            FollowupAction("gain_down", "게인↓"),
        ),
        (
            r"리버브\s*(더|올|높|키)|공간감\s*(더|올)|reverb\s*up",
            FollowupAction("reverb_up", "리버브↑"),
        ),
        (
            r"리버브\s*(줄|낮|덜|꺼)|공간감\s*(줄|덜)|dry|reverb\s*down",
            FollowupAction("reverb_down", "리버브↓"),
        ),
        (
            r"딜레이\s*(더|올|높)|delay\s*up",
            FollowupAction("delay_up", "딜레이↑"),
        ),
        (
            r"딜레이\s*(줄|낮|덜|꺼)|delay\s*down",
            FollowupAction("delay_down", "딜레이↓"),
        ),
        (r"노이즈\s*(줄|잡|켜)|nr\s*on", FollowupAction("nr_on", "NR 강화")),
        (r"베이스\s*(더|올|높)|저음\s*(더|올)|bass\s*up", FollowupAction("bass_up", "베이스↑")),
        (r"베이스\s*(줄|낮|덜)|저음\s*(줄|덜)|bass\s*down", FollowupAction("bass_down", "베이스↓")),
    ]

    for pat, action in rules:
        if re.search(pat, t, flags=re.IGNORECASE):
            actions.append(FollowupAction(kind=action.kind, detail=action.detail))

    return actions


def apply_followup(result: ToneResult, text: str) -> Tuple[ToneResult, List[FollowupAction]]:
    """ToneResult 복사본에 후속 수정을 적용. LLM 미사용."""
    actions = parse_followup(text)
    out = result.model_copy(deep=True)
    if not actions:
        return out, []

    for action in actions:
        applied = False
        if action.kind == "brighter":
            for m in _find_modules(out, ModuleName.EQ, ModuleName.Overdrive, ModuleName.Amp):
                applied |= _bump_params(m, ("treble", "tone", "presence"), _PARAM_DELTA)
        elif action.kind == "darker":
            for m in _find_modules(out, ModuleName.EQ, ModuleName.Overdrive, ModuleName.Amp):
                applied |= _bump_params(m, ("treble", "tone", "presence"), -_PARAM_DELTA)
        elif action.kind == "gain_up":
            for m in _find_modules(out, ModuleName.Overdrive, ModuleName.Amp):
                applied |= _bump_params(m, ("gain", "drive"), _PARAM_DELTA)
                if m.effect_name and not m.enabled:
                    m.enabled = True
                    applied = True
        elif action.kind == "gain_down":
            for m in _find_modules(out, ModuleName.Overdrive, ModuleName.Amp):
                applied |= _bump_params(m, ("gain", "drive"), -_PARAM_DELTA)
        elif action.kind == "reverb_up":
            for m in _find_modules(out, ModuleName.Reverb):
                m.enabled = True
                applied |= _bump_params(m, ("mix", "decay"), _PARAM_DELTA) or True
        elif action.kind == "reverb_down":
            for m in _find_modules(out, ModuleName.Reverb):
                applied |= _bump_params(m, ("mix", "decay"), -_PARAM_DELTA)
        elif action.kind == "delay_up":
            for m in _find_modules(out, ModuleName.Delay):
                m.enabled = True
                applied |= _bump_params(m, ("mix", "feedback"), _PARAM_DELTA) or True
        elif action.kind == "delay_down":
            for m in _find_modules(out, ModuleName.Delay):
                applied |= _bump_params(m, ("mix", "feedback"), -_PARAM_DELTA)
        elif action.kind == "nr_on":
            for m in _find_modules(out, ModuleName.NR):
                m.enabled = True
                applied |= _bump_params(m, ("threshold",), 5.0) or True
        elif action.kind == "bass_up":
            for m in _find_modules(out, ModuleName.EQ, ModuleName.Amp):
                applied |= _bump_params(m, ("bass",), _PARAM_DELTA)
        elif action.kind == "bass_down":
            for m in _find_modules(out, ModuleName.EQ, ModuleName.Amp):
                applied |= _bump_params(m, ("bass",), -_PARAM_DELTA)

        action.applied = applied
        if applied:
            note = f"후속수정({action.detail})"
            if note not in out.warnings:
                out.warnings.append(note)

    details = [a.detail for a in actions if a.applied]
    if details:
        out.overall_tip = (out.overall_tip + " | " if out.overall_tip else "") + (
            "적용: " + ", ".join(details)
        )

    return out, actions
