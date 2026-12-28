#!/usr/bin/env python3
"""
GitHub Profile Alive - generator for yogendra-08.

Pure Python standard library. Produces animated SVG panels (they animate inside
GitHub README <img> tags: SMIL + CSS only, no scripts, no external resources).

    python3 build.py            build from data/stats.json (or sample data if missing)
    python3 build.py --fetch    fetch REAL data from GitHub, then build
    python3 build.py --demo     force clearly-labelled SAMPLE data

Token: optional. In GitHub Actions GITHUB_TOKEN/GH_TOKEN is used (richer stats).
Locally with no token it still works using public endpoints.
"""
import colorsys
import datetime as dt
import html
import json
import math
import os
import random
import re
import sys
import textwrap
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
DATA = ROOT / "data" / "stats.json"

SANS = "'Space Grotesk','Inter','Segoe UI',system-ui,-apple-system,'Helvetica Neue',Arial,sans-serif"
MONO = "ui-monospace,'SFMono-Regular','JetBrains Mono',Menlo,Consolas,'Liberation Mono',monospace"

LANG_COLORS = {
    "Python": "#3572A5", "JavaScript": "#f1e05a", "TypeScript": "#3178c6", "HTML": "#e34c26",
    "CSS": "#7a5cc4", "Java": "#b07219", "C++": "#f34b7d", "C": "#8a8a8a", "C#": "#178600",
    "Jupyter Notebook": "#DA5B0B", "Shell": "#89e051", "Go": "#00ADD8", "Rust": "#dea584",
    "PHP": "#8892bf", "Kotlin": "#A97BFF", "Dart": "#00B4AB", "Ruby": "#CC342D",
    "Swift": "#F05138", "Vue": "#41b883", "SCSS": "#c6538c", "Dockerfile": "#384d54",
    "Other": "#5b6283",
}


def esc(s):
    return html.escape(str(s), quote=True)


def tpl(s, **kw):
    for k, v in kw.items():
        s = s.replace("@@" + k + "@@", str(v))
    return s


def hsl(h, s, l):
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360.0, l, s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def fmt_date(d, with_day=True):
    return (f"{d.day} " if with_day else "") + d.strftime("%b %Y")


