"""톤 가이드 렌더링 (공통)."""

from __future__ import annotations

import html
import json
from typing import List, Optional, Tuple

import streamlit as st

from core.demo_cache import QUOTA_OFFLINE_BANNER
from core.rules import finalize
from pipeline.followup import apply_followup
from pipeline.map_fx150 import apply_params_real
from schemas import (
    GfxClassification,
    ModuleName,
    PipelineTrace,
    ReferenceMetrics,
    ToneResult,
)
from ui.resolve import get_profile_bundle

SECTION_LABEL = {
    "intro": "인트로",
    "verse": "버스",
    "chorus": "후렴",
    "solo": "솔로",
}

MODULE_KO = {
    "FX": "FX",
    "Overdrive": "오버드라이브",
    "Amp": "앰프",
    "Cab": "캐비넷",
    "FX_Loop": "FX 루프",
    "NR": "노이즈 게이트",
    "EQ": "EQ",
    "Mod": "모듈레이션",
    "Delay": "딜레이",
    "Reverb": "리버브",
}

PICKUP_KO = {
    "humbucker": "험버커",
    "single_coil": "싱글코일",
}
CONNECTION_KO = {
    "amp_input": "앰프 입력 (Amp·Cab OFF)",
    "direct": "다이렉트 (Amp·Cab 사용)",
}
SOURCE_KO = {
    "db": "곡 레시피",
    "rag": "검색 보조",
    "llm": "AI 추천",
    "audio": "음원 분석",
}

PATH_SOURCE_KO = {
    "demo": "곡 레시피",
    "title": "제목·가수 추정",
    "audio": "음원 분석",
    "db": "곡 레시피",
}

FOLLOWUP_CHIPS = ["더 밝게", "게인 올려", "리버브 더", "딜레이 줄여"]

