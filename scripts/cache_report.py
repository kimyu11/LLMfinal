"""data/demo_cache/ 항목 요약 표 출력."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.demo_cache import list_cache_entries, migrate_cache_dir  # noqa: E402
from core.fx150 import load_resolved_profile  # noqa: E402


def main() -> int:
    _, kind, _ = load_resolved_profile()
    n = migrate_cache_dir(default_profile_kind=kind)  # type: ignore[arg-type]
    if n:
        print(f"(migrated {n} cache file(s))")

    rows = list_cache_entries()
    if not rows:
        print("(cache empty)")
        return 0

    headers = ["song", "section", "generated_by", "profile_kind", "artist", "file"]
    widths = {h: len(h) for h in headers}
    for r in rows:
        for h in headers:
            widths[h] = max(widths[h], len(str(r.get(h, ""))))

    def fmt(r):
        return " | ".join(str(r.get(h, "")).ljust(widths[h]) for h in headers)

    print(fmt({h: h for h in headers}))
    print("-+-".join("-" * widths[h] for h in headers))
    for r in rows:
        print(fmt(r))
    print(f"\ntotal: {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