# ----------------------------------------------------------------------------
# DATA: fetch (real) or sample (clearly labelled)
# ----------------------------------------------------------------------------
def http_json(url, token=None, body=None):
    headers = {"User-Agent": "github-profile-alive", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def http_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "github-profile-alive"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def parse_contrib_html(page):
    """Parse github.com/users/<u>/contributions HTML into [(date,count)]."""
    tips = {}
    for m in re.finditer(r"<tool-tip\b[^>]*\bfor=\"([^\"]+)\"[^>]*>([^<]*)</tool-tip>", page):
        txt = m.group(2).strip()
        n = re.match(r"(\d[\d,]*)\s+contribution", txt)
        tips[m.group(1)] = int(n.group(1).replace(",", "")) if n else 0
    days = []
    for m in re.finditer(r"<td\b[^>]*>", page):
        tag = m.group(0)
        d = re.search(r"data-date=\"(\d{4}-\d\d-\d\d)\"", tag)
        if not d:
            continue
        i = re.search(r"\bid=\"([^\"]+)\"", tag)
        lvl = re.search(r"data-level=\"(\d)\"", tag)
        count = tips.get(i.group(1)) if i else None
        if count is None:
            count = 0 if (lvl and lvl.group(1) == "0") else (int(lvl.group(1)) if lvl else 0)
        days.append({"date": d.group(1), "count": count})
    days.sort(key=lambda x: x["date"])
    return days


def fetch_real(login, cfg):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    print(f"[fetch] user={login} token={'yes' if token else 'no (public endpoints only)'}")
    user = http_json(f"https://api.github.com/users/{login}", token)

    repos, page = [], 1
    while True:
        chunk = http_json(
            f"https://api.github.com/users/{login}/repos?per_page=100&page={page}&sort=pushed", token)
        repos += chunk
        if len(chunk) < 100:
            break
        page += 1
    owned = [r for r in repos if not r.get("fork")]

    # contribution calendar
    commits = prs = None
    days = []
    if token:
        try:
            q = """query($login:String!){user(login:$login){contributionsCollection{
              totalCommitContributions totalPullRequestContributions
              contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}"""
            res = http_json("https://api.github.com/graphql", token, {"query": q, "variables": {"login": login}})
            cc = res["data"]["user"]["contributionsCollection"]
            commits, prs = cc["totalCommitContributions"], cc["totalPullRequestContributions"]
            for w in cc["contributionCalendar"]["weeks"]:
                for d in w["contributionDays"]:
                    days.append({"date": d["date"], "count": d["contributionCount"]})
        except Exception as e:  # noqa
            print("[fetch] graphql failed, falling back to HTML calendar:", e)
            days = []
    if not days:
        days = parse_contrib_html(http_text(f"https://github.com/users/{login}/contributions"))
    if not days:
        raise RuntimeError("could not read the contribution calendar")
    days.sort(key=lambda x: x["date"])

    # languages: by code size when a token is available, else by primary language per repo
    langs, by = {}, "repos"
    if token:
        try:
            for r in sorted(owned, key=lambda r: r.get("pushed_at") or "", reverse=True)[:50]:
                l = http_json(f"https://api.github.com/repos/{r['full_name']}/languages", token)
                for k, v in l.items():
                    langs[k] = langs.get(k, 0) + v
            by = "code size"
        except Exception as e:  # noqa
            print("[fetch] language API failed, using primary languages:", e)
            langs = {}
    if not langs:
        for r in owned:
            if r.get("language"):
                langs[r["language"]] = langs.get(r["language"], 0) + 1
        by = "repos"
    languages = [{"name": k, "weight": v} for k, v in sorted(langs.items(), key=lambda kv: -kv[1])]

    # featured candidates
    def pack(r):
        return {"name": r["name"], "full_name": r["full_name"], "description": r.get("description") or "",
                "language": r.get("language") or "", "stars": r.get("stargazers_count", 0),
                "forks": r.get("forks_count", 0), "url": r["html_url"], "pushed": r.get("pushed_at") or ""}

    excl = {x.lower() for x in cfg.get("exclude_repos", [])}
    cands = [pack(r) for r in owned if r["name"].lower() not in excl and not r.get("archived")]
    cands.sort(key=lambda r: (-r["stars"], r["pushed"]), reverse=False)
    cands.sort(key=lambda r: (r["stars"], r["pushed"]), reverse=True)
    featured = []
    for name in cfg.get("featured", []):
        try:
            full = name if "/" in name else f"{login}/{name}"
            featured.append(pack(http_json(f"https://api.github.com/repos/{full}", token)))
        except Exception as e:  # noqa
            print("[fetch] featured repo failed:", name, e)
    for c in cands:
        if len(featured) >= cfg.get("featured_count", 4):
            break
        if all(c["full_name"] != f["full_name"] for f in featured):
            featured.append(c)

    project_meta = {}
    for pr in cfg.get("projects", []):
        try:
            full = pr["repo"].split("github.com/")[-1].strip("/")
            r = http_json(f"https://api.github.com/repos/{full}", token)
            project_meta[pr["name"]] = {"language": r.get("language") or "", "stars": r.get("stargazers_count", 0),
                                        "forks": r.get("forks_count", 0)}
        except Exception as e:  # noqa
            print("[fetch] project meta failed:", pr.get("name"), e)

    return {
        "sample": False,
        "project_meta": project_meta,
        "updated": dt.date.today().isoformat(),
        "login": login,
        "followers": user.get("followers", 0),
        "public_repos": user.get("public_repos", len(repos)),
        "stars": sum(r.get("stargazers_count", 0) for r in owned),
        "forks": sum(r.get("forks_count", 0) for r in owned),
        "commits": commits, "prs": prs,
        "days": days,
        "languages": languages, "languages_by": by,
        "repos": featured,
    }


def sample_data(login):
    """Deterministic, clearly-labelled demo data so the design can be previewed offline."""
    rnd = random.Random(2026)
    end = dt.date.today()
    start = end - dt.timedelta(days=364)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # back to Sunday
    days, d, wk = [], start, 0
    while d <= end:
        if d.weekday() == 6:
            wk += 1
        burst = max(0.0, math.sin(wk / 5.2) * 0.9 + math.sin(wk / 2.3) * 0.4)
        p = 0.18 + 0.55 * burst
        c = 0
        if rnd.random() < p:
            c = max(1, int(rnd.expovariate(1 / (2 + 9 * burst))))
        if rnd.random() < 0.012:
            c += rnd.randint(18, 34)
        days.append({"date": d.isoformat(), "count": c})
        d += dt.timedelta(days=1)
    langs = [("Python", 48.9), ("JavaScript", 16.0), ("TypeScript", 12.7), ("CSS", 11.4),
             ("Jupyter Notebook", 5.6), ("HTML", 3.0), ("Shell", 2.4)]
    return {
        "sample": True, "project_meta": {}, "updated": end.isoformat(), "login": login,
        "followers": 0, "public_repos": 0, "stars": 0, "forks": 0, "commits": None, "prs": None,
        "days": days,
        "languages": [{"name": n, "weight": w} for n, w in langs], "languages_by": "sample",
        "repos": [
            {"name": f"sample-project-{i}", "full_name": f"{login}/sample-project-{i}",
             "description": "Placeholder card. Your real repositories replace this after a fetch.",
             "language": l, "stars": 0, "forks": 0, "url": f"https://github.com/{login}", "pushed": ""}
            for i, l in enumerate(["Python", "TypeScript", "JavaScript", "HTML"], 1)
        ],
    }


# ----------------------------------------------------------------------------
# STATS
# ----------------------------------------------------------------------------
def grid_from_days(days):
    """Return (W, cells) with cells[(week, weekday_sun0)] = (date, count)."""
    ds = [(dt.date.fromisoformat(x["date"]), x["count"]) for x in days]
    ds.sort()
    first = ds[0][0]
    first_sun = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    cells = {}
    for d, c in ds:
        w = (d - first_sun).days // 7
        cells[(w, (d.weekday() + 1) % 7)] = (d, c)
    W = max(k[0] for k in cells) + 1
    return W, cells


def streaks(days):
    best = cur = 0
    for x in days:
        if x["count"] > 0:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    # current streak (ignore an empty "today")
    run = 0
    seq = list(days)
    if seq and seq[-1]["count"] == 0:
        seq = seq[:-1]
    for x in reversed(seq):
        if x["count"] > 0:
            run += 1
        else:
            break
    return best, run


def levels(count, mx):
    if count <= 0:
        return 0
    q = mx / 4.0
    return 1 if count <= q else 2 if count <= 2 * q else 3 if count <= 3 * q else 4


# ----------------------------------------------------------------------------
# THEME: BLUEPRINT  (engineering drawing: navy sheet, grid, cyan linework, yellow dimension marks)
# ----------------------------------------------------------------------------
SANS = "'Helvetica Neue',Helvetica,Arial,'Liberation Sans',system-ui,sans-serif"
MONO = "ui-monospace,'SFMono-Regular','JetBrains Mono',Menlo,Consolas,'DejaVu Sans Mono','Liberation Mono',monospace"
SERIF = MONO

BG = "#0a2540"
NAVY2 = "#082038"
NAVY3 = "#04101e"
WARM = "#e4f3ff"      # main text
MUTE = "#82aed0"
DIM = "#587f9f"
GOLD = "#4fc3ff"      # (name kept for the city/koi code) = cyan accent
GOLD2 = "#b9e6ff"
GOLD3 = "#1b6a9c"
ONGOLD = "#04101e"
LN = "#8ccdff"        # drafting line colour
YEL = "#5cf2c8"       # dimension / highlight colour
LINE = LN
RAMP = ["#4fc3ff", "#2fa4d6", "#1b7fa8", "#16608a", "#124a6e", "#2b3f52"]

REDUCED = "@media (prefers-reduced-motion: reduce){*{animation:none!important}}"

GRIDDEFS = (f'<pattern id="g16" width="16" height="16" patternUnits="userSpaceOnUse"><path d="M16 0H0V16" fill="none" stroke="{LN}" stroke-opacity=".07"/></pattern>'
            f'<pattern id="g80" width="80" height="80" patternUnits="userSpaceOnUse"><path d="M80 0H0V80" fill="none" stroke="{LN}" stroke-opacity=".17"/></pattern>')


def gridrects(W, H):
    return f'<rect width="{W}" height="{H}" fill="url(#g16)"/><rect width="{W}" height="{H}" fill="url(#g80)"/>'


def svg_open(w, h, label, css=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{esc(label)}"><title>{esc(label)}</title>'
            f"<style>{css}{REDUCED}</style>")


def _hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def heat(v):
    """0..1 -> deep blue -> cyan -> ice."""
    v = max(0.0, min(1.0, v))
    if v < .5:
        a, b, t = (12, 56, 100), (52, 170, 236), v / .5
    else:
        a, b, t = (52, 170, 236), (214, 244, 255), (v - .5) / .5
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def shade(c, k):
    return _hex(tuple(v * k for v in c))


def dust(rnd, w, h, n, ymin=0.4, color=GOLD2):
    out = []
    for _ in range(n):
        x = rnd.randint(16, w - 16)
        y0 = rnd.randint(int(h * ymin), h)
        d = rnd.uniform(8, 17)
        b = rnd.uniform(0, 9)
        r = rnd.choice([0.7, 1.0, 1.4])
        out.append(
            f'<circle cx="{x}" cy="{y0}" r="{r}" fill="{color}" opacity="0">'
            f'<animate attributeName="cy" values="{y0};{y0 - rnd.randint(90, 190)}" dur="{d:.1f}s" begin="{b:.1f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;.8;0" dur="{d:.1f}s" begin="{b:.1f}s" repeatCount="indefinite"/></circle>')
    return "".join(out)


def stars_layer(rnd, w, h, n, y0=8):
    return "".join(
        f'<circle cx="{rnd.randint(12, w - 12)}" cy="{rnd.randint(y0, h - 10)}" r="{rnd.choice([0.7, 0.9, 1.1])}" '
        f'fill="{WARM}" opacity="0"><animate attributeName="opacity" values="0;.55;0" '
        f'dur="{rnd.uniform(2.5, 6):.1f}s" begin="{rnd.uniform(0, 5):.1f}s" repeatCount="indefinite"/></circle>'
        for _ in range(n))


def frame(W, H, r=2, op=".5"):
    return f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" fill="none" stroke="{LN}" stroke-opacity="{op}" stroke-width="1.4"/>'


def ticks(W, H, m=0, L=9, col=YEL, sw=2):
    a, b = m + 1, m + 1
    return (f'<path d="M{a} {a + L}V{a}H{a + L} M{W - a - L} {a}H{W - a}V{a + L} M{a} {H - a - L}V{H - a}H{a + L} M{W - a - L} {H - a}H{W - a}V{H - a - L}" '
            f'fill="none" stroke="{col}" stroke-width="{sw}"/>')


def panel_bg(id_="pbg"):
    return (f'<linearGradient id="{id_}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0c2d4f"/>'
            f'<stop offset="1" stop-color="#082038"/></linearGradient>{GRIDDEFS}')


def panel(W, H):
    return f'<rect width="{W}" height="{H}" fill="url(#pbg)"/>{gridrects(W, H)}'


GOLD_GRAD = ""


def sweep(id_, W, H, begin, dur="6.5s", w=80, op=".22"):
    d = (f'<linearGradient id="{id_}g" x1="0" x2="1"><stop offset="0" stop-color="{GOLD}" stop-opacity="0"/>'
         f'<stop offset=".5" stop-color="{GOLD2}" stop-opacity="{op}"/><stop offset="1" stop-color="{GOLD}" stop-opacity="0"/></linearGradient>')
    e = (f'<rect x="-{w + 30}" width="{w}" height="{H}" fill="url(#{id_}g)" transform="skewX(-20)">'
         f'<animate attributeName="x" values="-{w + 30};{W + 60};{W + 60}" keyTimes="0;.4;1" dur="{dur}" begin="{begin}s" repeatCount="indefinite"/></rect>')
    return d, e


# ----------------------------------------------------------------------------
# HERO  (drawing sheet with title block and an animated chip)
# ----------------------------------------------------------------------------
def chip_art(cx, cy):
    S = 124
    x0, y0 = cx - S / 2, cy - S / 2
    out, traces = "", []
    n = 6
    for i in range(n):
        o = 16 + i * 18.4
        # pins
        out += f'<rect x="{x0 + o - 2:.1f}" y="{y0 - 11}" width="4" height="11" fill="{LN}"/>'
        out += f'<rect x="{x0 + o - 2:.1f}" y="{y0 + S}" width="4" height="11" fill="{LN}"/>'
        out += f'<rect x="{x0 - 11}" y="{y0 + o - 2:.1f}" width="11" height="4" fill="{LN}"/>'
        out += f'<rect x="{x0 + S}" y="{y0 + o - 2:.1f}" width="11" height="4" fill="{LN}"/>'
        j = 16 + i * 9
        px, py = x0 + o, y0 + o
        traces.append(f"M{px:.1f},{y0 - 11} V{y0 - 11 - j * .6:.1f} L{px + (i - 2.5) * 7:.1f},{y0 - 11 - j * .6 - 16:.1f} V{y0 - 70 - i * 4}")
        traces.append(f"M{px:.1f},{y0 + S + 11} V{y0 + S + 11 + j * .6:.1f} L{px + (i - 2.5) * 7:.1f},{y0 + S + 11 + j * .6 + 16:.1f} V{y0 + S + 70 + i * 4}")
        traces.append(f"M{x0 - 11},{py:.1f} H{x0 - 11 - j:.1f} L{x0 - 11 - j - 14:.1f},{py + (i - 2.5) * 6:.1f} H{x0 - 84 - i * 6}")
        traces.append(f"M{x0 + S + 11},{py:.1f} H{x0 + S + 11 + j:.1f} L{x0 + S + 25 + j:.1f},{py + (i - 2.5) * 6:.1f} H{x0 + S + 84 + i * 6}")
    tr = "".join(f'<path d="{d}" fill="none" stroke="{LN}" stroke-opacity=".38" stroke-width="1.2"/>'
                 f'<path d="{d}" fill="none" stroke="{GOLD}" stroke-width="1.6" stroke-dasharray="3 22" stroke-linecap="round">'
                 f'<animate attributeName="stroke-dashoffset" values="25;0" dur="{1.6 + (k % 5) * .25:.2f}s" repeatCount="indefinite"/></path>'
                 for k, d in enumerate(traces))
    body = (f'<rect x="{x0}" y="{y0}" width="{S}" height="{S}" fill="#0a2d4f" stroke="{LN}" stroke-width="2"/>'
            f'<rect x="{x0 + 10}" y="{y0 + 10}" width="{S - 20}" height="{S - 20}" fill="none" stroke="{LN}" stroke-opacity=".4" stroke-dasharray="3 4"/>'
            f'<circle cx="{x0 + 18}" cy="{y0 + 18}" r="3.4" fill="{YEL}"><animate attributeName="opacity" values="1;.2;1" dur="1.4s" repeatCount="indefinite"/></circle>'
            f'<text x="{cx}" y="{cy + 2}" text-anchor="middle" font-family="{MONO}" font-size="22" font-weight="800" letter-spacing="3" fill="{YEL}">YB-08</text>'
            f'<text x="{cx}" y="{cy + 22}" text-anchor="middle" font-family="{MONO}" font-size="8" letter-spacing="2" fill="{MUTE}">SOC · REV 2026</text>')
    return tr + out + body


def svg_hero(P):
    W, H = 900, 400
    name = P["name"].upper()
    first, _, last = name.partition(" ")
    L, R = 48, 852
    cells = [("TITLE", "PORTFOLIO ASSEMBLY", 300), ("DRAWN BY", P["username"], 190), ("ORG", "ERROR-LABS7", 170), ("SHEET", "01 / 10", 144)]
    tb, x = "", L
    for lab, val, wpx in cells:
        tb += (f'<rect x="{x}" y="334" width="{wpx}" height="44" fill="none" stroke="{LN}" stroke-opacity=".7" stroke-width="1.4"/>'
               f'<text x="{x + 10}" y="350" font-family="{MONO}" font-size="9" letter-spacing="2" fill="{MUTE}">{lab}</text>'
               f'<text x="{x + 10}" y="369" font-family="{MONO}" font-size="14" font-weight="800" letter-spacing="1" fill="{WARM}">{esc(val)}</text>')
        x += wpx
    s = svg_open(W, H, f"{P['name']} - hero")
    s += f"""<defs>{GRIDDEFS}<clipPath id="card"><rect width="{W}" height="{H}"/></clipPath></defs>
<g clip-path="url(#card)"><rect width="{W}" height="{H}" fill="{BG}"/>{gridrects(W, H)}
<g>{chip_art(700, 158)}</g>
<text x="{L}" y="52" font-family="{MONO}" font-size="11.5" letter-spacing="4" fill="{MUTE}">DWG NO. YB-08  ·  REV 2026  ·  ENGINEER PROFILE</text>
<text x="{L}" y="136" font-family="{MONO}" font-size="68" font-weight="800" fill="#fff" textLength="{len(first) * 41}" lengthAdjust="spacingAndGlyphs">{esc(first)}</text>
<text x="{L}" y="204" font-family="{MONO}" font-size="68" font-weight="800" fill="{YEL}" textLength="{len(last) * 41}" lengthAdjust="spacingAndGlyphs">{esc(last)}</text>
<rect x="{L + len(last) * 41 + 8}" y="156" width="26" height="48" fill="{YEL}"><animate attributeName="opacity" values="1;1;0;0;1" keyTimes="0;.5;.5;.95;1" dur="1.1s" repeatCount="indefinite"/></rect>
<g transform="translate(0 232)"><path d="M{L} -7V7M{L + 340} -7V7" stroke="{YEL}" stroke-width="1.4"/>
<path d="M{L} 0H{L + 120} M{L + 220} 0H{L + 340}" stroke="{YEL}" stroke-width="1.4" stroke-dasharray="340" stroke-dashoffset="340"><animate attributeName="stroke-dashoffset" values="340;0" dur="1.4s" fill="freeze"/></path>
<text x="{L + 170}" y="4" text-anchor="middle" font-family="{MONO}" font-size="10.5" letter-spacing="2" fill="{YEL}">{esc(P['nickname'].upper())} · 1:1</text></g>
<text x="{L}" y="272" font-family="{MONO}" font-size="15.5" letter-spacing="1" fill="{WARM}" xml:space="preserve">{esc(P['tagline_lines'][0].replace('  ', ' '))}</text>
<text x="{L}" y="298" font-family="{MONO}" font-size="15.5" letter-spacing="1" fill="{WARM}" xml:space="preserve">{esc(P['tagline_lines'][1].replace('  ', ' ').upper())}</text>
{tb}
<g font-family="{MONO}" font-size="10" letter-spacing="2" fill="{YEL}"><circle cx="{R - 64}" cy="52" r="3.6" fill="#4ade80"><animate attributeName="opacity" values="1;.25;1" dur="1.8s" repeatCount="indefinite"/></circle><text x="{R}" y="56" text-anchor="end" fill="{MUTE}">ONLINE</text></g>
</g>
<rect x="1" y="1" width="{W - 2}" height="{H - 2}" fill="none" stroke="{LN}" stroke-width="2"/>
<rect x="9.5" y="9.5" width="{W - 19}" height="{H - 19}" fill="none" stroke="{LN}" stroke-opacity=".3"/>
{ticks(W, H, 0, 18)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# SECTION HEADING  (sheet tag + dashed rule)
# ----------------------------------------------------------------------------
SECTION_TAGS = {2: "14 PARTS", 3: "BILL OF MATERIALS", 4: "COMPONENT LIST", 5: "TOP + FLUID VIEW",
                6: "ASSEMBLIES", 7: "FIG. 07", 8: "ASSEMBLY", 9: "OPEN CHANNEL"}


def svg_section(P, idx, title):
    W, H = 900, 56
    t = title.upper()
    tw = len(t) * 15
    tag = SECTION_TAGS.get(idx, "")
    s = svg_open(W, H, title)
    s += f"""<rect x="30.5" y="12.5" width="62" height="30" fill="none" stroke="{YEL}" stroke-width="1.6"/>
<text x="61.5" y="33" text-anchor="middle" font-family="{MONO}" font-size="14" font-weight="800" letter-spacing="1" fill="{YEL}">S-{idx:02d}</text>
<text x="108" y="34" font-family="{MONO}" font-size="19" font-weight="800" letter-spacing="3.4" fill="{WARM}">{esc(t)}</text>
<path d="M{108 + tw + 16} 28H{W - 36 - len(tag) * 9 - 14}" stroke="{LN}" stroke-opacity=".7" stroke-dasharray="5 5" fill="none"><animate attributeName="stroke-dashoffset" values="10;0" dur="1.2s" repeatCount="indefinite"/></path>
<text x="{W - 30}" y="32" text-anchor="end" font-family="{MONO}" font-size="10.5" letter-spacing="2" fill="{MUTE}">{esc(tag)}</text>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# CONTACT TILE (top row) + CONNECT TILE
# ----------------------------------------------------------------------------
def svg_tile(P, label, value, idx, w=216, h=78, vsize=20, vfont=None):
    d, e = sweep(f"t{idx}", w, h, begin=idx * 0.8, op=".18")
    vs = round(min(18, 184 / (0.62 * max(1, len(str(value))))), 1)
    s = svg_open(w, h, f"{label}: {value}")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{w}" height="{h}"/></clipPath>{d}</defs>
<g clip-path="url(#c)">{panel(w, h)}{e}</g>
<text x="16" y="28" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{MUTE}">{esc(label)}</text>
<text x="16" y="{h - 20}" font-family="{MONO}" font-size="{vs}" font-weight="800" fill="{WARM}">{esc(value)}</text>
<rect x="{w - 38}" y="12" width="22" height="22" fill="none" stroke="{YEL}" stroke-width="1.5"><animate attributeName="stroke-opacity" values="1;.3;1" dur="2.8s" repeatCount="indefinite"/></rect>
<text x="{w - 27}" y="28" text-anchor="middle" font-family="{MONO}" font-size="13" font-weight="800" fill="{YEL}">&#8594;</text>
{frame(w, h)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# METRICS
# ----------------------------------------------------------------------------
def svg_metrics(P, D):
    W, H = 900, 78
    stars = "-" if D["sample"] else f"{D['stars']:,}"
    views = f"{P['profile_views']:,}"
    s = svg_open(W, H, "Profile stars and views")
    s += f"<defs>{panel_bg()}</defs>"
    for i, (lab, val) in enumerate((("PROFILE STARS", stars), ("PROFILE VIEWS", views))):
        x = i * 456
        s += (f'<g transform="translate({x} 0)"><rect width="444" height="{H}" fill="url(#pbg)"/>'
              f'<rect width="444" height="{H}" fill="url(#g16)"/><rect width="444" height="{H}" fill="url(#g80)"/>'
              f'<rect x=".5" y=".5" width="443" height="{H - 1}" fill="none" stroke="{LN}" stroke-opacity=".5" stroke-width="1.4"/>{ticks(444, H, 0, 8)}'
              f'<text x="22" y="44" font-family="{MONO}" font-size="11.5" letter-spacing="3" fill="{MUTE}">{lab}</text>'
              f'<text x="422" y="52" text-anchor="end" font-family="{MONO}" font-size="32" font-weight="800" fill="{YEL}">{val}</text></g>')
    s += "</svg>"
    return s


# ----------------------------------------------------------------------------
# ACHIEVEMENTS
# ----------------------------------------------------------------------------
def badge_file(name, tier):
    return name.lower().replace(" ", "-") + "-" + tier + ".png"


def svg_ach_rule(P):
    W, H = 900, 22
    s = svg_open(W, H, "")
    s += f"""<path d="M30 11H870" stroke="{LN}" stroke-opacity=".6" stroke-dasharray="5 5" fill="none"><animate attributeName="stroke-dashoffset" values="10;0" dur="1.4s" repeatCount="indefinite"/></path>
<path d="M30 4V18M870 4V18" stroke="{YEL}" stroke-width="1.5"/>
</svg>"""
    return s


def svg_ach_caption(P):
    W, H = 900, 46
    n = len(P["achievements"])
    s = svg_open(W, H, f"{n} GitHub achievements unlocked")
    s += f"""<path d="M30 9H870" stroke="{LN}" stroke-opacity=".6" stroke-dasharray="5 5" fill="none"/><path d="M30 2V16M870 2V16" stroke="{YEL}" stroke-width="1.5"/>
<text x="450" y="34" text-anchor="middle" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{MUTE}">{n} PARTS  ·  HOVER A BADGE FOR ITS NAME AND TIER</text>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# CERTIFICATION CARD  (bill-of-materials row as a card)
# ----------------------------------------------------------------------------
def svg_cert(P, i, c):
    W, H = 290, 124
    GH = H + 10
    lines = textwrap.wrap(c["title"], 30)[:2]
    t = "".join(f'<text x="18" y="{62 + k * 19}" font-family="{MONO}" font-size="13" font-weight="700" fill="{WARM}">{esc(l)}</text>' for k, l in enumerate(lines))
    d, e = sweep(f"c{i}", W, H, begin=0.7 * (i % 3) + 0.4 * (i // 3), dur="7s", op=".14")
    s = svg_open(W, GH, f"Certification: {c['title']} ({c['issuer']})")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{W}" height="{H}"/></clipPath>{d}</defs>
<g clip-path="url(#c)">{panel(W, H)}{e}</g>
<text x="18" y="32" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{YEL}">ITEM {i + 1:02d}</text>
<path d="M18 40H{W - 18}" stroke="{LN}" stroke-opacity=".35" stroke-dasharray="3 4"/>
{t}
<text x="18" y="{H - 16}" font-family="{MONO}" font-size="10" letter-spacing="2" fill="{MUTE}">{esc(c['issuer'].upper())}</text>
<text x="{W - 16}" y="{H - 16}" text-anchor="end" font-family="{MONO}" font-size="10" letter-spacing="2" font-weight="800" fill="{YEL}">VERIFY &#8594;</text>
{frame(W, H)}{ticks(W, H, 0, 8)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# TECH STACK  (component list with reference designators)
# ----------------------------------------------------------------------------
def svg_stack(P):
    W = 900
    groups = P["stack"]
    n = len(groups)
    gap = 10
    cw = (W - 2 * 20 - gap * (n - 1)) / n
    rows = max(len(g[1]) for g in groups)
    HEAD, ROW = 30, 25
    H = 20 + HEAD + rows * ROW + 24
    desig = "URCLM"
    out = ""
    k = 0
    for gi, (label, items) in enumerate(groups):
        x = 20 + gi * (cw + gap)
        out += (f'<g><rect x="{x:.1f}" y="20" width="{cw:.1f}" height="{H - 36}" fill="#06182c" fill-opacity=".55" stroke="{LN}" stroke-opacity=".5"/>'
                f'<rect x="{x:.1f}" y="20" width="{cw:.1f}" height="{HEAD}" fill="{LN}" fill-opacity=".14" stroke="{LN}" stroke-opacity=".5"/>'
                f'<text x="{x + 10:.1f}" y="40" font-family="{MONO}" font-size="10" font-weight="800" letter-spacing="2" fill="{YEL}">{esc(label.upper()[:16])}</text></g>')
        for j, it in enumerate(items):
            y = 20 + HEAD + 18 + j * ROW
            out += (f'<g opacity="0"><animate attributeName="opacity" values="0;1" dur=".5s" begin="{.1 + k * .06:.2f}s" fill="freeze"/>'
                    f'<text x="{x + 10:.1f}" y="{y}" font-family="{MONO}" font-size="11" font-weight="800" fill="{MUTE}">{desig[gi % 5]}{j + 1}</text>'
                    f'<text x="{x + 38:.1f}" y="{y}" font-family="{MONO}" font-size="12" fill="{WARM}">{esc(it)}</text>'
                    f'<circle cx="{x + cw - 12:.1f}" cy="{y - 4}" r="2.4" fill="#4ade80" opacity=".8"><animate attributeName="opacity" values=".9;.2;.9" dur="{2.2 + (k % 5) * .4:.1f}s" begin="{(k % 7) * .3:.1f}s" repeatCount="indefinite"/></circle></g>')
            k += 1
    scan = (f'<rect x="20" y="{20 + HEAD}" width="{W - 40}" height="2" fill="{GOLD}" opacity=".35"><animate attributeName="y" values="{20 + HEAD};{H - 20};{20 + HEAD}" dur="7s" repeatCount="indefinite"/></rect>')
    s = svg_open(W, H, "Tech stack")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{W}" height="{H}"/></clipPath></defs>
<g clip-path="url(#c)">{panel(W, H)}{out}{scan}</g>
{frame(W, H)}{ticks(W, H, 0, 10)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# STREAK PANEL
# ----------------------------------------------------------------------------
def svg_streak(P, D):
    W, H = 900, 124
    days = D["days"]
    total = sum(x["count"] for x in days)
    best, cur = streaks(days)
    cols = [("TOTAL CONTRIBUTIONS", f"{total:,}", "last 12 months"), ("CURRENT STREAK", f"{cur}", "days"), ("LONGEST STREAK", f"{best}", "days, last 12 months")]
    s = svg_open(W, H + 10, "Contribution streak stats")
    s += f"<defs>{panel_bg()}</defs>" + panel(W, H)
    for i, (lab, val, sub) in enumerate(cols):
        cx = 150 + i * 300
        if i:
            s += f'<path d="M{i * 300} 18V{H - 18}" stroke="{LN}" stroke-opacity=".45" stroke-dasharray="4 4"/>'
        s += (f'<g opacity="0"><animate attributeName="opacity" values="0;1" dur=".8s" begin="{.2 + i * .25:.2f}s" fill="freeze"/>'
              f'<text x="{cx}" y="34" text-anchor="middle" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{MUTE}">{lab}</text>'
              f'<text x="{cx}" y="80" text-anchor="middle" font-family="{MONO}" font-size="42" font-weight="800" fill="{YEL}">{val}</text>'
              f'<text x="{cx}" y="104" text-anchor="middle" font-family="{MONO}" font-size="10.5" letter-spacing="1" fill="{GOLD2}">{sub}</text></g>')
    s += frame(W, H) + ticks(W, H, 0, 10) + "</svg>"
    return s


# ----------------------------------------------------------------------------
# 3D CITY (blueprint)
# ----------------------------------------------------------------------------
def svg_city(P, D):
    A = GOLD
    W, H = 900, 520
    wk, cells = grid_from_days(D["days"])
    days = D["days"]
    total = sum(x["count"] for x in days)
    active = sum(1 for x in days if x["count"] > 0)
    mx = max((c for _, c in cells.values()), default=1) or 1
    best_streak, cur_streak = streaks(days)

    tw, th = 9.6, 4.8
    X0, Y0 = 40 + 6 * tw, 205
    f = 0.86
    a, b = tw * f, th * f
    HMAX = 92.0

    best = max(cells.items(), key=lambda kv: kv[1][1])
    (bw, bd), (bdate, bcount) = best

    order = sorted(cells.items(), key=lambda kv: (kv[0][0] + kv[0][1], kv[0][0]))
    flat, bld = [], []
    best_top = None
    pt = lambda *ps: " ".join(f"{px:.1f},{py:.1f}" for px, py in ps)
    for (w, d), (date, c) in order:
        x = X0 + (w - d) * tw
        y = Y0 + (w + d) * th
        yc = y + th
        if c <= 0:
            flat.append(f'<polygon points="{x:.1f},{yc - b:.1f} {x + a:.1f},{yc:.1f} {x:.1f},{yc + b:.1f} {x - a:.1f},{yc:.1f}" fill="#0a1d33" stroke="#14406b" stroke-width=".6"/>')
            continue
        t = math.sqrt(c / mx)
        h = 7 + t * (HMAX - 7)
        rec = w / max(1, wk - 1)
        col = heat(0.22 + 0.55 * t + 0.23 * rec)
        top, left, right = _hex(col), shade(col, .34), shade(col, .18)
        T = (x, yc - b - h); R = (x + a, yc - h); B = (x, yc + b - h); L = (x - a, yc - h)
        R0 = (x + a, yc); B0 = (x, yc + b); L0 = (x - a, yc)
        delay = 0.15 + w * 0.032 + d * 0.012
        wave = 3.2 + w * 0.066
        bld.append(
            f'<g class="b" style="transform-origin:{x:.1f}px {yc:.1f}px;animation-delay:{delay:.2f}s">'
            f'<polygon points="{pt(L, B, B0, L0)}" fill="{left}"/>'
            f'<polygon points="{pt(B, R, R0, B0)}" fill="{right}"/>'
            f'<polygon points="{pt(T, R, B, L)}" fill="{top}" stroke="#fff" stroke-opacity=".18" stroke-width=".5"/>'
            f'<polygon class="w" points="{pt(T, R, B, L)}" style="animation-delay:{wave:.2f}s"/></g>')
        if (w, d) == (bw, bd):
            best_top = (x, yc - h)

    call = ""
    if best_top:
        bx, by = best_top
        bxl = min(max(bx + 26, 24), 440)
        byl = max(122, by - 70)
        call = (f'<line x1="{bx:.1f}" y1="{by:.1f}" x2="{bxl:.1f}" y2="{byl + 22:.1f}" stroke="{A}" stroke-opacity=".8" stroke-dasharray="2 3"/>'
                f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="4" fill="#fff"><animate attributeName="r" values="3;6;3" dur="1.8s" repeatCount="indefinite"/></circle>'
                f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="12" fill="none" stroke="{A}"><animate attributeName="r" values="4;16;4" dur="1.8s" repeatCount="indefinite"/><animate attributeName="opacity" values=".9;0;.9" dur="1.8s" repeatCount="indefinite"/></circle>'
                f'<rect x="{bxl:.1f}" y="{byl:.1f}" width="170" height="44" rx="5" fill="#04101e" fill-opacity=".92" stroke="{A}" stroke-opacity=".8"/>'
                f'<text x="{bxl + 12:.1f}" y="{byl + 18:.1f}" font-family="{MONO}" font-size="10" letter-spacing="1.5" fill="{A}">BEST DAY · {esc(fmt_date(bdate).upper())}</text>'
                f'<text x="{bxl + 12:.1f}" y="{byl + 36:.1f}" font-family="{SERIF}" font-size="15" fill="{WARM}">{bcount} contributions</text>')

    tiles = []
    tiles.append(("commits", D["commits"], "12 months") if D.get("commits") is not None else ("followers", D["followers"], "on github"))
    tiles.append(("pull requests", D["prs"], "12 months") if D.get("prs") is not None else ("active days", active, "of the last year"))
    tiles += [("stars earned", D["stars"], "all repos"), ("forks", D["forks"], "all repos"),
              ("public repos", D["public_repos"], "owned"), ("best streak", best_streak, "days in a row")]
    tx, ty = 628, 64
    tl = ""
    for i, (lab, val, sub) in enumerate(tiles):
        cx = tx + (i % 2) * 132
        cy = ty + (i // 2) * 70
        tl += (f'<g opacity="0"><animate attributeName="opacity" values="0;1" dur=".6s" begin="{0.6 + i * 0.12:.2f}s" fill="freeze"/>'
               f'<rect x="{cx}" y="{cy}" width="124" height="62" rx="5" fill="#fff" fill-opacity=".035" stroke="{GOLD}" stroke-opacity=".22"/>'
               f'<rect x="{cx}" y="{cy + 12}" width="2.5" height="14" fill="{A}"/>'
               f'<text x="{cx + 12}" y="{cy + 20}" font-family="{MONO}" font-size="9.5" letter-spacing="1.5" fill="{MUTE}">{esc(lab.upper())}</text>'
               f'<text x="{cx + 12}" y="{cy + 44}" font-family="{SANS}" font-size="25" font-weight="800" fill="{WARM}">{esc(f"{val:,}")}</text>'
               f'<text x="{cx + 12}" y="{cy + 56}" font-family="{MONO}" font-size="8.5" letter-spacing="1" fill="{DIM}">{esc(sub.upper())}</text></g>')

    langs = D["languages"][:5]
    rest = sum(l["weight"] for l in D["languages"][5:])
    tot = sum(l["weight"] for l in D["languages"]) or 1
    segs = [(l["name"], l["weight"]) for l in langs] + ([("Other", rest)] if rest else [])
    cx0, cy0, r, sw = 668, 392, 36, 14
    C = 2 * math.pi * r
    cum = 0.0
    ring, leg = "", ""
    for i, (nme, wgt) in enumerate(segs):
        frac = wgt / tot
        ln = max(0.0, frac * C - 1.4)
        col = RAMP[min(i, len(RAMP) - 1)]
        ring += (f'<circle cx="{cx0}" cy="{cy0}" r="{r}" fill="none" stroke="{col}" stroke-width="{sw}" '
                 f'stroke-dasharray="0 {C:.2f}" stroke-dashoffset="{-cum:.2f}" transform="rotate(-90 {cx0} {cy0})">'
                 f'<animate attributeName="stroke-dasharray" from="0 {C:.2f}" to="{ln:.2f} {C - ln:.2f}" dur="1.1s" begin="{0.9 + i * 0.15:.2f}s" fill="freeze"/></circle>')
        cum += frac * C
        ly = 362 + i * 17
        leg += (f'<rect x="722" y="{ly - 8}" width="8" height="8" rx="2" fill="{col}"/>'
                f'<text x="737" y="{ly}" font-family="{SANS}" font-size="11.5" fill="{WARM}">{esc(nme)}</text>'
                f'<text x="878" y="{ly}" text-anchor="end" font-family="{MONO}" font-size="10.5" fill="{MUTE}">{frac * 100:.1f}%</text>')
    nlang = len(D["languages"])

    rnd = random.Random(11)
    sky = stars_layer(rnd, W, H, 36, 6) + dust(rnd, W, H, 18, .55)
    foot = ("SAMPLE DATA · RUN  python3 build.py --fetch  FOR REAL NUMBERS" if D["sample"] else
            f"ONE BUILDING PER DAY · TALLER = MORE CONTRIBUTIONS · UPDATED {fmt_date(dt.date.fromisoformat(D['updated'])).upper()}")
    footcol = A if D["sample"] else DIM

    css = (".b{animation:rise 1.1s cubic-bezier(.2,.85,.25,1) both}"
           "@keyframes rise{from{transform:scaleY(0)}to{transform:scaleY(1)}}"
           ".w{fill:#cfeeff;opacity:0;animation:wave 9s linear infinite}"
           "@keyframes wave{0%{opacity:0}3.5%{opacity:.7}9%{opacity:0}100%{opacity:0}}"
           ".sh{animation:shoot 11s linear infinite;opacity:0}"
           "@keyframes shoot{0%{transform:translate(0,0);opacity:0}4%{opacity:1}14%{transform:translate(270px,96px);opacity:0}100%{transform:translate(270px,96px);opacity:0}}")
    s = svg_open(W, H + 12, "3D contribution city", css=css)
    s += f"""<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#04101e"/><stop offset=".65" stop-color="#07182c"/><stop offset="1" stop-color="#0c2a4a"/></linearGradient>
<radialGradient id="glow" cx=".42" cy=".78" r=".6"><stop offset="0" stop-color="{A}" stop-opacity=".2"/><stop offset="1" stop-color="{A}" stop-opacity="0"/></radialGradient>
<linearGradient id="trail" x1="0" x2="1"><stop offset="0" stop-color="{A}" stop-opacity="0"/><stop offset="1" stop-color="#fff"/></linearGradient>
{GRIDDEFS}<clipPath id="c"><rect width="{W}" height="{H}" rx="2"/></clipPath></defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#bg)"/><rect width="{W}" height="{H}" fill="url(#glow)"/>{gridrects(W, H)}{sky}
<line class="sh" x1="330" y1="40" x2="390" y2="58" stroke="url(#trail)" stroke-width="2" stroke-linecap="round"/></g>
<text x="32" y="38" font-family="{MONO}" font-size="12" letter-spacing="3" fill="{A}">FIG. 05A · YEAR IN CODE</text>
<text x="32" y="86" font-family="{SERIF}" font-size="54" fill="{WARM}">{total:,}</text>
<text x="32" y="106" font-family="{MONO}" font-size="10.5" letter-spacing="1.5" fill="{MUTE}">CONTRIBUTIONS · LAST 12 MONTHS · {active} ACTIVE DAYS</text>
<g>{''.join(flat)}</g>
<g>{''.join(bld)}</g>
{call}
{tl}
<text x="628" y="334" font-family="{SERIF}" font-size="17" fill="{WARM}">Languages</text>
<text x="878" y="334" text-anchor="end" font-family="{MONO}" font-size="9.5" letter-spacing="1" fill="{DIM}">BY {esc(str(D.get('languages_by', 'repos')).upper())}</text>
<circle cx="{cx0}" cy="{cy0}" r="{r}" fill="none" stroke="#fff" stroke-opacity=".05" stroke-width="{sw}"/>
{ring}
<text x="{cx0}" y="{cy0 + 3}" text-anchor="middle" font-family="{SERIF}" font-size="21" fill="{WARM}">{nlang}</text>
<text x="{cx0}" y="{cy0 + 15}" text-anchor="middle" font-family="{MONO}" font-size="7.5" letter-spacing="1" fill="{MUTE}">LANGS</text>
{leg}
<text x="32" y="{H - 20}" font-family="{MONO}" font-size="10" letter-spacing="1.2" fill="{footcol}">{esc(foot)}</text>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="2" fill="none" stroke="{LN}" stroke-opacity=".5" stroke-width="1.4"/>{ticks(W, H, 0, 10)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# KOI POND (blueprint)
# ----------------------------------------------------------------------------
def plan_fish(empty, cols, rows):
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]

    def nb(u):
        for dx, dy in dirs:
            v = (u[0] + dx, u[1] + dy)
            if v in empty:
                yield v

    if not empty:
        return [], {}
    start = min(empty, key=lambda p: (p[0], p[1]))
    path, eaten, eat_idx = [start], {start}, {start: 0}
    cur = start
    while True:
        prev, dq, target = {cur: None}, deque([cur]), None
        while dq:
            u = dq.popleft()
            if u != cur and u not in eaten:
                target = u
                break
            for v in nb(u):
                if v not in prev:
                    prev[v] = u
                    dq.append(v)
        if target is None:
            break
        seg, u = [], target
        while u != cur:
            seg.append(u)
            u = prev[u]
        seg.reverse()
        for u in seg:
            path.append(u)
            if u not in eaten:
                eaten.add(u)
                eat_idx[u] = len(path) - 1
        cur = target
    prev, dq = {cur: None}, deque([cur])
    while dq:
        u = dq.popleft()
        if u == start:
            break
        for v in nb(u):
            if v not in prev:
                prev[v] = u
                dq.append(v)
    if start in prev and cur != start:
        seg, u = [], start
        while u != cur:
            seg.append(u)
            u = prev[u]
        path += list(reversed(seg))
    return path, eat_idx


def svg_fish(P, D):
    A = GOLD
    W, H = 900, 250
    wk, cells = grid_from_days(D["days"])
    days = D["days"]
    total = sum(x["count"] for x in days)
    active = sum(1 for x in days if x["count"] > 0)
    mx = max((c for _, c in cells.values()), default=1) or 1
    pitch = 15.9
    gx, gy = (W - wk * pitch) / 2 + 1, 62
    cs = 12.6
    empty = {(w, d) for (w, d), (_, c) in cells.items() if c <= 0}
    path, eat_idx = plan_fish(empty, wk, 7)
    dt_step = 0.17
    T = max(10.0, (len(path) + 4) * dt_step)

    lvlcol = {1: "#124a6e", 2: "#1b7fa8", 3: "#2fa4d6", 4: "#7be0ff"}
    grid, food = [], []
    for (w, d), (_, c) in sorted(cells.items()):
        x, y = gx + w * pitch, gy + d * pitch
        if c > 0:
            grid.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cs}" height="{cs}" rx="3" fill="{lvlcol[levels(c, mx)]}"/>')
        else:
            grid.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cs}" height="{cs}" rx="3" fill="#0a1b2e"/>')
            cx, cy = x + cs / 2, y + cs / 2
            if (w, d) in eat_idx:
                te = eat_idx[(w, d)] * dt_step
                a_ = te / T
                e_ = 0.25 / T
                b_ = min(max(a_ + 2 * e_, (T - 1.3) / T), 0.995)
                food.append(
                    f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="1.9" fill="{WARM}" opacity=".7">'
                    f'<animate attributeName="opacity" dur="{T:.2f}s" repeatCount="indefinite" '
                    f'keyTimes="0;{a_:.4f};{a_ + e_:.4f};{b_:.4f};1" values=".7;.7;0;0;.7"/></circle>')
            else:
                food.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="1.9" fill="{WARM}" opacity=".7"/>')

    pts = [(gx + w * pitch + cs / 2, gy + d * pitch + cs / 2) for (w, d) in path]
    vals = ";".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    flips, kts, last = [], [], 1
    n = len(pts)
    for i in range(1, n):
        dx = pts[i][0] - pts[i - 1][0]
        if abs(dx) > 0.1:
            s_ = 1 if dx > 0 else -1
            if s_ != last or not flips:
                flips.append(s_)
                kts.append((i - 1) / max(1, n - 1))
                last = s_
    if not flips or kts[0] > 0:
        flips.insert(0, 1)
        kts.insert(0, 0.0)
    flip_vals = ";".join(f"{v} 1" for v in flips)
    flip_kt = ";".join(f"{k:.5f}" for k in kts)

    OR = "#e0892b"
    fish = ""
    if pts:
        fish = f"""<g><animateTransform attributeName="transform" type="translate" dur="{T:.2f}s" repeatCount="indefinite" calcMode="linear" values="{vals}"/>
<g><animateTransform attributeName="transform" type="scale" dur="{T:.2f}s" repeatCount="indefinite" calcMode="discrete" keyTimes="{flip_kt}" values="{flip_vals}"/>
<g><animateTransform attributeName="transform" additive="sum" type="translate" values="0 0;0 -1.6;0 0" dur=".7s" repeatCount="indefinite"/>
<path d="M-9,0 L-23,-10 Q-18,0 -23,10 Z" fill="#ff9d3a"><animateTransform attributeName="transform" type="rotate" values="-14 -9 0;14 -9 0;-14 -9 0" dur=".45s" repeatCount="indefinite"/></path>
<ellipse cx="0" cy="0" rx="15" ry="9.5" fill="{WARM}"/>
<ellipse cx="-3" cy="-3" rx="6.5" ry="4" fill="{OR}"/><ellipse cx="6" cy="3.2" rx="3.6" ry="2.5" fill="{OR}"/>
<path d="M-4,-8.5 Q2,-18 9,-7.5 Z" fill="{OR}"/><path d="M0,4 Q-4,11 3,10 Z" fill="#ffb36b"/>
<circle cx="10" cy="-2.2" r="1.9" fill="#0a0a0a"/></g></g></g>"""

    rays = "".join(
        f'<polygon points="{x},0 {x + 70},0 {x + 20},{H} {x - 90},{H}" fill="{A}" opacity=".03"><animate attributeName="opacity" values=".015;.06;.015" dur="{6 + i}s" repeatCount="indefinite"/></polygon>'
        for i, x in enumerate((140, 400, 650)))
    rnd = random.Random(5)
    bubbles = ""
    for _ in range(11):
        bx = rnd.randint(30, W - 30)
        bubbles += (f'<circle cx="{bx}" cy="{H}" r="{rnd.uniform(1.6, 3.6):.1f}" fill="none" stroke="{GOLD2}" stroke-opacity=".4">'
                    f'<animate attributeName="cy" values="{H + 6};{rnd.randint(30, 60)}" dur="{rnd.uniform(9, 17):.1f}s" begin="{rnd.uniform(0, 9):.1f}s" repeatCount="indefinite"/>'
                    f'<animate attributeName="cx" values="{bx};{bx + 14};{bx - 8};{bx}" dur="{rnd.uniform(9, 17):.1f}s" repeatCount="indefinite"/></circle>')

    empty_n = len(empty)
    foot = (f"SAMPLE DATA · {active} ACTIVE DAYS · {total:,} CONTRIBUTIONS · {empty_n} EMPTY DAYS OF FOOD" if D["sample"] else
            f"{active} ACTIVE DAYS · {total:,} CONTRIBUTIONS · {empty_n} EMPTY DAYS OF FOOD")
    s = svg_open(W, H, "Contribution koi pond")
    s += f"""<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0a2a4a"/><stop offset="1" stop-color="#04101e"/></linearGradient>
{GRIDDEFS}<clipPath id="c"><rect width="{W}" height="{H}" rx="2"/></clipPath></defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#bg)"/>{gridrects(W, H)}{rays}{bubbles}</g>
<text x="32" y="38" font-family="{MONO}" font-size="12" letter-spacing="3" fill="{A}">FIG. 05B · KOI POND</text>
<text x="{W - 32}" y="38" text-anchor="end" font-family="{MONO}" font-size="10.5" letter-spacing="1.5" fill="{MUTE}">THE KOI ONLY EATS EMPTY DAYS. THE COMMITS STAY.</text>
{''.join(grid)}
{''.join(food)}
{fish}
<text x="32" y="{H - 24}" font-family="{MONO}" font-size="10.5" letter-spacing="1.2" fill="{A if D['sample'] else MUTE}">{esc(foot)}</text>
<text x="{W - 32}" y="{H - 24}" text-anchor="end" font-family="{MONO}" font-size="10.5" letter-spacing="1.5" fill="{DIM}">REFILLED DAILY</text>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="2" fill="none" stroke="{LN}" stroke-opacity=".5" stroke-width="1.4"/>{ticks(W, H, 0, 10)}
</svg>"""
    return s




