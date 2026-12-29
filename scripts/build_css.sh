#!/usr/bin/env bash
# Rebuild static/css/app.css (committed, so running the app needs no Node).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$root/.frontend"
mkdir -p "$work"
cd "$work"
[[ -d node_modules ]] || npm install --no-fund --no-audit tailwindcss@4.1.18 @tailwindcss/cli@4.1.18
cp "$root/static/src/input.css" input.css
sed -i "s|@source \"\.\./\.\./|@source \"$root/|g" input.css
./node_modules/.bin/tailwindcss -i input.css -o "$root/static/css/app.css" --minify
chmod 644 "$root/static/css/app.css"
