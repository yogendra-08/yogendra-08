# yogendra-08 · Blueprint GitHub profile

Every section of your old README, redrawn as animated SVGs in a engineering-blueprint theme (navy sheet, cyan linework, yellow dimension marks), plus the 3D contribution
city and the koi pond. Pure Python 3.9+ (standard library only). No JavaScript, no web fonts, no outside
widgets (the only external image is your YouTube thumbnail).

## 1. Preview on your computer

```bash
python3 build.py --fetch      # real data from GitHub (needs internet)
python3 preview.py            # makes preview/index.html
python3 tools/check_compat.py # GitHub-compatibility check
```
Windows: double-click `run.bat`. macOS/Linux: `./run.sh`. Open `preview/index.html` and scroll slowly: the city
rises and the koi swims only when each image scrolls into view (browsers pause offscreen animations).

The ZIP ships with **SAMPLE data** (the city, streaks and "Profile Stars" are labelled sample) because the
build environment could not reach GitHub. `--fetch` replaces all of it with your real numbers.
For commits, pull requests and languages by code size, set a token first:
`GH_TOKEN=$(gh auth token) python3 build.py --fetch` (without one it still works from public data).

## 2. What is live and what is static

| section | source |
|---|---|
| Hero, contacts, certifications, tech stack, projects, YouTube, organization, connect | `profile.json` (copied from your old README) |
| Profile stars, streaks, city, koi pond, languages | live GitHub data, refreshed daily |
| Profile views (5,462) | a fixed number from your old badge, edit `profile_views` in `profile.json` |
| Project language and stars on cards | live, when a fetch ran |
| Developer quote | one of 8 quotes in `profile.json`, rotated daily |
| Achievements | the real GitHub badge images (saved in `assets/badges/`), list in `profile.json` |

Notes: the 14 achievement images are GitHub's own badge artwork, as in your old README. Your old README said "13 badges unlocked" but listed 14 badge images. The new panel shows all 14.
Streak panel counts the last 12 months only (GitHub's public calendar), and says so.

## 3. Go live

1. Open (or create) the public repo named exactly `yogendra-08`.
2. Copy in: `README.md`, `assets/`, `data/`, `build.py`, `profile.json`, `.github/`, `tools/`, `preview.py`.
3. Settings -> Actions -> General -> Workflow permissions -> **Read and write**.
4. Actions -> *Update profile city and koi pond* -> Run workflow. It then runs every day at 00:30 UTC.

Optional: to count private work, add a classic PAT (`read:user`) as secret `PROFILE_TOKEN`.

## 4. Customize

Edit `profile.json` (every text, link, project, certificate, colour `accent`), then `python3 build.py` and refresh
the preview. Adding a project: append to `projects`; adding a demo: fill its `demo` URL.
