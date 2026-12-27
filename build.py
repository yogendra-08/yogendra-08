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
# THEME: OBSIDIAN GOLD  (black, gold hairlines, serif italic)
# ----------------------------------------------------------------------------
SANS = "'Helvetica Neue',Helvetica,Arial,'Liberation Sans',system-ui,sans-serif"
SERIF = "Georgia,'Times New Roman','DejaVu Serif',serif"

BG = "#060504"
WARM = "#f3ead8"      # warm ivory
MUTE = "#9a8e75"
DIM = "#6b6250"
GOLD = "#d6ad4a"
GOLD2 = "#f3dc92"
GOLD3 = "#8a6a1d"
ONGOLD = "#120d04"
LINE = "#d6ad4a"
RAMP = ["#d6ad4a", "#a98530", "#7c6122", "#554219", "#372c12", "#2d2c2a"]

REDUCED = "@media (prefers-reduced-motion: reduce){*{animation:none!important}}"


def svg_open(w, h, label, css=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{esc(label)}"><title>{esc(label)}</title>'
            f"<style>{css}{REDUCED}</style>")


def _hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def heat(v):
    """0..1 -> dark bronze -> gold -> pale gold."""
    v = max(0.0, min(1.0, v))
    if v < .5:
        a, b, t = (70, 42, 8), (214, 160, 44), v / .5
    else:
        a, b, t = (214, 160, 44), (255, 238, 178), (v - .5) / .5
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


def frame(W, H, r, op=".32"):
    return f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="{r}" fill="none" stroke="{GOLD}" stroke-opacity="{op}"/>'


def panel_bg(id_="pbg"):
    return (f'<linearGradient id="{id_}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0d0a06"/>'
            f'<stop offset="1" stop-color="#17110a"/></linearGradient>')


GOLD_GRAD = (f'<linearGradient id="gold" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff2bf"/>'
             f'<stop offset=".55" stop-color="{GOLD}"/><stop offset="1" stop-color="{GOLD3}"/></linearGradient>')


def sweep(id_, W, H, begin, dur="6.5s", w=80, op=".22"):
    """A soft gold light sweep; returns (defs, element)."""
    d = (f'<linearGradient id="{id_}g" x1="0" x2="1"><stop offset="0" stop-color="{GOLD}" stop-opacity="0"/>'
         f'<stop offset=".5" stop-color="{GOLD2}" stop-opacity="{op}"/><stop offset="1" stop-color="{GOLD}" stop-opacity="0"/></linearGradient>')
    e = (f'<rect x="-{w + 30}" width="{w}" height="{H}" fill="url(#{id_}g)" transform="skewX(-20)">'
         f'<animate attributeName="x" values="-{w + 30};{W + 60};{W + 60}" keyTimes="0;.4;1" dur="{dur}" begin="{begin}s" repeatCount="indefinite"/></rect>')
    return d, e