# ----------------------------------------------------------------------------
# PROJECT CARD / DEMO BUTTONS  (assembly "FIG." cards)
# ----------------------------------------------------------------------------
def svg_project(P, pr, meta, idx):
    W, H = 440, 150
    GH = H + 10
    raw = textwrap.wrap(pr["desc"], 46)
    lines = raw[:2]
    if len(raw) > 2:
        lines[1] = lines[1].rstrip(".,; ")[:43] + "..."
    desc = "".join(f'<text x="22" y="{80 + i * 18}" font-family="{MONO}" font-size="12" fill="{MUTE}">{esc(l)}</text>' for i, l in enumerate(lines))
    bits = []
    if meta.get("language"):
        bits.append(meta["language"].upper())
    if meta.get("stars") is not None and meta:
        bits.append(f"{meta['stars']} STARS")
    metatxt = "  ·  ".join(bits)
    demo = bool(pr.get("demo"))
    live = ""
    if demo:
        live = (f'<circle cx="{W - 66}" cy="29" r="3.6" fill="#4ade80"><animate attributeName="opacity" values="1;.25;1" dur="1.8s" repeatCount="indefinite"/></circle>'
                f'<text x="{W - 18}" y="33" text-anchor="end" font-family="{MONO}" font-size="10" letter-spacing="2" fill="{MUTE}">LIVE</text>')
    d, e = sweep("p", W, H, begin=idx * 0.9, dur="7s", op=".12")
    s = svg_open(W, GH, f"Project {pr['name']}: {pr['desc']}")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{W}" height="{H}"/></clipPath>{d}</defs>
