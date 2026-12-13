#!/usr/bin/env python3
"""Draw the profile's pill badges as standalone SVGs.

Run by .github/workflows/badges.yml, which publishes the output to the
`metrics` branch under badges/. Uses only the standard library.

    python3 scripts/badges.py OUT_DIR            # fetch live counts from the GitHub API
    python3 scripts/badges.py OUT_DIR --offline  # placeholder counts, for previewing

The four pills share one continuous blue gradient across the row: it starts at
LinkedIn's brand blue and brightens toward sky blue, and each pill picks up
exactly where the one to its left ends, so the row reads as a single band.

Profile views come from a visitor counter that a hidden image in README.md
bumps on every visit; this script only reads it (query_only), so it never
counts itself.
"""
from __future__ import annotations

import json
import re
import os
import sys
import urllib.request
from html import escape
from pathlib import Path

USER = "TienHwng"

# The row's gradient runs from RAMP[0] at the left edge of the first pill to
# RAMP[1] at the right edge of the last, split by each pill's width. Both ends
# stay blue (hue ~210 -> ~201) and dark enough for white text.
RAMP = ("#0A66C2", "#0A8FD6")
# The pills in README order: (key, label, has a count chip).
ROW = [("linkedin", "LinkedIn", False), ("views", "Profile views", True),
       ("followers", "Followers", True), ("stars", "Stars", True)]
COUNTER = f"https://visitor-badge.laobi.icu/badge?page_id={USER}.{USER}"
# Views from before this counter existed; added to whatever the counter reads.
VIEWS_BASE = 258

FONT = "'Segoe UI',Ubuntu,'Helvetica Neue',Helvetica,Arial,sans-serif"
H = 40          # pill height
PAD = 16        # outer horizontal padding
ICON = 18       # icon box size
GAP = 9         # icon-to-label gap
FS = 14         # label font size

# 18x18 icons, white on the pill. `{bg}` is replaced with the pill color
# where a cut-out is needed.
ICONS = {
    "linkedin": (
        '<rect x="0" y="0" width="18" height="18" rx="3.5" fill="#fff"/>'
        '<rect x="3.4" y="7.2" width="2.5" height="7.4" fill="{bg}"/>'
        '<circle cx="4.65" cy="4.7" r="1.45" fill="{bg}"/>'
        '<path d="M7.9 7.2h2.4v1.05c.38-.7 1.2-1.25 2.35-1.25 1.85 0 2.65 1.15 2.65 3.2v4.4h-2.5v-3.9'
        'c0-1-.3-1.55-1.1-1.55-.85 0-1.3.6-1.3 1.6v3.85H7.9z" fill="{bg}"/>'
    ),
    "email": (
        '<rect x="1" y="3.2" width="16" height="11.6" rx="2.2" fill="none" stroke="#fff" stroke-width="1.8"/>'
        '<path d="M2.4 4.8 9 9.8l6.6-5" fill="none" stroke="#fff" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "followers": (
        '<circle cx="6.8" cy="5.4" r="3" fill="#fff"/>'
        '<path d="M1.2 15.6c0-3 2.5-5 5.6-5s5.6 2 5.6 5z" fill="#fff"/>'
        '<circle cx="12.9" cy="6.2" r="2.3" fill="#fff" fill-opacity=".7"/>'
        '<path d="M13.2 10.6c2.2.25 3.8 1.9 3.8 4.2h-3.4c0-1.6-.5-3-1.4-3.9.3-.2.6-.3 1-.3z" '
        'fill="#fff" fill-opacity=".7"/>'
    ),
    "views": (
        '<path d="M1 9s3-5.6 8-5.6S17 9 17 9s-3 5.6-8 5.6S1 9 1 9z" fill="#fff"/>'
        '<circle cx="9" cy="9" r="2.9" fill="{bg}"/><circle cx="9" cy="9" r="1.3" fill="#fff"/>'
    ),
    "stars": (
        '<path d="M9 1.2l2.4 4.9 5.4.8-3.9 3.8.9 5.4L9 13.5l-4.8 2.6.9-5.4L1.2 6.9l5.4-.8z" '
        'fill="#fff" stroke="#fff" stroke-width=".8" stroke-linejoin="round"/>'
    ),
}

# Rough Arial-bold advance widths (em units) for laying out text.
_W = {**{c: .72 for c in "ABCDEFGHKNOQRUVXYZ"}, **{c: .61 for c in "JLPST"},
      "I": .28, "M": .83, "W": .94, **{c: .61 for c in "abdeghnopqu"},
      **{c: .56 for c in "cksvxyz"}, "f": .33, "t": .33, "r": .39,
      "i": .28, "j": .28, "l": .28, "m": .89, "w": .78, " ": .28,
      **{c: .556 for c in "0123456789"}, ".": .28}


def text_width(s: str, size: float) -> float:
    return sum(_W.get(c, .6) for c in s) * size