# ----------------------------------------------------------------------------
# HERO
# ----------------------------------------------------------------------------
def svg_hero(P):
    W, H = 900, 400
    rnd = random.Random(21)
    name = P["name"]
    # pills, centred
    pills = P["pills"]
    widths = [int(len(t) * 8.4 + 36) for t in pills]
    gap = 12
    x = (W - (sum(widths) + gap * (len(widths) - 1))) / 2
    pill_svg = ""
    for i, (t, wpx) in enumerate(zip(pills, widths)):
        if i == 0:
            pill_svg += (f'<rect x="{x:.1f}" y="338" width="{wpx}" height="30" rx="3" fill="{GOLD}"/>'
                         f'<text x="{x + wpx / 2:.1f}" y="358" text-anchor="middle" font-family="{MONO}" font-size="13" font-weight="800" fill="{ONGOLD}">{esc(t)}</text>')
        else:
            pill_svg += (f'<rect x="{x:.1f}" y="338" width="{wpx}" height="30" rx="3" fill="#fff" fill-opacity=".03" stroke="{GOLD}" stroke-opacity=".5"/>'
                         f'<text x="{x + wpx / 2:.1f}" y="358" text-anchor="middle" font-family="{MONO}" font-size="13" font-weight="700" letter-spacing="1" fill="{WARM}">{esc(t)}</text>')
        x += wpx + gap

    corners = ""
    for cx, cy, sx, sy in ((22, 22, 1, 1), (W - 22, 22, -1, 1), (22, H - 22, 1, -1), (W - 22, H - 22, -1, -1)):
        corners += (f'<path d="M {cx},{cy + 22 * sy} L {cx},{cy} L {cx + 22 * sx},{cy}" fill="none" stroke="{GOLD}" stroke-opacity=".7" stroke-width="1.2"/>')

    s = svg_open(W, H, f"{name} - hero")
    s += f"""<defs>{GOLD_GRAD}
<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#17110a"/><stop offset=".5" stop-color="#0a0805"/><stop offset="1" stop-color="#050403"/></linearGradient>
<radialGradient id="halo" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="{GOLD}" stop-opacity=".34"/><stop offset="1" stop-color="{GOLD}" stop-opacity="0"/></radialGradient>
<radialGradient id="sph" cx=".34" cy=".28" r=".95"><stop offset="0" stop-color="#5f584a"/><stop offset=".3" stop-color="#1c1810"/><stop offset=".7" stop-color="#070605"/><stop offset="1" stop-color="#000"/></radialGradient>
<radialGradient id="rimA" cx=".1" cy=".82" r=".62"><stop offset="0" stop-color="{GOLD}" stop-opacity=".85"/><stop offset=".6" stop-color="{GOLD}" stop-opacity=".15"/><stop offset="1" stop-color="{GOLD}" stop-opacity="0"/></radialGradient>
<radialGradient id="rimB" cx=".86" cy=".14" r=".62"><stop offset="0" stop-color="{GOLD}" stop-opacity=".8"/><stop offset=".6" stop-color="{GOLD}" stop-opacity=".12"/><stop offset="1" stop-color="{GOLD}" stop-opacity="0"/></radialGradient>
<linearGradient id="beam" x1="0" x2="1"><stop offset="0" stop-color="{GOLD}" stop-opacity="0"/><stop offset=".5" stop-color="{GOLD2}" stop-opacity=".12"/><stop offset="1" stop-color="{GOLD}" stop-opacity="0"/></linearGradient>
<linearGradient id="sh" gradientUnits="userSpaceOnUse" x1="-300" y1="0" x2="0" y2="0">
<stop offset="0" stop-color="#d6ad4a"/><stop offset=".35" stop-color="#d6ad4a"/><stop offset=".5" stop-color="#fff6d0"/><stop offset=".65" stop-color="#d6ad4a"/><stop offset="1" stop-color="#d6ad4a"/>
<animate attributeName="x1" values="-300;760" dur="7s" repeatCount="indefinite"/><animate attributeName="x2" values="0;1060" dur="7s" repeatCount="indefinite"/></linearGradient>
<linearGradient id="nm" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff2bf" stop-opacity=".0"/><stop offset=".45" stop-color="#000" stop-opacity=".0"/><stop offset="1" stop-color="#5a4210" stop-opacity=".55"/></linearGradient>
<linearGradient id="ln" x1="0" x2="1"><stop offset="0" stop-color="{GOLD}" stop-opacity="0"/><stop offset="1" stop-color="{GOLD}"/></linearGradient>
<filter id="blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="40"/></filter>
<filter id="bb" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="12"/></filter>
<clipPath id="card"><rect width="{W}" height="{H}" rx="6"/></clipPath></defs>
<g clip-path="url(#card)">
<rect width="{W}" height="{H}" fill="url(#bg)"/>
<circle cx="450" cy="40" r="260" fill="url(#halo)"><animate attributeName="r" values="240;280;240" dur="7s" repeatCount="indefinite"/></circle>
<polygon points="0,0 120,0 520,400 400,400" fill="url(#beam)" filter="url(#bb)"><animateTransform attributeName="transform" type="translate" values="-380 0;760 0;760 0" keyTimes="0;.6;1" dur="12s" repeatCount="indefinite"/></polygon>
{dust(rnd, W, H, 34)}
<g><animateTransform attributeName="transform" type="translate" values="0 0;0 9;0 0" dur="9s" repeatCount="indefinite"/>
<circle cx="842" cy="52" r="112" fill="url(#sph)"/><circle cx="842" cy="52" r="112" fill="url(#rimA)"/>
<ellipse cx="808" cy="14" rx="40" ry="16" fill="#fff" opacity=".14" transform="rotate(-30 808 14)" filter="url(#bb)"/></g>
<g><animateTransform attributeName="transform" type="translate" values="0 0;0 -8;0 0" dur="10s" repeatCount="indefinite"/>
<circle cx="52" cy="372" r="88" fill="url(#sph)"/><circle cx="52" cy="372" r="88" fill="url(#rimB)"/></g>
<text x="450" y="86" text-anchor="middle" font-family="{MONO}" font-size="12.5" letter-spacing="7" fill="{GOLD}">{esc(P['eyebrow'])}</text>
<text x="450" y="196" text-anchor="middle" font-family="{SERIF}" font-size="100" font-style="italic" fill="url(#sh)" textLength="700" lengthAdjust="spacingAndGlyphs">{esc(name)}</text>
<g transform="translate(450 232)"><rect x="-190" y="-.5" width="170" height="1" fill="url(#ln)"/><rect x="20" y="-.5" width="170" height="1" fill="url(#ln)" transform="translate(210 0) scale(-1 1)"/>
<g transform="rotate(45)"><rect x="-5" y="-5" width="10" height="10" fill="{GOLD}"><animate attributeName="opacity" values="1;.4;1" dur="3s" repeatCount="indefinite"/></rect></g></g>
<text x="450" y="280" text-anchor="middle" font-family="{SERIF}" font-size="22" font-style="italic" fill="{WARM}" xml:space="preserve">{esc(P['tagline_lines'][0])}</text>
<text x="450" y="312" text-anchor="middle" font-family="{SERIF}" font-size="22" font-style="italic" fill="{WARM}" xml:space="preserve">{esc(P['tagline_lines'][1])}</text>
{pill_svg}
{corners}
</g>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="6" fill="none" stroke="{GOLD}" stroke-opacity=".4"/>
<rect x="9.5" y="9.5" width="{W - 19}" height="{H - 19}" rx="3" fill="none" stroke="{GOLD}" stroke-opacity=".14"/>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# SECTION HEADING
# ----------------------------------------------------------------------------
def svg_section(P, idx, title):
    W, H = 900, 66
    half = len(title) * 7.4 + 54
    xl, xr = 450 - half, 450 + half
    s = svg_open(W, H, title)
    s += f"""<defs><linearGradient id="l1" x1="0" x2="1"><stop offset="0" stop-color="{GOLD}" stop-opacity="0"/><stop offset="1" stop-color="{GOLD}"/></linearGradient>