CSS = """
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css');
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&display=swap');

html, body, [class*="css"]  {
  font-family: "Pretendard", "Apple SD Gothic Neo", "Malgun Gothic", sans-serif;
}

#MainMenu, footer, header { visibility: hidden; height: 0; }
div[data-testid="stToolbar"] { display: none; }
[data-testid="stHeader"], [data-testid="stDecoration"] { display: none !important; }
section[data-testid="stSidebar"] { display: none; }
[data-testid="stSidebarNav"], nav[data-testid="stSidebarNav"] { display: none !important; }

.stApp {
  background:
    radial-gradient(1200px 520px at 12% -8%, rgba(240,180,41,0.16), transparent 55%),
    radial-gradient(900px 480px at 100% 0%, rgba(86,110,168,0.14), transparent 50%),
    #0B0D12;
}

.block-container {
  padding-top: 1.6rem !important;
  padding-bottom: 3.4rem !important;
  max-width: 860px;
}

.hero {
  border: 1px solid rgba(255,255,255,0.06);
  background: linear-gradient(180deg, rgba(28,33,45,0.92), rgba(16,18,26,0.96));
  border-radius: 24px;
  padding: 1.35rem 1.4rem 1.2rem;
  margin-bottom: 1rem;
  box-shadow: 0 18px 50px rgba(0,0,0,0.28);
}
.brand-row {
  display: flex; align-items: center; gap: 0.65rem; margin-bottom: 0.9rem;
}
.mark {
  width: 2rem; height: 2rem; border-radius: 10px;
  display: inline-flex; align-items: center; justify-content: center;
  background: linear-gradient(180deg, #F3C453, #D89A1C);
  color: #16120A; font-weight: 800; font-size: 0.78rem; letter-spacing: 0.04em;
}
.brand {
  font-size: 0.78rem;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  color: #F0B429;
  font-weight: 700;
  margin: 0;
}
.headline {
  font-size: 2.05rem;
  font-weight: 800;
  line-height: 1.18;
  letter-spacing: -0.04em;
  margin: 0 0 0.55rem 0;
  color: #F6F3EC;
}
.sub {
  color: #A7B0C0;
  font-size: 1rem;
  margin: 0;
  line-height: 1.55;
}

.nav-spacer { height: 0.35rem; }

.steps {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.65rem;
  margin: 0 0 1.05rem 0;
}
.step-card {
  border-radius: 16px;
  padding: 0.85rem 0.9rem;
  background: rgba(22,26,36,0.88);
  border: 1px solid #2A3140;
}
.step-card b {
  display: block;
  color: #F0B429;
  font-size: 0.72rem;
  letter-spacing: 0.08em;
  margin-bottom: 0.28rem;
}
.step-card span {
  color: #E8EDF5;
  font-size: 0.88rem;
  line-height: 1.4;
}

.how {
  border-radius: 16px;
  padding: 0.9rem 1rem;
  background: rgba(240,180,41,0.08);
  border: 1px solid rgba(240,180,41,0.22);
  color: #E8D5A8;
  font-size: 0.92rem;
  line-height: 1.5;
  margin: 0.3rem 0 0.9rem 0;
}
.how b { color: #F5D08A; }

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  margin-top: 0.85rem;
  padding: 0.28rem 0.7rem;
  border-radius: 999px;
  background: #171C26;
  border: 1px solid #2C3444;
  color: #B7C0CE;
  font-size: 0.78rem;
}

.panel {
  border: 1px solid #2A3140;
  background: rgba(20,24,33,0.92);
  border-radius: 18px;
  padding: 0.95rem 1rem 0.35rem;
  margin: 0.45rem 0 0.85rem 0;
}

.chain {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
  align-items: center;
  margin: 0.55rem 0 1rem 0;
}
.chip {
  display: inline-flex;
  flex-direction: column;
  gap: 0.12rem;
  padding: 0.48rem 0.75rem;
  border-radius: 14px;
  background: #1B212C;
  border: 1px solid #333C4C;
  color: #E8EAED;
  font-size: 0.78rem;
  font-weight: 600;
  max-width: 148px;
}
.chip.on { background: rgba(240,180,41,0.12); border-color: rgba(240,180,41,0.38); color: #F5D08A; }
.chip .m { font-size: 0.7rem; opacity: 0.82; }
.chip .e { font-size: 0.8rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.arrow { color: #5B6475; font-size: 0.85rem; }

.mod {
  border: 1px solid #2A3140;
  border-radius: 16px;
  padding: 0.95rem 1.05rem;
  margin: 0.5rem 0;
  background: linear-gradient(180deg, #171C27, #131720);
}
.mod.off { opacity: 0.46; }
.mod-h {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 0.5rem;
  margin-bottom: 0.2rem;
}
.mod-name { font-weight: 750; font-size: 1.05rem; color: #F3F4F6; }
.mod-state { font-size: 0.72rem; font-weight: 700; letter-spacing: 0.08em; }
.mod-state.on { color: #F0B429; }
.mod-state.off { color: #6B7280; }
.mod-fx { color: #9AA3B2; font-size: 0.88rem; margin-bottom: 0.35rem; }
.scale-hint { color: #6B7280; font-size: 0.72rem; margin-bottom: 0.4rem; }
.bars { display: grid; gap: 0.28rem; }
.bar-row { display: grid; grid-template-columns: 72px 1fr 28px; gap: 0.45rem; align-items: center; }
.bar-lab { color: #8B93A7; font-size: 0.75rem; font-family: "JetBrains Mono", monospace; }
.bar-track { height: 7px; background: #2A3140; border-radius: 99px; overflow: hidden; }
.bar-fill { height: 100%; background: linear-gradient(90deg, #C4892A, #F0B429); border-radius: 99px; }
.bar-val { color: #CBD5E1; font-size: 0.75rem; font-family: "JetBrains Mono", monospace; text-align: right; }
.reason { margin-top: 0.45rem; color: #7C869A; font-size: 0.8rem; line-height: 1.35; }

.meta {
  display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0.15rem 0 0.75rem 0;
}
.tag {
  font-size: 0.75rem; font-weight: 600;
  padding: 0.24rem 0.65rem; border-radius: 999px;
  background: #1B212C; color: #B8C0CC; border: 1px solid #333C4C;
}
.tag.hot { background: rgba(240,180,41,0.12); color: #F5D08A; border-color: rgba(240,180,41,0.34); }

.summary-box {
  border-radius: 18px;
  padding: 1.05rem 1.1rem;
  background: linear-gradient(135deg, #1C2230 0%, #141821 100%);
  border: 1px solid #2C3444;
  margin: 0.2rem 0 0.85rem 0;
}
.summary-box .s { font-size: 1.08rem; font-weight: 700; color: #F6F3EC; margin-bottom: 0.4rem; }
.summary-box .t { color: #A7B0C0; font-size: 0.92rem; line-height: 1.5; }

.result-head {
  display: flex; justify-content: space-between; gap: 0.8rem; align-items: flex-end;
  margin: 0.2rem 0 0.55rem 0;
}
.result-head h3 {
  margin: 0; color: #F6F3EC; font-size: 1.28rem; letter-spacing: -0.03em;
}
.result-head p { margin: 0.18rem 0 0; color: #9AA3B2; font-size: 0.88rem; }

.step-label {
  font-size: 0.76rem;
  font-weight: 800;
  letter-spacing: 0.08em;
  color: #F0B429;
  margin: 1rem 0 0.4rem 0;
}

div.stButton > button {
  border-radius: 14px !important;
  min-height: 2.7rem;
  font-weight: 700 !important;
  border: 1px solid #323B4C !important;
  background: #171C26 !important;
  color: #E8EDF5 !important;
}
div.stButton > button[kind="primary"] {
  background: linear-gradient(180deg, #F3C453, #D89A1C) !important;
  color: #16120A !important;
  border: none !important;
  box-shadow: 0 8px 20px rgba(216,154,28,0.22);
}
div.stButton > button:hover { transform: translateY(-1px); }

[data-testid="stTextInput"] input,
[data-testid="stSelectbox"] > div,
[data-testid="stFileUploader"] section {
  border-radius: 12px !important;
}
[data-testid="stTabs"] button {
  font-weight: 700 !important;
}
div[data-testid="stExpander"] {
  border: 1px solid #2A3140 !important;
  border-radius: 14px !important;
  background: rgba(20,24,33,0.7);
}
[data-testid="stMetric"] {
  background: #171C26;
  border: 1px solid #2C3444;
  border-radius: 14px;
  padding: 0.55rem 0.7rem;
}
hr { border-color: #2A3140 !important; }

@media (max-width: 720px) {
  .headline { font-size: 1.7rem; }
  .steps { grid-template-columns: 1fr; }
  .block-container { padding-top: 1rem !important; }
}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def render_hero(
    *,
    kicker: str = "ToneLens",
    headline: str,
    subtitle: str = "",
    mark: str = "TL",
) -> None:
    sub = (
        f'<p class="sub">{html.escape(subtitle)}</p>' if subtitle else ""
    )
    st.markdown(
        f"""
        <div class="hero">
          <div class="brand-row">
            <span class="mark">{html.escape(mark)}</span>
            <span class="brand">{html.escape(kicker)}</span>
          </div>
          <p class="headline">{headline}</p>
          {sub}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _friendly_reason(raw: Optional[str]) -> str:
    if not raw:
        return ""
    text = raw
    replacements = [
        ("곡 DB ideal_chain (LLM 0회)", "곡 레시피 기준"),
        ("곡 DB ideal_chain", "곡 레시피 기준"),
        ("amp_input: 목록 포함·OFF (DB 경로)", "앰프 입력이라 꺼 둔 상태"),
        ("user-placed", "장비에서 직접 배치"),
        ("none-backend 키워드 규칙 (LLM 미사용)", "분석 결과 기준 자동 맵핑"),
        ("LLM 0회", ""),
        ("LLM 미사용", "자동 변환"),
    ]
    for a, b in replacements:
        text = text.replace(a, b)
    return " ".join(text.split()).strip()


