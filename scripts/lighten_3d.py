#!/usr/bin/env python3
"""Make the rainbow 3D contribution graph cheap to animate.

github-profile-3d-contrib animates the rainbow by giving every cube face its own
<animate attributeName="fill"> (over a thousand of them, all `indefinite`).
Browsers repaint each one every frame, which stalls other animations on the
profile page (the snake stutters).

Every face cycles through the same hue wheel over the same duration; faces only
differ in their starting color. So this keeps each face's starting color as a
static fill and rotates the hue of the whole cube group with one CSS animation.
The radar chart, language pie and text are left untouched.

    python3 scripts/lighten_3d.py FILE.svg [FILE.svg ...]   # rewrites in place
"""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


def tag(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def lighten(path: Path) -> None:
    tree = ET.parse(path)
    root = tree.getroot()

    # The cube group is the top-level <g> holding the fill animations.
    groups = [g for g in root if tag(g) == "g"]
    cubes = next((g for g in groups
                  if any(tag(a) == "animate" and a.get("attributeName") == "fill"
                         for a in g.iter())), None)
    if cubes is None:
        print(f"{path}: no fill animations, left as is")
        return

    durations = set()
    removed = 0
    for parent in cubes.iter():
        for anim in [c for c in parent
                     if tag(c) == "animate" and c.get("attributeName") == "fill"]:
            durations.add(anim.get("dur"))
            parent.set("fill", anim.get("values").split(";")[0].strip())
            parent.remove(anim)
            removed += 1

    if len(durations) != 1:
        sys.exit(f"{path}: expected one shared duration, got {durations}")
    dur = durations.pop()

    cubes.set("class", (cubes.get("class", "") + " hue-cycle").strip())
    style = next((s for s in root if tag(s) == "style"), None)
    if style is None:
        style = ET.Element(f"{{{SVG}}}style")
        root.insert(0, style)
    style.text = (style.text or "") + (
        "@keyframes hue-cycle{to{filter:hue-rotate(360deg)}}"
        f".hue-cycle{{animation:hue-cycle {dur} linear infinite;will-change:filter}}"
    )

    tree.write(path, encoding="unicode", xml_declaration=False)
    print(f"{path}: replaced {removed} fill animations with one {dur} hue cycle")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for p in sys.argv[1:]:
        lighten(Path(p))