<linearGradient id="l2" x1="1" x2="0"><stop offset="0" stop-color="{GOLD}" stop-opacity="0"/><stop offset="1" stop-color="{GOLD}"/></linearGradient>
<linearGradient id="gl" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff6d0"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>
<rect x="{max(30, xl - 190):.1f}" y="32" width="{min(190, xl - 30):.1f}" height="1" fill="url(#l1)"/>
<rect x="{xr:.1f}" y="32" width="{min(190, 870 - xr):.1f}" height="1" fill="url(#l2)"/>
<rect x="{xr - 10:.1f}" y="31" width="40" height="3" fill="url(#gl)" opacity=".9"><animate attributeName="x" values="{xr:.1f};{min(xr + 150, 840):.1f};{xr:.1f}" dur="6s" repeatCount="indefinite"/></rect>
<text x="450" y="43" text-anchor="middle" font-family="{SERIF}" font-size="31" font-style="italic" fill="{WARM}"><tspan font-family="{MONO}" font-size="12" letter-spacing="4" fill="{GOLD}" font-style="normal">{idx:02d}  </tspan>{esc(title)}</text>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# CONTACT TILE (top row) + CONNECT TILE
# ----------------------------------------------------------------------------
def svg_tile(P, label, value, idx, w=216, h=78, vsize=20, vfont=None):
    vfont = vfont or SERIF
    d, e = sweep(f"t{idx}", w, h, begin=idx * 0.8)
    s = svg_open(w, h, f"{label}: {value}")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{w}" height="{h}" rx="6"/></clipPath>{d}</defs>
