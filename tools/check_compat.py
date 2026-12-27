#!/usr/bin/env python3
"""GitHub-compatibility checker for the README and every SVG in assets/.

GitHub renders README images from SVG files inside an <img> tag. In that mode
scripts, external resources and foreignObject never run, so they must not be
needed. SMIL (<animate>) and CSS @keyframes do run. This script fails loudly if
anything could break on github.com.
"""
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
problems, notes = [], []

ALLOWED_TAGS = {"div", "p", "img", "a", "sub", "br", "b", "i", "strong", "em"}
ALLOWED_ATTRS = {"div": {"align"}, "p": {"align"}, "img": {"src", "alt", "width", "height", "title"}, "a": {"href"}}


class R(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            problems.append(f"README: tag <{tag}> is not safe on GitHub")
        for k, v in attrs:
            if k not in ALLOWED_ATTRS.get(tag, set()):
                problems.append(f"README: <{tag} {k}=...> would be stripped by GitHub")
            if k == "src" and not (v.startswith("assets/") or v.startswith("https://img.youtube.com/vi/")):
                problems.append(f"README: image outside assets/ (only the YouTube thumbnail may be external): {v}")
            if k in ("href", "src") and v.lower().startswith("javascript:"):
                problems.append("README: javascript: URL")


readme = (ROOT / "README.md").read_text(encoding="utf-8")
R().feed(readme)
for src in re.findall(r'src="([^"]+)"', readme):
    if src.startswith("https://img.youtube.com/"):
        continue
    if not (ROOT / src).exists():
        problems.append(f"README: missing file {src}")

BAD = [
    (r"<script", "script tag"), (r"<foreignObject", "foreignObject"), (r"\son[a-z]+\s*=", "inline event handler"),
    (r"@import", "CSS @import"), (r"url\(\s*['\"]?https?:", "external url()"),
    (r"(xlink:)?href\s*=\s*['\"]https?:", "external href"), (r"<image\b", "<image> element"),
    (r"<iframe", "iframe"), (r"javascript:", "javascript: URL"),
]
total = 0
for f in sorted((ROOT / "assets").glob("*.svg")):
    t = f.read_text(encoding="utf-8")
    size = len(t.encode())
    total += size
    try:
        root = ET.fromstring(t)
    except ET.ParseError as e:
        problems.append(f"{f.name}: invalid XML: {e}")
        continue
    if "viewBox" not in root.attrib:
        problems.append(f"{f.name}: no viewBox")
    for pat, name in BAD:
        if re.search(pat, t, re.I):
            problems.append(f"{f.name}: contains {name}")
    ids = re.findall(r'\sid="([^"]+)"', t)
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        problems.append(f"{f.name}: duplicate ids {sorted(dup)}")
    if size > 400_000:
        problems.append(f"{f.name}: {size // 1024} KB is heavy (>400 KB)")
    notes.append(f"  ok  {f.name:<22}{size / 1024:7.1f} KB  animations: {len(re.findall('<animate', t))} SMIL, {len(re.findall('@keyframes', t))} CSS")

print("\n".join(notes))
print(f"  total assets: {total / 1024:.0f} KB")
if problems:
    print("\nPROBLEMS:")
    print("\n".join(" - " + p for p in problems))
    sys.exit(1)
print("\nAll checks passed: README uses only GitHub-safe HTML; SVGs have no scripts or external resources.")
