#!/usr/bin/env sh
# One command: fetch real data, rebuild everything, open-ready preview.
#   ./run.sh          real data (needs internet; uses GH_TOKEN/GITHUB_TOKEN if set, or `gh auth token`)
#   ./run.sh --demo   offline sample data
set -e
cd "$(dirname "$0")"
if [ "$1" != "--demo" ] && [ -z "$GH_TOKEN$GITHUB_TOKEN" ] && command -v gh >/dev/null 2>&1; then
  GH_TOKEN="$(gh auth token 2>/dev/null || true)"; export GH_TOKEN
fi
python3 build.py "${1:---fetch}"
python3 preview.py
python3 tools/check_compat.py
echo; echo "Open preview/index.html in your browser."
