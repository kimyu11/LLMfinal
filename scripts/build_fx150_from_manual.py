"""FX150 영문 매뉴얼 Effect List → data/fx150.json.

이펙트명은 매뉴얼 p.56–68에서 확인한다.
파라미터명은 Flamma가 공개하지 않아, ToneLens 1~100 상대 가이드 표로 채운다.
실기 화면 표기·절대 범위(min/max)는 비워 둔다.
출처: FX150_Manual_EN_V01_2023.06.21.pdf Effect List.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "fx150.json"
NOTES = ROOT / "data" / "fx150_notes.md"

# 매뉴얼 Effect List에서 확인한 이름만. EMPTY IR 슬롯 제외.
EFFECTS: dict[str, list[str]] = {
    "FX": [
        "CS COMP",
        "JR COMP",
        "AUTO WAH",
        "95 CRY",
        "535 CRY",
        "TALK AH",
        "TALK OH",
        "DYNAMIC WAH",
    ],
    "Overdrive": [
        "SMOOTH BOOST",
        "CLEAN BOOST",
        "DARK RAT",
        "GOLD BOX",
        "RIOTER",
        "SCREAMER 808",
        "TUBE OD",
        "ML ZONE",
        "ML MASTER",
        "TIGHT GAIN",
        "TIGHT METAL",
        "VX SILVERY",
        "DIRECT OD",
        "OBSESSIVE OD",
        "UK SHREDDER",
        "FULL DS",
        "RED 500",
        "JIMMY DRIVE",
        "BEEBEE PREAMP",
        "BEEBEE PLUS",
        "ROUND FUZZ",
        "SILVERY FUZZ",
    ],
    "Amp": [
        "US 65 DR",
        "US 65 TR",
        "59 BASSGUY",
        "GALAXY 50 CL",
        "GALAXY 50 OD A",
        "GALAXY 50 OD B",
        "UK COMBO CL",
        "UK COMBO OD",
        "BRIT J45 CL",
        "BRIT J45 DS",
        "BRIT J800",
        "BRIT J900 CL",
        "BRIT J900 DS",
        "BRIT J410 CL",
        "BRIT J410 DS",
        "BRIT PLEXI",
        "BRIT M9004 CL",
        "BRIT M9004 CR",
        "BRIT M9004 DS",
        "FRYMAN 50 CL",
        "FRYMAN 50 CR",
        "FRYMAN 50 DS",
        "FRYMAN 100 CL",
        "FRYMAN 100 OD",
        "FRYMAN 100 DS",
        "ARCHEAN 100 CL",
        "ARCHEAN 100 DS",
        "CITRUS 100 CL",
        "CITRUS 100 DS",
        "CUSTOM 100 CL",
        "CUSTOM 100 DS",
        "US CLASSIC CL",
        "US CLASSIC DS",
        "5153 GREEN",
        "5153 BLUE",
        "5153 RED",
        "SOLO 100 DS A",
        "SOLO 100 DS B",
        "CALI TEXAS CL",
        "CALI TEXAS OD",
        "CALI REC CL",
        "CALI REC DS",
        "CALI V CR",
        "CALI V DS",
        "SHIVANI CL",
        "SHIVANI OD",
        "ECSTATIC GREEN",
        "ECSTATIC BLUE",
        "ECSTATIC RED",
        "HERBART CH 2",
        "HERBART CH 3",
        "DIZZY V4 CL",
        "DIZZY V4 CR",
        "DIZZY V4 DS",
        "SEVERE DS A",
        "SEVERE DS B",
        "POWER DS A",
        "POWER DS B",
    ],
    "Cab": [
        "65 DR 112",
        "65 TR 112",
        "BASSGUY 410",
        "GALAXY 112",
        "COMBO 212",
        "1936 212",
        "1960 412 A",
        "1960 412 B",
        "FRYMAN 112",
        "FRYMAN 412",
        "ARCHEAN 212",
        "ARCHEAN 412",
        "CITRUS 112",
        "CITRUS 212",
        "CITRUS 412",
        "CUSTOM 412",
        "US CLASSIC 212",
        "5153 412 A",
        "5153 412 B",
        "SOLO 412",
        "CALI TEXAS 212",
        "CALI REC 412 A",
        "CALI REC 412 B",
        "CALI V 412",
        "BOGNAR 412 A",
        "BOGNAR 412 B",
        "DIZZY 412 A",
        "DIZZY 412 B",
        "SEVERE 412",
        "POWER 412",
    ],
    "FX_Loop": [],
    "NR": ["SUPPRESSOR", "REDUCER", "GATE"],
    "EQ": ["6 BAND EQ 1", "6 BAND EQ 2", "6 BAND EQ 3", "4 BAND CUSTOM"],
    "Mod": [
        "70S CHORUS",
        "TRI CHORUS",
        "ANA FLANGER",
        "JET FLANGER",
        "70S PHASER",
        "STEP PHASER",
        "HI-CUT PHASER",
        "PITCH VIBRATO",
        "VIBE ROTARY",
        "TREMOLO",
        "STAMMER",
        "DETUNE",
        "RING",
        "LOFI",
        "SLOW GEAR",
        "BAND-PASS",
        "LOW-CUT",
        "HI-CUT",
        "PITCH MONO",
        "PITCH POLY",
    ],
    "Delay": [
        "ANALOG",
        "REAL",
        "TAPE",
        "DIGITAL",
        "PINGPONG",
        "MOD",
        "REVERSE",
        "DYNAMIC",
        "DUAL",
    ],
    "Reverb": ["SPRING", "ROOM", "HALL", "CHURCH", "PLATE", "CAVE", "MOD"],
}

REL = {"scale": "1-100 relative"}


def _rel(*names: str) -> dict:
    return {name: dict(REL) for name in names}


# ToneLens 1~100 상대 가이드. 기기 화면 표기가 아니다.
MODULE_PARAMS: dict[str, dict] = {
    "Overdrive": _rel("Gain", "Tone", "Level"),
    "Amp": _rel("Gain", "Bass", "Mid", "Treble", "Master"),
    "Cab": _rel("Level"),
    "NR": _rel("Threshold", "Decay"),
    "Delay": _rel("Time", "Feedback", "Mix"),
    "Reverb": _rel("Decay", "Mix"),
}

FX_PARAMS: dict[str, dict] = {
    "CS COMP": _rel("Threshold", "Ratio", "Level"),
    "JR COMP": _rel("Threshold", "Ratio", "Level"),
    "AUTO WAH": _rel("Frequency", "Mix"),
    "95 CRY": _rel("Frequency", "Mix"),
    "535 CRY": _rel("Frequency", "Mix"),
    "TALK AH": _rel("Sensitivity", "Mix"),
    "TALK OH": _rel("Sensitivity", "Mix"),
    "DYNAMIC WAH": _rel("Sensitivity", "Mix"),
}

EQ_PARAMS: dict[str, dict] = {
    "6 BAND EQ 1": _rel("Band 1", "Band 2", "Band 3", "Band 4", "Band 5", "Band 6"),
    "6 BAND EQ 2": _rel("Band 1", "Band 2", "Band 3", "Band 4", "Band 5", "Band 6"),
    "6 BAND EQ 3": _rel("Band 1", "Band 2", "Band 3", "Band 4", "Band 5", "Band 6"),
    "4 BAND CUSTOM": _rel("Band 1", "Band 2", "Band 3", "Band 4"),
}

MOD_PARAMS: dict[str, dict] = {
    "70S CHORUS": _rel("Rate", "Depth", "Mix"),
    "TRI CHORUS": _rel("Rate", "Depth", "Mix"),
    "ANA FLANGER": _rel("Rate", "Depth", "Mix"),
    "JET FLANGER": _rel("Rate", "Depth", "Mix"),
    "70S PHASER": _rel("Rate", "Depth", "Mix"),
    "STEP PHASER": _rel("Rate", "Depth", "Mix"),
    "HI-CUT PHASER": _rel("Rate", "Depth", "Mix"),
    "PITCH VIBRATO": _rel("Rate", "Depth", "Mix"),
    "VIBE ROTARY": _rel("Rate", "Depth", "Mix"),
    "TREMOLO": _rel("Rate", "Depth", "Mix"),
    "STAMMER": _rel("Rate", "Depth", "Mix"),
    "DETUNE": _rel("Pitch", "Mix"),
    "RING": _rel("Frequency", "Mix"),
    "LOFI": _rel("Rate", "Mix"),
    "SLOW GEAR": _rel("Attack", "Level"),
    "BAND-PASS": _rel("Frequency", "Mix"),
    "LOW-CUT": _rel("Frequency", "Mix"),
    "HI-CUT": _rel("Frequency", "Mix"),
    "PITCH MONO": _rel("Pitch", "Mix"),
    "PITCH POLY": _rel("Pitch", "Mix"),
}


def params_for(module: str, effect_name: str) -> dict:
    if module == "FX":
        return FX_PARAMS[effect_name]
    if module == "EQ":
        return EQ_PARAMS[effect_name]
    if module == "Mod":
        return MOD_PARAMS[effect_name]
    return MODULE_PARAMS.get(module, {})


def build() -> dict:
    profile: dict = {
        "_status": "guide_params",
        "_note": (
            "이펙트명은 FX150_Manual_EN_V01_2023.06.21.pdf Effect List(p.56-68)에서 확인. "
            "파라미터명은 Flamma 공개 자료에 없어 ToneLens 1~100 상대 가이드로 작성. "
            "min/max 절대값은 비움. CAB EMPTY(31-80) IR 슬롯은 제외."
        ),
        "_source": "FX150_Manual_EN_V01_2023.06.21.pdf",
        "_param_note": (
            "1=약, 100=강. 기기 화면 이름·범위와 1:1이 아니며 귀로 맞춘다."
        ),
    }
    for mod, names in EFFECTS.items():
        effects = {name: params_for(mod, name) for name in names}
        profile[mod] = {"effects": effects}
    return profile


def update_notes(profile: dict) -> None:
    lines = [
        "# FX150 프로파일 메모 (매뉴얼 Effect List + 상대 파라미터 가이드)",
        "",
        "이펙트명: 매뉴얼 p.56–68에서 확인.",
        "파라미터명: Flamma 공개 표가 없어 ToneLens 1~100 상대 가이드.",
        "min/max 절대값: 매뉴얼에 없음. 실기 화면과 1:1이 아님.",
        "",
    ]
    for mod, names in EFFECTS.items():
        lines.append(f"## {mod}")
        if not names:
            lines.append("(이펙트 없음 / user-placed)")
        else:
            for n in names:
                plist = ", ".join(profile[mod]["effects"][n].keys())
                lines.append(f"- {n} — {plist} (1~100)")
        lines.append("")
    NOTES.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    profile = build()
    counts = {
        m: len(profile[m]["effects"])
        for m in EFFECTS
    }
    total = sum(counts.values())
    OUT.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    update_notes(profile)
    # 매뉴얼 사본 (있으면)
    src = Path(
        r"c:\Users\user\.cursor\projects\c-Users-user-Desktop-LLM\attachments"
        r"\33496b3f-c5e6-473a-be24-9c0636f32d60\FX150_Manual_EN_V01_2023.06.21.pdf"
    )
    dest_dir = ROOT / "data" / "manuals"
    if src.is_file():
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest_dir / src.name)
    print(json.dumps({"out": str(OUT), "counts": counts, "total": total}, ensure_ascii=False))


if __name__ == "__main__":
    main()