<g clip-path="url(#c)"><rect width="{w}" height="{h}" fill="url(#pbg)"/>{e}</g>
<text x="18" y="30" font-family="{MONO}" font-size="11" letter-spacing="3" fill="{MUTE}">{esc(label)}</text>
<text x="18" y="{h - 20}" font-family="{vfont}" font-size="{vsize}" fill="{WARM}">{esc(value)}</text>
<circle cx="{w - 26}" cy="24" r="12" fill="none" stroke="{GOLD}" stroke-opacity=".8"><animate attributeName="stroke-opacity" values=".9;.3;.9" dur="2.8s" repeatCount="indefinite"/></circle>
<text x="{w - 26}" y="28" text-anchor="middle" font-family="{MONO}" font-size="12" font-weight="800" fill="{GOLD}">-&gt;</text>
{frame(w, h, 6)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# METRICS (profile stars / profile views)
# ----------------------------------------------------------------------------
def svg_metrics(P, D):
    W, H = 900, 78
    stars = "-" if D["sample"] else f"{D['stars']:,}"
    views = f"{P['profile_views']:,}"
    s = svg_open(W, H, "Profile stars and views")
    s += f"""<defs>{panel_bg()}</defs>"""
    for i, (lab, val) in enumerate((("PROFILE STARS", stars), ("PROFILE VIEWS", views))):
        x = i * 456
        s += (f'<rect x="{x}" y="0" width="444" height="{H}" rx="6" fill="url(#pbg)"/>'
              f'<rect x="{x + .5}" y=".5" width="443" height="{H - 1}" rx="6" fill="none" stroke="{GOLD}" stroke-opacity=".3"/>'
              f'<text x="{x + 24}" y="44" font-family="{MONO}" font-size="12" letter-spacing="3" fill="{MUTE}">{lab}</text>'
              f'<text x="{x + 420}" y="50" text-anchor="end" font-family="{SANS}" font-size="30" font-weight="800" fill="{GOLD}">{val}</text>')
    s += "</svg>"
    return s


# ----------------------------------------------------------------------------
# ACHIEVEMENTS
# ----------------------------------------------------------------------------
TIER = {"default": ("#f3dc92", "#d6ad4a"), "bronze": ("#e7b184", "#a8622b"),
        "silver": ("#f4f6f9", "#98a1ad"), "gold": ("#fff1a8", "#d9a514")}


def ach_icon(name):
    ink = ONGOLD
    n = name.lower()
    if n == "yolo":
        pts = []
        for k in range(10):
            r = 13 if k % 2 == 0 else 5.4
            a = -math.pi / 2 + k * math.pi / 5
            pts.append(f"{r * math.cos(a):.1f},{r * math.sin(a):.1f}")
        return f'<polygon points="{" ".join(pts)}" fill="{ink}"/>'
    if n == "quickdraw":
        return f'<path d="M-10,-9 L-1,0 L-10,9 M2,-9 L11,0 L2,9" fill="none" stroke="{ink}" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/>'
    if n == "starstruck":
        return f'<path d="M0,-14 L3.4,-3.4 L14,0 L3.4,3.4 L0,14 L-3.4,3.4 L-14,0 L-3.4,-3.4Z" fill="{ink}"/>'
    if n == "pull shark":
        return f'<path d="M-12,9 Q-8,-12 10,-12 Q4,-4 12,9 Q0,3 -12,9Z" fill="{ink}"/>'
    if n == "galaxy brain":
        return (f'<circle r="4.6" fill="{ink}"/><circle r="10.5" fill="none" stroke="{ink}" stroke-width="2"/>'
                f'<ellipse rx="14" ry="5" fill="none" stroke="{ink}" stroke-width="1.8" transform="rotate(-28)"/>')
    return (f'<path d="M0,0 C-4,-8 -14,-8 -14,0 C-14,8 -4,8 0,0 C4,-8 14,-8 14,0 C14,8 4,8 0,0Z" fill="none" '
            f'stroke="{ink}" stroke-width="3.2" stroke-linejoin="round"/>')


def svg_achievements(P):
    ach = P["achievements"]
    cols = 7
    cw, ch, gap = 120, 124, 10
    rows = math.ceil(len(ach) / cols)
    W = 900
    H = rows * ch + (rows - 1) * gap + 36
    defs = "".join(
        f'<linearGradient id="t-{k}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>'
        for k, (a, b) in TIER.items())
    cells = ""
    for i, (name, tier) in enumerate(ach):
        cx0 = (i % cols) * (cw + gap)
        cy0 = (i // cols) * (ch + gap)
        mx, my = cx0 + cw / 2, cy0 + 44
        sh_begin = 1.0 + (i % 7) * 0.5 + (i // 7) * 1.5
        cells += (f'<g><rect x="{cx0}" y="{cy0}" width="{cw}" height="{ch}" rx="6" fill="url(#pbg)"/>'
                  f'<rect x="{cx0 + .5}" y="{cy0 + .5}" width="{cw - 1}" height="{ch - 1}" rx="6" fill="none" stroke="{GOLD}" stroke-opacity=".28"/>'
                  f'<g transform="translate({mx} {my})"><animateTransform attributeName="transform" additive="sum" type="translate" values="0 0;0 -2.5;0 0" dur="{4 + (i % 4) * .6:.1f}s" begin="{(i % 5) * .4:.1f}s" repeatCount="indefinite"/>'
                  f'<polygon points="0,-30 26,-15 26,15 0,30 -26,15 -26,-15" fill="url(#t-{tier})"/>'
                  f'<g clip-path="url(#hx)"><rect x="-40" y="-40" width="14" height="80" fill="#fff" opacity=".5" transform="skewX(-20)"><animate attributeName="x" values="-50;50;50" keyTimes="0;.25;1" dur="7s" begin="{sh_begin:.1f}s" repeatCount="indefinite"/></rect></g>'
                  f'{ach_icon(name)}</g>'
                  f'<text x="{mx}" y="{cy0 + 92}" text-anchor="middle" font-family="{SANS}" font-size="10.8" font-weight="700" fill="{WARM}">{esc(name)}</text>'
                  f'<text x="{mx}" y="{cy0 + 108}" text-anchor="middle" font-family="{MONO}" font-size="9" letter-spacing="2" fill="{MUTE}">{tier.upper()}</text></g>')
    s = svg_open(W, H, f"{len(ach)} GitHub achievements")
    s += f"""<defs>{panel_bg()}{defs}<clipPath id="hx"><polygon points="0,-30 26,-15 26,15 0,30 -26,15 -26,-15"/></clipPath></defs>
{cells}
<text x="450" y="{H - 10}" text-anchor="middle" font-family="{MONO}" font-size="11" letter-spacing="3" fill="{MUTE}">{len(ach)} BADGES UNLOCKED</text>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# CERTIFICATION CARD
# ----------------------------------------------------------------------------
def svg_cert(P, i, c):
    W, H = 290, 124
    GH = H + 10
    lines = textwrap.wrap(c["title"], 33)[:2]
    t = "".join(f'<text x="20" y="{62 + k * 20}" font-family="{SERIF}" font-size="15.5" fill="{WARM}">{esc(l)}</text>' for k, l in enumerate(lines))
    d, e = sweep(f"c{i}", W, H, begin=0.7 * (i % 3) + 0.4 * (i // 3), dur="7s", op=".16")
    s = svg_open(W, GH, f"Certification: {c['title']} ({c['issuer']})")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{W}" height="{H}" rx="6"/></clipPath>{d}</defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#pbg)"/>{e}</g>
<text x="20" y="32" font-family="{MONO}" font-size="11" letter-spacing="3" fill="{GOLD}">{i + 1:02d}</text>
{t}
<text x="20" y="{H - 16}" font-family="{MONO}" font-size="10.5" letter-spacing="2" fill="{MUTE}">{esc(c['issuer'].upper())}</text>
<text x="{W - 18}" y="{H - 16}" text-anchor="end" font-family="{MONO}" font-size="10.5" letter-spacing="2" font-weight="800" fill="{GOLD}">VERIFY -&gt;</text>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="6" fill="none" stroke="{GOLD}" stroke-opacity=".28"/>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# TECH STACK
# ----------------------------------------------------------------------------
def svg_stack(P):
    W = 900
    y = 28
    out = ""
    k = 0
    for label, items in P["stack"]:
        out += f'<text x="30" y="{y + 21}" font-family="{MONO}" font-size="11" letter-spacing="3" fill="{GOLD}">{esc(label.upper())}</text>'
        x = 190
        for it in items:
            wpx = int(len(it) * 8.4 + 36)
            if x + wpx > W - 26:
                x, y = 190, y + 40
            out += (f'<g><animateTransform attributeName="transform" type="translate" values="0 0;0 -2;0 0" dur="{3.4 + (k % 5) * .5:.1f}s" begin="{(k % 7) * .3:.1f}s" repeatCount="indefinite"/>'
                    f'<rect x="{x}" y="{y}" width="{wpx}" height="30" rx="3" fill="#fff" fill-opacity=".03" stroke="{GOLD}" stroke-opacity=".32"/>'
                    f'<circle cx="{x + 16}" cy="{y + 15}" r="3.2" fill="{GOLD}"/>'
                    f'<text x="{x + 28}" y="{y + 19.5}" font-family="{MONO}" font-size="11.5" font-weight="700" letter-spacing="1" fill="{WARM}">{esc(it)}</text></g>')
            x += wpx + 8
            k += 1
        y += 46
    H = y + 12
    s = svg_open(W, H, "Tech stack")
    d, e = sweep("st", W, H, begin=1, dur="9s", w=120, op=".08")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{W}" height="{H}" rx="6"/></clipPath>{d}</defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#pbg)"/>{e}</g>
{out}
{frame(W, H, 6)}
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
    s = svg_open(W, H, "Contribution streak stats")
    s += f"<defs>{panel_bg()}</defs>"
    s += f'<rect width="{W}" height="{H}" rx="6" fill="url(#pbg)"/>'
    for i, (lab, val, sub) in enumerate(cols):
        cx = 150 + i * 300
        if i:
            s += f'<rect x="{i * 300}" y="20" width="1" height="{H - 40}" fill="{GOLD}" fill-opacity=".25"/>'
        s += (f'<g opacity="0"><animate attributeName="opacity" values="0;1" dur=".8s" begin="{.2 + i * .25:.2f}s" fill="freeze"/>'
              f'<text x="{cx}" y="34" text-anchor="middle" font-family="{MONO}" font-size="11" letter-spacing="3" fill="{MUTE}">{lab}</text>'
              f'<text x="{cx}" y="80" text-anchor="middle" font-family="{SANS}" font-size="42" font-weight="800" fill="{WARM}">{val}</text>'
              f'<text x="{cx}" y="104" text-anchor="middle" font-family="{MONO}" font-size="11" fill="{GOLD}">{sub}</text></g>')
    s += frame(W, H, 6) + "</svg>"
    return s


# ----------------------------------------------------------------------------
# 3D CITY (gold)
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
            flat.append(f'<polygon points="{x:.1f},{yc - b:.1f} {x + a:.1f},{yc:.1f} {x:.1f},{yc + b:.1f} {x - a:.1f},{yc:.1f}" fill="#0e0c08" stroke="#201b11" stroke-width=".6"/>')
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
                f'<rect x="{bxl:.1f}" y="{byl:.1f}" width="170" height="44" rx="5" fill="#000" fill-opacity=".85" stroke="{A}" stroke-opacity=".8"/>'
                f'<text x="{bxl + 12:.1f}" y="{byl + 18:.1f}" font-family="{MONO}" font-size="10" letter-spacing="1.5" fill="{A}">BEST DAY · {esc(fmt_date(bdate).upper())}</text>'
                f'<text x="{bxl + 12:.1f}" y="{byl + 36:.1f}" font-family="{SERIF}" font-size="15" font-style="italic" fill="{WARM}">{bcount} contributions</text>')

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
           ".w{fill:#fff3c4;opacity:0;animation:wave 9s linear infinite}"
           "@keyframes wave{0%{opacity:0}3.5%{opacity:.7}9%{opacity:0}100%{opacity:0}}"
           ".sh{animation:shoot 11s linear infinite;opacity:0}"
           "@keyframes shoot{0%{transform:translate(0,0);opacity:0}4%{opacity:1}14%{transform:translate(270px,96px);opacity:0}100%{transform:translate(270px,96px);opacity:0}}")
    s = svg_open(W, H + 12, "3D contribution city", css=css)
    s += f"""<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#050403"/><stop offset=".65" stop-color="#0b0805"/><stop offset="1" stop-color="#18110a"/></linearGradient>
<radialGradient id="glow" cx=".42" cy=".78" r=".6"><stop offset="0" stop-color="{A}" stop-opacity=".2"/><stop offset="1" stop-color="{A}" stop-opacity="0"/></radialGradient>
<linearGradient id="trail" x1="0" x2="1"><stop offset="0" stop-color="{A}" stop-opacity="0"/><stop offset="1" stop-color="#fff"/></linearGradient>
<clipPath id="c"><rect width="{W}" height="{H}" rx="8"/></clipPath></defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#bg)"/><rect width="{W}" height="{H}" fill="url(#glow)"/>{sky}
<line class="sh" x1="330" y1="40" x2="390" y2="58" stroke="url(#trail)" stroke-width="2" stroke-linecap="round"/></g>
<text x="32" y="38" font-family="{MONO}" font-size="12" letter-spacing="3" fill="{A}">(YEAR IN CODE)</text>
<text x="32" y="86" font-family="{SERIF}" font-size="54" font-style="italic" fill="{WARM}">{total:,}</text>
<text x="32" y="106" font-family="{MONO}" font-size="10.5" letter-spacing="1.5" fill="{MUTE}">CONTRIBUTIONS · LAST 12 MONTHS · {active} ACTIVE DAYS</text>
<g>{''.join(flat)}</g>
<g>{''.join(bld)}</g>
{call}
{tl}
<text x="628" y="334" font-family="{SERIF}" font-size="17" font-style="italic" fill="{WARM}">Languages</text>
<text x="878" y="334" text-anchor="end" font-family="{MONO}" font-size="9.5" letter-spacing="1" fill="{DIM}">BY {esc(str(D.get('languages_by', 'repos')).upper())}</text>
<circle cx="{cx0}" cy="{cy0}" r="{r}" fill="none" stroke="#fff" stroke-opacity=".05" stroke-width="{sw}"/>
{ring}
<text x="{cx0}" y="{cy0 + 3}" text-anchor="middle" font-family="{SERIF}" font-size="21" font-style="italic" fill="{WARM}">{nlang}</text>
<text x="{cx0}" y="{cy0 + 15}" text-anchor="middle" font-family="{MONO}" font-size="7.5" letter-spacing="1" fill="{MUTE}">LANGS</text>
{leg}
<text x="32" y="{H - 20}" font-family="{MONO}" font-size="10" letter-spacing="1.2" fill="{footcol}">{esc(foot)}</text>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="8" fill="none" stroke="{GOLD}" stroke-opacity=".32"/>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# KOI POND (gold)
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

    lvlcol = {1: "#3a2a0b", 2: "#6f5214", 3: "#b58a22", 4: "#f0c24a"}
    grid, food = [], []
    for (w, d), (_, c) in sorted(cells.items()):
        x, y = gx + w * pitch, gy + d * pitch
        if c > 0:
            grid.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cs}" height="{cs}" rx="3" fill="{lvlcol[levels(c, mx)]}"/>')
        else:
            grid.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cs}" height="{cs}" rx="3" fill="#110f0b"/>')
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
<path d="M-9,0 L-23,-10 Q-18,0 -23,10 Z" fill="{A}"><animateTransform attributeName="transform" type="rotate" values="-14 -9 0;14 -9 0;-14 -9 0" dur=".45s" repeatCount="indefinite"/></path>
<ellipse cx="0" cy="0" rx="15" ry="9.5" fill="{WARM}"/>
<ellipse cx="-3" cy="-3" rx="6.5" ry="4" fill="{OR}"/><ellipse cx="6" cy="3.2" rx="3.6" ry="2.5" fill="{OR}"/>
<path d="M-4,-8.5 Q2,-18 9,-7.5 Z" fill="{OR}"/><path d="M0,4 Q-4,11 3,10 Z" fill="{GOLD2}"/>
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
    s += f"""<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0c0905"/><stop offset="1" stop-color="#030302"/></linearGradient>
<clipPath id="c"><rect width="{W}" height="{H}" rx="8"/></clipPath></defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#bg)"/>{rays}{bubbles}</g>
<text x="32" y="38" font-family="{MONO}" font-size="12" letter-spacing="3" fill="{A}">(KOI POND)</text>
<text x="{W - 32}" y="38" text-anchor="end" font-family="{MONO}" font-size="10.5" letter-spacing="1.5" fill="{MUTE}">THE KOI ONLY EATS EMPTY DAYS. THE COMMITS STAY.</text>
{''.join(grid)}
{''.join(food)}
{fish}
<text x="32" y="{H - 24}" font-family="{MONO}" font-size="10.5" letter-spacing="1.2" fill="{A if D['sample'] else MUTE}">{esc(foot)}</text>
<text x="{W - 32}" y="{H - 24}" text-anchor="end" font-family="{MONO}" font-size="10.5" letter-spacing="1.5" fill="{DIM}">REFILLED DAILY</text>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="8" fill="none" stroke="{GOLD}" stroke-opacity=".32"/>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# PROJECT CARD / DEMO BUTTONS
# ----------------------------------------------------------------------------
def svg_project(P, pr, meta, idx):
    W, H = 440, 150
    GH = H + 10
    raw = textwrap.wrap(pr["desc"], 46)
    lines = raw[:2]
    if len(raw) > 2:
        lines[1] = lines[1].rstrip(".,; ")[:43] + "..."
    desc = "".join(f'<text x="26" y="{76 + i * 19}" font-family="{SERIF}" font-size="14" fill="{MUTE}">{esc(l)}</text>' for i, l in enumerate(lines))
    bits = []
    if meta.get("language"):
        bits.append(meta["language"].upper())
    if meta.get("stars") is not None and meta:
        bits.append(f"{meta['stars']} STARS")
    metatxt = "  ·  ".join(bits)
    demo = bool(pr.get("demo"))
    live = ""
    if demo:
        live = (f'<circle cx="{W - 74}" cy="35" r="3.6" fill="#4ade80"><animate attributeName="opacity" values="1;.25;1" dur="1.8s" repeatCount="indefinite"/></circle>'
                f'<text x="{W - 24}" y="39" text-anchor="end" font-family="{MONO}" font-size="10.5" letter-spacing="2" fill="{MUTE}">LIVE</text>')
    s = svg_open(W, GH, f"Project {pr['name']}: {pr['desc']}")
    d, e = sweep("p", W, H, begin=idx * 0.9, dur="7s", op=".14")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{W}" height="{H}" rx="6"/></clipPath>{d}</defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#pbg)"/>
<text x="{W - 16}" y="132" text-anchor="end" font-family="{SERIF}" font-size="92" fill="none" stroke="#fff" stroke-opacity=".07">0{idx}</text>{e}</g>
<text x="26" y="50" font-family="{SERIF}" font-size="23" fill="{WARM}">{esc(pr['name'])}</text>
{live}{desc}
<rect x="26" y="112" width="68" height="26" rx="3" fill="{GOLD}"/>
<text x="60" y="129" text-anchor="middle" font-family="{MONO}" font-size="11.5" letter-spacing="2" font-weight="800" fill="{ONGOLD}">REPO</text>
{'<rect x="102" y="112" width="68" height="26" rx="3" fill="none" stroke="' + GOLD + '" stroke-opacity=".6"/><text x="136" y="129" text-anchor="middle" font-family="' + MONO + '" font-size="11.5" letter-spacing="2" font-weight="700" fill="' + WARM + '">DEMO</text>' if demo else ''}
<text x="{W - 24}" y="130" text-anchor="end" font-family="{MONO}" font-size="10" letter-spacing="1.5" fill="{DIM}">{esc(metatxt)}</text>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="6" fill="none" stroke="{GOLD}" stroke-opacity=".28"/>
</svg>"""
    return s


def svg_wide_button(P, label, idx, w=216, h=54, solid=False, sub=None):
    d, e = sweep(f"b{idx}", w, h, begin=idx * 0.7, dur="6s", op=".25")
    s = svg_open(w, h, label)
    fill = f'<rect width="{w}" height="{h}" rx="4" fill="{GOLD}"/>' if solid else f'<rect width="{w}" height="{h}" rx="4" fill="#0d0a06"/>'
    col = ONGOLD if solid else WARM
    s += f"""<defs><clipPath id="c"><rect width="{w}" height="{h}" rx="4"/></clipPath>{d}</defs>
<g clip-path="url(#c)">{fill}{e}</g>
<text x="{w / 2}" y="{h / 2 + 4}" text-anchor="middle" font-family="{MONO}" font-size="{11 if w < 250 else 12.5}" letter-spacing="{1.5 if w < 250 else 2.4}" font-weight="800" fill="{col}">{esc(label)}</text>
<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="4" fill="none" stroke="{GOLD}" stroke-opacity="{'.0' if solid else '.7'}"/>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# YOUTUBE TEXT CARD (next to the real thumbnail)
# ----------------------------------------------------------------------------
def svg_yt(P):
    y = P["youtube"]
    W, H = 560, 180
    tl = textwrap.wrap(y["title"], 44)[:2]
    dl = textwrap.wrap(y["desc"], 62)[:2]
    t = "".join(f'<text x="28" y="{68 + i * 27}" font-family="{SERIF}" font-size="23" fill="{WARM}">{esc(l)}</text>' for i, l in enumerate(tl))
    dy = 68 + (len(tl) - 1) * 27 + 28
    dd = "".join(f'<text x="28" y="{dy + i * 18}" font-family="{SERIF}" font-size="13.5" fill="{MUTE}">{esc(l)}</text>' for i, l in enumerate(dl))
    by = dy + (len(dl) - 1) * 18 + 16
    d, e = sweep("y", W, H, begin=1, dur="8s", op=".12")
    s = svg_open(W, H, f"Latest video: {y['title']}")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><rect width="{W}" height="{H}" rx="6"/></clipPath>{d}</defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#pbg)"/>{e}</g>
<circle cx="34" cy="32" r="4" fill="{GOLD}"><animate attributeName="opacity" values="1;.3;1" dur="2s" repeatCount="indefinite"/></circle>
<text x="48" y="36" font-family="{MONO}" font-size="11" letter-spacing="3" fill="{GOLD}">LATEST VIDEO</text>
{t}{dd}
<rect x="28" y="{by}" width="132" height="26" rx="3" fill="{GOLD}"/>
<text x="94" y="{by + 17}" text-anchor="middle" font-family="{MONO}" font-size="11.5" letter-spacing="2" font-weight="800" fill="{ONGOLD}">WATCH NOW -&gt;</text>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="6" fill="none" stroke="{GOLD}" stroke-opacity=".28"/>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# ORGANIZATION
# ----------------------------------------------------------------------------
def svg_org(P):
    o = P["org"]
    W, H = 900, 150
    pw = int(len(o["name"]) * 9.6 + 40)
    s = svg_open(W, H, f"Organization {o['name']}: {o['tagline']}")
    s += f"""<defs>{panel_bg()}<radialGradient id="g" cx=".5" cy="0" r=".7"><stop offset="0" stop-color="{GOLD}" stop-opacity=".3"/><stop offset="1" stop-color="{GOLD}" stop-opacity="0"/></radialGradient>
<clipPath id="c"><rect width="{W}" height="{H}" rx="6"/></clipPath></defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#pbg)"/><rect width="{W}" height="{H}" fill="url(#g)"><animate attributeName="opacity" values=".6;1;.6" dur="6s" repeatCount="indefinite"/></rect>
{dust(random.Random(8), W, H, 10, .3)}</g>
<rect x="{450 - pw / 2}" y="24" width="{pw}" height="28" rx="3" fill="{GOLD}"/>
<text x="450" y="43" text-anchor="middle" font-family="{MONO}" font-size="13" font-weight="800" letter-spacing="3" fill="{ONGOLD}">{esc(o['name'].upper())}</text>
<text x="450" y="94" text-anchor="middle" font-family="{SERIF}" font-size="29" fill="{WARM}">{esc(o['tagline'])}</text>
<text x="450" y="124" text-anchor="middle" font-family="{SERIF}" font-size="15" font-style="italic" fill="{MUTE}">{esc(o['desc'])}</text>
{frame(W, H, 6)}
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
    lines = textwrap.wrap("\u201c" + q["q"] + "\u201d", 84)
    y0 = 46
    ay = y0 + (len(lines) - 1) * 28 + 32
    H = ay + 26
    t = "".join(f'<text x="450" y="{y0 + i * 28}" text-anchor="middle" font-family="{SERIF}" font-size="20" font-style="italic" fill="{WARM}">{esc(l)}</text>' for i, l in enumerate(lines))
    s = svg_open(W, H, f"Developer quote: {q['q']} - {q['a']}")
    s += f"""<defs>{panel_bg()}</defs>
<rect width="{W}" height="{H}" rx="6" fill="url(#pbg)"/>
{t}
<text x="450" y="{ay}" text-anchor="middle" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{GOLD}">- {esc(q['a'].upper())}</text>
{frame(W, H, 6, ".22")}
</svg>"""
    return s


def svg_footer(P):
    W, H = 900, 90
    wave = lambda amp, ph: " ".join(
        f"{'M' if x == 0 else 'L'}{x},{60 + amp * math.sin(x / 70 + ph):.1f}" for x in range(0, W + 1, 10)) + f" L{W},{H} L0,{H}Z"
    s = svg_open(W, H, "Footer")
    s += f"""<defs><linearGradient id="f" x1="0" x2="1"><stop offset="0" stop-color="{GOLD3}" stop-opacity=".0"/><stop offset=".5" stop-color="{GOLD}" stop-opacity=".55"/><stop offset="1" stop-color="{GOLD3}" stop-opacity=".0"/></linearGradient></defs>
<path d="{wave(8, 0)}" fill="url(#f)" opacity=".5"><animateTransform attributeName="transform" type="translate" values="0 0;-140 0;0 0" dur="12s" repeatCount="indefinite"/></path>
<path d="{wave(6, 2)}" fill="url(#f)" opacity=".8"><animateTransform attributeName="transform" type="translate" values="-90 0;50 0;-90 0" dur="9s" repeatCount="indefinite"/></path>
<text x="450" y="26" text-anchor="middle" font-family="{MONO}" font-size="10.5" letter-spacing="3" fill="{MUTE}">YOGENDRA BHANGE  ·  HANDCRAFTED SVG  ·  REFRESHED DAILY</text>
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
  {img('achievements.svg', 'GitHub achievements unlocked')}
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
    w("achievements.svg", svg_achievements(P))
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