<g clip-path="url(#c)">{panel(W, H)}
<text x="{W - 14}" y="136" text-anchor="end" font-family="{MONO}" font-size="84" font-weight="800" fill="none" stroke="{LN}" stroke-opacity=".12">0{idx}</text>{e}</g>
<text x="22" y="32" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{YEL}">FIG. {idx:02d}</text>
<text x="22" y="58" font-family="{MONO}" font-size="19" font-weight="800" fill="{WARM}">{esc(pr['name'])}</text>
{live}{desc}
<rect x="22.5" y="112.5" width="70" height="26" fill="{YEL}"/>
<text x="57.5" y="129.5" text-anchor="middle" font-family="{MONO}" font-size="11" letter-spacing="2" font-weight="800" fill="{ONGOLD}">REPO</text>
{'<rect x="100.5" y="112.5" width="70" height="26" fill="none" stroke="' + YEL + '" stroke-width="1.4"/><text x="135.5" y="129.5" text-anchor="middle" font-family="' + MONO + '" font-size="11" letter-spacing="2" font-weight="800" fill="' + YEL + '">DEMO</text>' if demo else ''}
<text x="{W - 18}" y="130" text-anchor="end" font-family="{MONO}" font-size="9.5" letter-spacing="1.5" fill="{DIM}">{esc(metatxt)}</text>
{frame(W, H)}{ticks(W, H, 0, 9)}
</svg>"""
    return s


def svg_wide_button(P, label, idx, w=216, h=54, solid=False, sub=None):
    d, e = sweep(f"b{idx}", w, h, begin=idx * 0.7, dur="6s", op=".25")
    s = svg_open(w, h, label)
    fill = f'<rect width="{w}" height="{h}" fill="{YEL}"/>' if solid else f'<rect width="{w}" height="{h}" fill="#082038"/><rect width="{w}" height="{h}" fill="url(#g16)"/>'
    col = ONGOLD if solid else YEL
    s += f"""<defs>{GRIDDEFS}<clipPath id="c"><rect width="{w}" height="{h}"/></clipPath>{d}</defs>