def _bar(name: str, value: float, *, scale_max: float = 100.0, unit: str = "") -> str:
    vmax = scale_max if scale_max > 0 else 100.0
    pct = max(0.0, min(100.0, (float(value) / vmax) * 100.0))
    safe_name = html.escape(str(name))
    safe_unit = html.escape(str(unit))
    shown = f"{float(value):.0f}{safe_unit}"
    return (
        f'<div class="bar-row"><div class="bar-lab">{safe_name}</div>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{pct:.0f}%"></div></div>'
        f'<div class="bar-val">{shown}</div></div>'
    )


def _param_meta(module: str, effect_name: str, param: str) -> Tuple[float, str]:
    try:
        from core.fx150 import get_profile

        effect = (
            (get_profile().get(module) or {}).get("effects") or {}
        ).get(effect_name) or {}
        pdef = effect.get(param) if isinstance(effect, dict) else None
        if isinstance(pdef, dict) and pdef.get("max") is not None:
            unit = str(pdef.get("unit") or "")
            return float(pdef["max"]), unit
    except Exception:
        pass
    return 100.0, ""


def render_chain(result: ToneResult) -> None:
    parts: List[str] = ['<div class="chain">']
    first = True
    for m in result.modules:
        if m.module == ModuleName.FX_Loop or not m.enabled:
            continue
        if not first:
            parts.append('<span class="arrow">→</span>')
        first = False
        ko = MODULE_KO.get(m.module.value, m.module.value)
        fx = m.effect_name or ""
        short = fx if len(fx) <= 14 else fx[:13] + "…"
        parts.append(
            f'<span class="chip on"><span class="m">{html.escape(ko)}</span>'
            f'<span class="e">{html.escape(short or "—")}</span></span>'
        )
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def render_modules(
    result: ToneResult, *, category_mode: bool, relative_scale: bool
) -> None:
    for mod in result.modules:
        if mod.module == ModuleName.FX_Loop:
            st.markdown(
                f"""
                <div class="mod {'off' if not mod.enabled else ''}">
                  <div class="mod-h">
                    <div class="mod-name">FX 루프</div>
                    <div class="mod-state {'on' if mod.enabled else 'off'}">
                      {'ON' if mod.enabled else 'OFF'}
                    </div>
                  </div>
                  <div class="mod-fx">장비에서 직접 배치하세요</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            continue

        ko = MODULE_KO.get(mod.module.value, mod.module.value)
        title = mod.effect_name or ko
        if category_mode and mod.effect_name:
            title = f"{mod.effect_name} 계열"
        subtitle = f"{ko} · {'ON' if mod.enabled else 'OFF'}"
        title = html.escape(title)
        subtitle = html.escape(subtitle)

        use_real = bool(mod.params_real) and not category_mode and not relative_scale
        if use_real:
            bars = ""
            for k, v in mod.params_real.items():
                scale_max, unit = _param_meta(
                    mod.module.value, mod.effect_name or "", k
                )
                bars += _bar(k, float(v), scale_max=scale_max, unit=unit)
            scale_hint = ""
        else:
            bars = "".join(
                _bar(k, v, scale_max=100.0, unit="") for k, v in (mod.params or {}).items()
            )
            scale_hint = (
                '<div class="scale-hint">약 ←————————→ 강 &nbsp;(1~100 상대)</div>'
                if mod.params
                else ""
            )

        reason = html.escape(_friendly_reason(mod.reason))
        st.markdown(
            f"""
            <div class="mod {'off' if not mod.enabled else ''}">
              <div class="mod-h">
                <div class="mod-name">{title}</div>
                <div class="mod-state {'on' if mod.enabled else 'off'}">
                  {'ON' if mod.enabled else 'OFF'}
                </div>
              </div>
              <div class="mod-fx">{subtitle}</div>
              {scale_hint}
              <div class="bars">{bars}</div>
              <div class="reason">{reason}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_guide(
    payload: dict,
    *,
    state_key: str = "payload",
    show_followup: bool = True,
    key_prefix: str = "g",
    show_off_modules: bool = False,
) -> None:
    from ui.pedal import render_pedal_handoff

    result = ToneResult.model_validate(payload["result"])
    try:
        _, live_kind, _ = get_profile_bundle()
    except Exception:
        live_kind = "guide_params"
    kind = (
        payload.get("profile_kind")
        or (payload.get("cache_meta") or {}).get("profile_kind")
        or result.profile_kind
        or live_kind
    )
    relative = kind in ("category_only", "names_only", "guide_params")

    if payload.get("quota_fallback"):
        st.warning(QUOTA_OFFLINE_BANNER)

    path_src = payload.get("source") or (
        result.source.value if result.source else "llm"
    )
    friendly_source = PATH_SOURCE_KO.get(
        path_src, SOURCE_KO.get(path_src, path_src)
    )
    tags = [f'<span class="tag hot">{html.escape(str(friendly_source))}</span>']
    if kind == "names_only":
        tags.append('<span class="tag">매뉴얼 이펙트명 검증</span>')
    elif kind == "guide_params":
        tags.append('<span class="tag">1~100 상대 가이드</span>')
    st.markdown(f'<div class="meta">{"".join(tags)}</div>', unsafe_allow_html=True)

    summary_html = html.escape(result.tone_summary or "").replace("\n", "<br/>")
    tip_html = html.escape(result.overall_tip or "").replace("\n", "<br/>")
    st.markdown(
        f"""
        <div class="summary-box">
          <div class="s">{summary_html}</div>
          <div class="t">{tip_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # B: 장비 치트시트를 모듈 카드보다 위에
    render_pedal_handoff(
        result,
        song=str(payload.get("song") or result.song),
        artist=str(payload.get("artist") or ""),
        section=str(payload.get("section") or result.section.value),
        key_prefix=key_prefix,
    )

    st.markdown('<div class="step-label">신호 체인 (ON만)</div>', unsafe_allow_html=True)
    render_chain(result)

    st.markdown('<div class="step-label">모듈 상세</div>', unsafe_allow_html=True)
    if kind == "names_only":
        st.caption(
            "매뉴얼에서 파라미터 이름·범위를 확인할 수 없어 "
            "효과명과 ON/OFF만 표시합니다."
        )
    elif kind == "guide_params":
        st.caption(
            "숫자는 ToneLens 1~100 상대 가이드입니다. "
            "기기 화면 이름·절대 범위와 1:1이 아니니, 비슷한 노브를 맞춘 뒤 귀로 조정하세요."
        )
    else:
        st.caption("숫자는 1~100 상대값입니다. 장비에서 비슷하게 맞춘 뒤 귀로 조정하세요.")

    # OFF 모듈은 기본 숨김
    slim = result.model_copy(deep=True)
    if not show_off_modules:
        slim.modules = [
            m
            for m in slim.modules
            if m.enabled or m.module == ModuleName.FX_Loop
        ]
    render_modules(
        slim,
        category_mode=(kind == "category_only"),
        relative_scale=relative,
    )

    if show_followup:
        st.markdown(
            '<div class="step-label">마음에 안 들면 바로 수정</div>',
            unsafe_allow_html=True,
        )
        chip_cols = st.columns(len(FOLLOWUP_CHIPS))
        picked = None
        for i, chip in enumerate(FOLLOWUP_CHIPS):
            if chip_cols[i].button(chip, key=f"{key_prefix}_chip_{i}"):
                picked = chip

        text = st.text_input(
            "수정 문장",
            value=picked or "",
            label_visibility="collapsed",
            placeholder="예: 더 밝게 / 게인 올려 / 리버브 더 …",
            key=f"{key_prefix}_tw",
        )
        if st.button("적용하기", key=f"{key_prefix}_apply", type="primary") or picked:
            query = picked or text
            if query.strip():
                edited, actions = apply_followup(result, query)
                if not actions:
                    st.warning("알아들은 수정이 없어요. 위 버튼을 눌러 보세요.")
                else:
                    edited = apply_params_real(finalize(edited))
                    payload["result"] = edited.model_dump(mode="json")
                    st.session_state[state_key] = payload
                    applied = [a.detail for a in actions if a.applied]
                    st.success(
                        "적용했어요: " + (" · ".join(applied) if applied else "반영됨")
                    )
                    st.rerun()

    with st.expander("자세히 · 기술 정보", expanded=False):
        llm_calls = payload.get("llm_calls")
        if llm_calls is None and payload.get("trace"):
            llm_calls = (payload.get("trace") or {}).get("llm_calls")
        st.caption(
            f"source={path_src} · conf={result.confidence:.2f} · "
            f"llm_calls={llm_calls if llm_calls is not None else '-'} · profile={kind}"
        )
        if payload.get("audio_summary"):
            st.caption(f"분석 요약: {payload['audio_summary']}")
        if payload.get("reference_metrics"):
            try:
                metrics = ReferenceMetrics.model_validate(
                    payload["reference_metrics"]
                )
                st.caption(
                    "로컬 DSP · "
                    f"centroid {metrics.spectral_centroid_hz:.0f}Hz · "
                    f"rolloff95 {metrics.rolloff95_hz:.0f}Hz · "
                    f"slope {metrics.slope_db_per_oct:.1f}dB/oct"
                )
            except Exception:
                pass
        if payload.get("gfx_classification"):
            try:
                gfx = GfxClassification.model_validate(
                    payload["gfx_classification"]
                )
                top = " · ".join(
                    f"{score.label} {score.confidence:.0%}"
                    for score in gfx.top
                )
                st.caption(f"GFX CNN 실험 근거 · {top}")
            except Exception:
                pass
        for warning in payload.get("local_warnings") or []:
            st.caption(f"로컬 분석 제한: {warning}")
        hits = []
        if payload.get("trace"):
            try:
                hits = PipelineTrace.model_validate(payload["trace"]).hits
            except Exception:
                hits = []
        if hits:
            for i, h in enumerate(hits[:3], start=1):
                snip = " ".join((h.text or "").split())[:120]
                st.markdown(f"**[K{i}]** `{h.source}` — {snip}")
        with st.expander("JSON"):
            st.code(
                json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2),
                language="json",
            )
