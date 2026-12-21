"""ToneLens 곡 DB 생성기.

사용자 요청으로 60곡 레시피를 임의 생성하고 verified=true로 표시한다.
원곡을 듣고 검수한 결과가 아니다. 값은 1~100 상대 가이드다.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "songs.json"

CATALOG: list[tuple[str, str, str, str]] = [
    ("Smells Like Teen Spirit", "Nirvana", "grunge", "crunch"),
    ("Nothing Else Matters", "Metallica", "metal_ballad", "clean"),
    ("Sultans of Swing", "Dire Straits", "blues_rock", "clean"),
    ("Enter Sandman", "Metallica", "heavy_metal", "high_gain"),
    ("Master of Puppets", "Metallica", "thrash", "high_gain"),
    ("Back in Black", "AC/DC", "hard_rock", "crunch"),
    ("Highway to Hell", "AC/DC", "hard_rock", "crunch"),
    ("Sweet Child O' Mine", "Guns N' Roses", "hard_rock", "crunch"),
    ("Welcome to the Jungle", "Guns N' Roses", "hard_rock", "high_gain"),
    ("Stairway to Heaven", "Led Zeppelin", "classic_rock", "clean"),
    ("Whole Lotta Love", "Led Zeppelin", "hard_rock", "crunch"),
    ("Smoke on the Water", "Deep Purple", "hard_rock", "crunch"),
    ("Iron Man", "Black Sabbath", "heavy_metal", "crunch"),
    ("Paranoid", "Black Sabbath", "heavy_metal", "high_gain"),
    ("Crazy Train", "Ozzy Osbourne", "heavy_metal", "high_gain"),
    ("Purple Haze", "Jimi Hendrix", "psychedelic_rock", "crunch"),
    ("Little Wing", "Jimi Hendrix", "blues_rock", "clean"),
    ("Comfortably Numb", "Pink Floyd", "progressive_rock", "crunch"),
    ("Wish You Were Here", "Pink Floyd", "progressive_rock", "clean"),
    ("Hotel California", "Eagles", "classic_rock", "clean"),
    ("Bohemian Rhapsody", "Queen", "classic_rock", "crunch"),
    ("Under the Bridge", "Red Hot Chili Peppers", "funk_rock", "clean"),
    ("Californication", "Red Hot Chili Peppers", "alt_rock", "crunch"),
    ("Everlong", "Foo Fighters", "alt_rock", "high_gain"),
    ("Learn to Fly", "Foo Fighters", "alt_rock", "crunch"),
    ("Wonderwall", "Oasis", "britpop", "crunch"),
    ("Don't Look Back in Anger", "Oasis", "britpop", "crunch"),
    ("Yellow", "Coldplay", "alt_rock", "clean"),
    ("The Scientist", "Coldplay", "alt_rock", "clean"),
    ("Mr. Brightside", "The Killers", "indie_rock", "crunch"),
    ("Seven Nation Army", "The White Stripes", "garage_rock", "crunch"),
    ("Come As You Are", "Nirvana", "grunge", "crunch"),
    ("Lithium", "Nirvana", "grunge", "crunch"),
    ("Black Hole Sun", "Soundgarden", "grunge", "crunch"),
    ("Alive", "Pearl Jam", "grunge", "crunch"),
    ("Jeremy", "Pearl Jam", "grunge", "crunch"),
    ("Chop Suey!", "System of a Down", "nu_metal", "high_gain"),
    ("Toxicity", "System of a Down", "nu_metal", "high_gain"),
    ("Duality", "Slipknot", "nu_metal", "high_gain"),
    ("The Pretender", "Foo Fighters", "alt_rock", "high_gain"),
    ("Basket Case", "Green Day", "punk", "crunch"),
    ("American Idiot", "Green Day", "punk", "high_gain"),
    ("All the Small Things", "Blink-182", "pop_punk", "crunch"),
    ("In the End", "Linkin Park", "nu_metal", "high_gain"),
    ("Numb", "Linkin Park", "nu_metal", "crunch"),
    ("Faint", "Linkin Park", "nu_metal", "high_gain"),
    ("Breaking the Habit", "Linkin Park", "alt_rock", "crunch"),
    ("Helena", "My Chemical Romance", "emo", "high_gain"),
    ("Welcome to the Black Parade", "My Chemical Romance", "emo", "crunch"),
    ("Sugar, We're Goin Down", "Fall Out Boy", "pop_punk", "crunch"),
    ("I Write Sins Not Tragedies", "Panic! at the Disco", "emo", "crunch"),
    ("Use Somebody", "Kings of Leon", "alt_rock", "crunch"),
    ("Sex on Fire", "Kings of Leon", "alt_rock", "crunch"),
    ("Do I Wanna Know?", "Arctic Monkeys", "indie_rock", "crunch"),
    ("R U Mine?", "Arctic Monkeys", "indie_rock", "high_gain"),
    ("Radioactive", "Imagine Dragons", "alt_rock", "crunch"),
    ("Believer", "Imagine Dragons", "alt_rock", "crunch"),
    ("Hysteria", "Muse", "alt_rock", "crunch"),
    ("Knights of Cydonia", "Muse", "alt_rock", "high_gain"),
    ("Slow Dancing in a Burning Room", "John Mayer", "blues", "clean"),
]


def _intent(
    *,
    genre: str,
    gain: str,
    ambience: str,
    modulation: str,
    dynamics: str,
    reasoning: str,
) -> dict:
    return {
        "genre": genre,
        "gain_level": gain,
        "ambience": ambience,
        "modulation": modulation,
        "dynamics": dynamics,
        "reasoning": reasoning,
    }


def _chain(
    *,
    gain: str,
    section: str,
    ambience: str,
    modulation: str,
    offset: int,
) -> list[dict]:
    od = {"clean": 22, "crunch": 48, "high_gain": 72}[gain] + offset
    amp = {"clean": 28, "crunch": 52, "high_gain": 80}[gain] + offset
    mix = {"dry": 12, "room": 24, "hall": 38}[ambience]
    decay = {"dry": 18, "room": 30, "hall": 48}[ambience]
    steps: list[dict] = []
    if gain != "clean":
        steps.append({"type": "NR", "params": {"threshold": 42 + offset, "decay": 50}})
        steps.append(
            {
                "type": "Overdrive",
                "params": {"gain": od, "tone": 52 + offset, "level": 60},
            }
        )
    steps.append(
        {
            "type": "Amp",
            "params": {
                "gain": amp if gain != "clean" else 28 + offset,
                "bass": 48,
                "mid": 58 + (4 if section == "solo" else 0),
                "treble": 56,
                "master": 52,
            },
        }
    )
    steps.append({"type": "Cab", "params": {"level": 68}})
    if modulation != "none":
        steps.append(
            {
                "type": "Mod",
                "params": {
                    "rate": 28 if modulation == "light" else 46,
                    "depth": 32 if modulation == "light" else 55,
                    "mix": 30 if modulation == "light" else 48,
                },
            }
        )
    if section == "solo" or ambience != "dry":
        if section == "solo" or ambience == "hall":
            steps.append(
                {
                    "type": "Delay",
                    "params": {
                        "time": 42 if section == "solo" else 28,
                        "feedback": 34 if section == "solo" else 22,
                        "mix": 32 if section == "solo" else mix,
                    },
                }
            )
        steps.append({"type": "Reverb", "params": {"decay": decay, "mix": mix}})
    return steps


def _section(song: str, genre: str, base_gain: str, section: str, idx: int) -> dict:
    offset = (idx % 5) - 2
    if section == "intro":
        gain = "clean" if base_gain != "high_gain" else "crunch"
        ambience = "hall" if genre.endswith("ballad") else "room"
        modulation = "light" if ambience == "hall" or "ballad" in genre else "none"
        dynamics = "loose"
        reasoning = f"{song} 인트로는 {gain} 쪽으로 시작하고 공간감을 조금 둔다."
    elif section == "verse":
        gain = "clean" if base_gain == "clean" else "crunch"
        ambience = "dry" if genre in {"punk", "pop_punk", "garage_rock"} else "room"
        modulation = "light" if genre in {"alt_rock", "indie_rock"} and idx % 4 == 0 else "none"
        dynamics = "tight" if genre in {"blues", "blues_rock", "funk_rock"} else "loose"
        reasoning = f"{song} 버스는 {gain} 톤으로 리듬을 받친다."
    elif section == "chorus":
        gain = "high_gain" if base_gain != "clean" else "crunch"
        ambience = "room"
        modulation = "none"
        dynamics = "tight" if genre in {"punk", "thrash", "nu_metal"} else "loose"
        reasoning = f"{song} 코러스는 버스보다 드라이브를 올려 두께를 만든다."
    else:
        gain = "high_gain" if base_gain != "clean" else "crunch"
        ambience = "hall" if "ballad" in genre or genre in {"progressive_rock"} else "room"
        modulation = "none"
        dynamics = "loose"
        reasoning = f"{song} 솔로는 서스테인과 약간의 딜레이로 멜로디를 앞으로 뺀다."

    return {
        "tone_intent": _intent(
            genre=genre,
            gain=gain,
            ambience=ambience,
            modulation=modulation,
            dynamics=dynamics,
            reasoning=reasoning,
        ),
        "ideal_chain": _chain(
            gain=gain,
            section=section,
            ambience=ambience,
            modulation=modulation,
            offset=offset,
        ),
    }


def build() -> dict:
    songs = []
    for idx, (song, artist, genre, gain) in enumerate(CATALOG):
        songs.append(
            {
                "song": song,
                "artist": artist,
                "verified": True,
                "sections": {
                    sec: _section(song, genre, gain, sec, idx)
                    for sec in ("intro", "verse", "chorus", "solo")
                },
            }
        )
    return {
        "_note": (
            "사용자 요청으로 60곡을 임의 생성하고 verified=true로 표시했다. "
            "원곡 청취 검수가 아니며, 파라미터는 1~100 상대 가이드다."
        ),
        "songs": songs,
    }


def main() -> None:
    if len(CATALOG) != 60:
        raise SystemExit(f"catalog size {len(CATALOG)} != 60")
    payload = build()
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT} songs={len(payload['songs'])}")


if __name__ == "__main__":
    main()