<g clip-path="url(#c)">{fill}{e}</g>
<text x="{w / 2}" y="{h / 2 + 4}" text-anchor="middle" font-family="{MONO}" font-size="{10.5 if w < 250 else 12.5}" letter-spacing="{1.2 if w < 250 else 2.4}" font-weight="800" fill="{col}">[ {esc(label)} ]</text>
<rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="none" stroke="{YEL}" stroke-width="1.4" stroke-opacity="{'.0' if solid else '.9'}"/>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# YOUTUBE TEXT CARD
# ----------------------------------------------------------------------------
def svg_yt(P):
    y = P["youtube"]
    W, H = 560, 180
    tl = textwrap.wrap(y["title"], 34)[:2]
    dl = textwrap.wrap(y["desc"], 62)[:2]
    t = "".join(f'<text x="26" y="{68 + i * 25}" font-family="{MONO}" font-size="19" font-weight="800" fill="{WARM}">{esc(l)}</text>' for i, l in enumerate(tl))
    dy = 68 + (len(tl) - 1) * 25 + 26
    dd = "".join(f'<text x="26" y="{dy + i * 17}" font-family="{MONO}" font-size="11.5" fill="{MUTE}">{esc(l)}</text>' for i, l in enumerate(dl))
    by = dy + (len(dl) - 1) * 17 + 16
    d, e = sweep("y", W, H, begin=1, dur="8s", op=".12")
    s = svg_open(W, H, f"Latest video: {y['title']}")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{W}" height="{H}"/></clipPath>{d}</defs>