def text(x: float, s: str, size: float, anchor: str = "start") -> str:
    w = text_width(s, size)
    return (f'<text x="{x:.1f}" y="{H / 2}" dominant-baseline="central" text-anchor="{anchor}" '
            f'font-family="{FONT}" font-size="{size}" font-weight="600" fill="#fff" '
            f'textLength="{w:.1f}" lengthAdjust="spacingAndGlyphs">{escape(s)}</text>')


# Fixed chip width (room for 4 characters, e.g. "9999" or "9.9k") so a
# growing count never changes the pill's size or the README layout.
CHIP = text_width("0000", FS - 1) + 18


def pill_width(label: str, chip: bool) -> int:
    x_label = PAD + ICON + GAP
    lw = text_width(label, FS)
    return round(x_label + lw + 10 + CHIP + 7 if chip else x_label + lw + PAD)


def mix(a: str, b: str, t: float) -> str:
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(ca, cb))


def tones() -> dict[str, tuple[str, str]]:
    """Each pill's (left, right) slice of the row-wide RAMP, by width."""
    widths = [pill_width(label, chip) for _, label, chip in ROW]
    total, x, out = sum(widths), 0, {}
    for (key, _, _), w in zip(ROW, widths):
        out[key] = (mix(*RAMP, x / total), mix(*RAMP, (x + w) / total))
        x += w
    return out


TONES = tones()


def pill(icon: str, label: str, count: str | None = None) -> str:
    """A rounded pill in its slice of the row gradient: icon + label, plus a count chip when given."""
    x_label = PAD + ICON + GAP
    lw = text_width(label, FS)
    chip = ""
    if count is not None:
        cx = x_label + lw + 10
        chip = (f'<rect x="{cx:.1f}" y="7" width="{CHIP:.1f}" height="{H - 14}" rx="{(H - 14) / 2}" '
                f'fill="#000" fill-opacity=".2"/>' + text(cx + CHIP / 2, count, FS - 1, "middle"))
    width = pill_width(label, count is not None)

    light, dark = TONES[icon]
    # Icon cut-outs take the gradient's color under the icon.
    cut = mix(light, dark, (PAD + ICON / 2) / width)
    title = f"{label}: {count}" if count is not None else label
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{H}" '
        f'viewBox="0 0 {width} {H}" role="img" aria-label="{escape(title)}">'
        f'<title>{escape(title)}</title>'
        f'<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{light}"/><stop offset="1" stop-color="{dark}"/>'
        f'</linearGradient></defs>'
        f'<rect width="{width}" height="{H}" rx="{H / 2}" fill="url(#bg)"/>'
        f'<g transform="translate({PAD} {(H - ICON) / 2})">{ICONS[icon].replace("{bg}", cut)}</g>'
        f'{text(x_label, label, FS)}{chip}</svg>\n'
    )


def compact(n: int) -> str:
    return f"{n / 1000:.1f}k".replace(".0k", "k") if n >= 1000 else str(n)


def api(path: str):
    req = urllib.request.Request(f"https://api.github.com{path}",
                                 headers={"Accept": "application/vnd.github+json",
                                          "User-Agent": "profile-badges"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def profile_views() -> int:
    req = urllib.request.Request(f"{COUNTER}&query_only=true",
                                 headers={"User-Agent": "profile-badges"})
    with urllib.request.urlopen(req, timeout=30) as r:
        svg = r.read().decode()
    # The count is the last text node of the counter's SVG.
    return VIEWS_BASE + int(re.findall(r">(\d+)<", svg)[-1])


def followers() -> int:
    return api(f"/users/{USER}")["followers"]


def stars() -> int:
    total, page = 0, 1
    while True:
        repos = api(f"/users/{USER}/repos?type=owner&per_page=100&page={page}")
        total += sum(r["stargazers_count"] for r in repos if not r["fork"])
        if len(repos) < 100:
            return total
        page += 1


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    offline = "--offline" in sys.argv

    (out / "linkedin.svg").write_text(pill("linkedin", "LinkedIn"), encoding="utf-8")

    # Each count is fetched on its own. If a source fails, that badge is skipped
    # and the copy already on the metrics branch stays (the publish step keeps
    # files), so one flaky service can't block the others.
    stats = [
        ("views.svg", "views", "Profile views", profile_views, VIEWS_BASE + 17),
        ("followers.svg", "followers", "Followers", followers, 23),
        ("stars.svg", "stars", "Stars", stars, 13),
    ]
    failed = 0
    for name, icon, label, fetch, sample in stats:
        try:
            n = sample if offline else fetch()
        except Exception as e:  # network, HTTP or parse error
            failed += 1
            print(f"::warning::{label}: kept the previous badge ({e})")
            continue
        (out / name).write_text(pill(icon, label, compact(n)), encoding="utf-8")
        print(f"{label}: {n}")

    if failed == len(stats):
        sys.exit("every count failed; nothing updated")


if __name__ == "__main__":
    main()
