#!/usr/bin/env python3
"""Build preview/index.html: a local copy of your GitHub profile page.

The README is plain Markdown + a small HTML subset, and every visual is an <img>
pointing at an SVG, which is exactly how GitHub renders it. Open the result in a
browser. Use the buttons at the top to flip the page between GitHub dark / light.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
md = (ROOT / "README.md").read_text(encoding="utf-8")
md = md.replace('src="assets/', 'src="../assets/')

page = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>yogendra-08 · local profile preview</title>
<style>
:root{--bg:#0d1117;--fg:#e6edf3;--mut:#8b949e;--bd:#30363d;--hd:#161b22;--link:#4493f8}
body.light{--bg:#fff;--fg:#1f2328;--mut:#59636e;--bd:#d1d9e0;--hd:#f6f8fa;--link:#0969da}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans",Helvetica,Arial,sans-serif}
.bar{display:flex;gap:10px;align-items:center;padding:10px 20px;background:var(--hd);border-bottom:1px solid var(--bd);font-size:13px;color:var(--mut);position:sticky;top:0;z-index:5}
.bar b{color:var(--fg)}.bar button{background:transparent;color:var(--fg);border:1px solid var(--bd);border-radius:6px;padding:4px 10px;cursor:pointer;font:inherit}
.bar .sp{flex:1}
.wrap{max-width:980px;margin:24px auto;padding:0 16px}
.box{border:1px solid var(--bd);border-radius:6px;overflow:hidden}
.box .h{background:var(--hd);padding:10px 16px;border-bottom:1px solid var(--bd);font-size:13px;font-family:ui-monospace,Menlo,monospace;color:var(--mut)}
.markdown-body{padding:32px 24px}
.markdown-body img{max-width:100%;vertical-align:middle;border-style:none}
.markdown-body a{color:var(--link);text-decoration:none}
.markdown-body>div,.markdown-body>p{margin:0 0 16px}
.markdown-body sub{color:var(--mut)}
</style></head><body>
<div class="bar"><b>Local preview</b> · yogendra-08/yogendra-08 · README.md<span class="sp"></span>
<span>GitHub theme:</span><button onclick="document.body.classList.remove('light')">dark</button><button onclick="document.body.classList.add('light')">light</button></div>
<div class="wrap"><div class="box"><div class="h">yogendra-08 / README.md</div>
<article class="markdown-body">
@@MD@@
</article></div></div></body></html>
"""
out = ROOT / "preview" / "index.html"
out.parent.mkdir(exist_ok=True)
out.write_text(page.replace("@@MD@@", md), encoding="utf-8")
print("wrote", out.relative_to(ROOT), "-> open it in your browser")