<g clip-path="url(#c)">{panel(W, H)}{e}</g>
<circle cx="32" cy="31" r="4" fill="#4ade80"><animate attributeName="opacity" values="1;.3;1" dur="2s" repeatCount="indefinite"/></circle>
<text x="46" y="35" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{YEL}">FIG. 07 · LATEST VIDEO</text>
{t}{dd}
<rect x="26.5" y="{by}.5" width="144" height="26" fill="{YEL}"/>
<text x="98.5" y="{by + 17.5}" text-anchor="middle" font-family="{MONO}" font-size="11" letter-spacing="2" font-weight="800" fill="{ONGOLD}">WATCH NOW &#8594;</text>
{frame(W, H)}{ticks(W, H, 0, 9)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# ORGANIZATION
# ----------------------------------------------------------------------------
def svg_org(P):
    o = P["org"]
    W, H = 900, 150
    pw = int((len(o["name"]) + 11) * 10.3 + 40)
    s = svg_open(W, H, f"Organization {o['name']}: {o['tagline']}")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{W}" height="{H}"/></clipPath></defs>
<g clip-path="url(#c)">{panel(W, H)}
<circle cx="450" cy="75" r="60" fill="none" stroke="{LN}" stroke-opacity=".25" stroke-dasharray="3 6"><animateTransform attributeName="transform" type="rotate" from="0 450 75" to="360 450 75" dur="40s" repeatCount="indefinite"/></circle>
<circle cx="450" cy="75" r="96" fill="none" stroke="{LN}" stroke-opacity=".15" stroke-dasharray="2 8"><animateTransform attributeName="transform" type="rotate" from="360 450 75" to="0 450 75" dur="60s" repeatCount="indefinite"/></circle></g>
<rect x="{450 - pw / 2:.1f}" y="22.5" width="{pw}" height="28" fill="{YEL}"/>
<text x="450" y="41.5" text-anchor="middle" font-family="{MONO}" font-size="12.5" font-weight="800" letter-spacing="3" fill="{ONGOLD}">ASSEMBLY · {esc(o['name'].upper())}</text>
<text x="450" y="90" text-anchor="middle" font-family="{MONO}" font-size="23" font-weight="800" fill="{WARM}">{esc(o['tagline'])}</text>
<text x="450" y="121" text-anchor="middle" font-family="{MONO}" font-size="12.5" fill="{MUTE}">{esc(o['desc'])}</text>
{frame(W, H)}{ticks(W, H, 0, 10)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# QUOTE + FOOTER
# ----------------------------------------------------------------------------
def svg_quote(P, D):
    qs = P["quotes"]
    day = dt.date.fromisoformat(D["updated"]).toordinal()
    q = qs[day % len(qs)]
    W = 900
    lines = textwrap.wrap("NOTE 1:  \u201c" + q["q"] + "\u201d", 78)
    y0 = 44
    ay = y0 + (len(lines) - 1) * 24 + 30
    H = ay + 24
    t = "".join(f'<text x="450" y="{y0 + i * 24}" text-anchor="middle" font-family="{MONO}" font-size="15.5" fill="{WARM}">{esc(l)}</text>' for i, l in enumerate(lines))
    s = svg_open(W, H, f"Developer quote: {q['q']} - {q['a']}")
    s += f"""<defs>{panel_bg()}</defs>{panel(W, H)}
{t}
<text x="450" y="{ay}" text-anchor="middle" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{YEL}">&#8212; {esc(q['a'].upper())}</text>
{frame(W, H, 2, ".35")}
</svg>"""
    return s


def svg_footer(P):
    W, H = 900, 64
    s = svg_open(W, H, "Footer")
    s += f"""<path d="M30 20H870" stroke="{LN}" stroke-opacity=".6" stroke-dasharray="5 5" fill="none"><animate attributeName="stroke-dashoffset" values="10;0" dur="1.4s" repeatCount="indefinite"/></path>
<path d="M30 13V27M870 13V27" stroke="{YEL}" stroke-width="1.5"/>
<text x="450" y="48" text-anchor="middle" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{MUTE}">END OF DRAWING  ·  YOGENDRA BHANGE  ·  HANDCRAFTED SVG  ·  REFRESHED DAILY</text>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# README
# ----------------------------------------------------------------------------
def readme(P, D):
    u = P["username"]

    def img(name, alt, w="100%"):
        return f'<img src="assets/{name}" alt="{esc(alt)}" width="{w}"/>'

    def link(url, inner):
        return f'<a href="{esc(url)}">{inner}</a>'

    contacts = "\n".join("  " + link(c["url"], img(f"contact-{i + 1}.svg", f"{c['label']}: {c['name']}", "24%")) for i, c in enumerate(P["contacts"]))
    certs = "\n".join("  " + link(c["url"], img(f"cert-{i + 1}.svg", f"{c['title']} - {c['issuer']}", "32.6%")) for i, c in enumerate(P["certifications"]))
    projs = "\n".join("  " + link(p["repo"], img(f"project-{i + 1}.svg", f"{p['name']}: {p['desc']}", "49%")) for i, p in enumerate(P["projects"]))
    demos = [(i, p) for i, p in enumerate(P["projects"]) if p.get("demo")]
    demo_html = "\n".join("  " + link(p["demo"], img(f"demo-{i + 1}.svg", f"Live demo: {p['name']}", "24%")) for i, p in demos)
    conn = "\n".join("  " + link(c["url"], img(f"connect-{i + 1}.svg", f"{c['label']}: {c['value']}", "24%")) for i, c in enumerate(P["connect"]))
    badges = "\n".join(
        f'  <img src="assets/badges/{badge_file(n, t)}" alt="{esc(n)} ({t})" title="{esc(n)} - {t.capitalize()}" width="13%"/>'
        for n, t in P["achievements"])
    y = P["youtube"]
    thumb = f'https://img.youtube.com/vi/{y["id"]}/mqdefault.jpg'
    sec = lambda n, name, alt: f'<div align="center">\n  {img(name, alt)}\n</div>\n'
    return f"""<div align="center">
  {img('hero.svg', P['name'] + ' - ' + P['tagline_lines'][1].replace('  ', ' '))}
</div>

<div align="center">
{contacts}
</div>

<div align="center">
  {img('metrics.svg', 'Profile stars and profile views')}
</div>

{sec(2, 'section-2.svg', 'GitHub Achievements')}
<div align="center">
  {img('ach-top.svg', '')}
</div>
<div align="center">
{badges}
</div>
<div align="center">
  {img('ach-bottom.svg', str(len(P['achievements'])) + ' GitHub achievements unlocked')}
</div>

{sec(3, 'section-3.svg', 'Certifications')}
<div align="center">
{certs}
</div>

{sec(4, 'section-4.svg', 'Tech Stack')}
<div align="center">
  {img('stack.svg', 'Tech stack: ' + ', '.join(i for _, g in P['stack'] for i in g))}
</div>

{sec(5, 'section-5.svg', 'GitHub Highlights')}
<div align="center">
  {img('streak.svg', 'Contribution totals and streaks')}
  {img('city.svg', '3D city of my GitHub contributions over the last 12 months, with stats and top languages')}
  {img('fish.svg', 'Koi pond: the koi only eats the empty days of my contribution graph')}
</div>

{sec(6, 'section-6.svg', 'Featured Projects')}
<div align="center">
{projs}
</div>

<div align="center">
{demo_html}
  {link(P['view_all_url'], img('view-all.svg', 'View all projects', '24%'))}
</div>

{sec(7, 'section-7.svg', 'Latest YouTube Video')}
<div align="center">
  <a href="{esc(y['url'])}"><img src="{thumb}" alt="Video thumbnail: {esc(y['title'])}" width="35%"/></a>
  {link(y['url'], img('youtube.svg', 'Latest video: ' + y['title'], '63%'))}
</div>

{sec(8, 'section-8.svg', 'Organization')}
<div align="center">
  {link(P['org']['url'], img('org.svg', 'Organization ' + P['org']['name'] + ': ' + P['org']['tagline']))}
</div>

{sec(9, 'section-9.svg', "Let's Connect")}
<div align="center">
{conn}
</div>

<div align="center">
  {img('quote.svg', 'Developer quote of the day')}
</div>

<div align="center">
  {img('footer.svg', 'Footer')}
</div>
"""


# ----------------------------------------------------------------------------
# MAIN
# ----------------------------------------------------------------------------
def main():
    argv = sys.argv[1:]
    P = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    login = P["username"]

    if "--fetch" in argv:
        D = fetch_real(login, P)
        DATA.parent.mkdir(exist_ok=True)
        DATA.write_text(json.dumps(D, indent=1), encoding="utf-8")
        print(f"[fetch] saved {DATA.relative_to(ROOT)}")
    elif "--demo" in argv or not DATA.exists():
        D = sample_data(login)
        print("[build] using SAMPLE data (run with --fetch for real data)")
    else:
        D = json.loads(DATA.read_text(encoding="utf-8"))
        print("[build] using data/stats.json (updated %s)" % D.get("updated"))

    ASSETS.mkdir(exist_ok=True)
    for old in ASSETS.glob("*.svg"):
        old.unlink()

    def w(name, content):
        (ASSETS / name).write_text(content, encoding="utf-8")

    w("hero.svg", svg_hero(P))
    for i, c in enumerate(P["contacts"], 1):
        w(f"contact-{i}.svg", svg_tile(P, c["label"], c["name"], i))
    w("metrics.svg", svg_metrics(P, D))
    titles = {2: "GitHub Achievements", 3: "Certifications", 4: "Tech Stack", 5: "GitHub Highlights",
              6: "Featured Projects", 7: "Latest YouTube Video", 8: "Organization", 9: "Let's Connect"}
    for n, t in titles.items():
        w(f"section-{n}.svg", svg_section(P, n, t))
    w("ach-top.svg", svg_ach_rule(P))
    w("ach-bottom.svg", svg_ach_caption(P))
    for i, c in enumerate(P["certifications"], 0):
        w(f"cert-{i + 1}.svg", svg_cert(P, i, c))
    w("stack.svg", svg_stack(P))
    w("streak.svg", svg_streak(P, D))
    w("city.svg", svg_city(P, D))
    w("fish.svg", svg_fish(P, D))
    meta_all = D.get("project_meta", {})
    for i, p in enumerate(P["projects"], 1):
        w(f"project-{i}.svg", svg_project(P, p, meta_all.get(p["name"], {}), i))
        if p.get("demo"):
            w(f"demo-{i}.svg", svg_wide_button(P, f"DEMO · {p['name'].upper()}", i))
    w("view-all.svg", svg_wide_button(P, "VIEW ALL PROJECTS ->", 9, solid=True))
    w("youtube.svg", svg_yt(P))
    w("org.svg", svg_org(P))
    for i, c in enumerate(P["connect"], 1):
        w(f"connect-{i}.svg", svg_tile(P, c["label"], c["value"], i + 4, vsize=14 if len(c["value"]) > 18 else 18))
    w("quote.svg", svg_quote(P, D))
    w("footer.svg", svg_footer(P))
    (ROOT / "README.md").write_text(readme(P, D), encoding="utf-8")
    print(f"[build] wrote README.md and {len(list(ASSETS.glob('*.svg')))} SVGs")


if __name__ == "__main__":
    main()
