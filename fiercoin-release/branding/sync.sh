#!/bin/sh
# Copies the shared look (style, letters, logos) from this folder to every place that uses it.
#   ./sync.sh           copy
#   ./sync.sh --check   change nothing, only say if a copy differs from the one here
set -eu
cd "$(dirname "$0")"
REPO=../..
SITE=$REPO/fiercoin-site
WEB=$REPO/fiercoin-release/explorer/web
WALLET=$WEB/wallet
APP=$REPO/fiercoin-release/android-app/assets
bad=0

put() { # put <file here> <where it goes>
  if [ "$MODE" = check ]; then
    cmp -s "$1" "$2" || { echo "differs: $2"; bad=1; }
  else
    mkdir -p "$(dirname "$2")"
    cp "$1" "$2"
  fi
}

fill() { # fill <style file here> <page>: this page carries the style inside itself, between its two marks
  name=$(basename "$1"); new=$(mktemp)
  awk -v css="$1" -v from="<style> /* $name */" -v to="</style> <!-- end of $name -->" '
    $0 == to { inside = 0; ends++ }
    !inside { print }
    $0 == from { inside = 1; starts++; while ((getline line < css) > 0) print line }
    END { if (starts != 1 || ends != 1) exit 1 }' "$2" > "$new" || { rm -f "$new"; echo "The marks for $name are missing in $2"; exit 1; }
  if ! cmp -s "$new" "$2"; then
    if [ "$MODE" = check ]; then echo "differs: $2 ($name)"; bad=1; else cat "$new" > "$2"; fi
  fi
  rm -f "$new"
}

MODE=copy
if [ "${1:-}" = --check ]; then MODE=check; fi
for place in "$SITE" "$WEB" "$APP"; do
  put style/fier-gold.css "$place/fier-gold.css"
done
put style/fier-gold-app.css "$APP/fier-gold-app.css"
fill style/fier-gold.css "$WALLET/index.html"
fill style/fier-gold-app.css "$WALLET/index.html"
for place in "$SITE" "$WEB" "$WALLET" "$APP"; do
  put style/fonts/cinzel-fier.woff2 "$place/fonts/cinzel-fier.woff2"
  put style/fonts/OFL.txt "$place/fonts/OFL.txt"
  put logo.svg "$place/logo.svg"
  put logo-small.svg "$place/logo-small.svg"
done
if [ "$bad" = 1 ]; then echo "Run fiercoin-release/branding/sync.sh"; exit 1; fi
if [ "$MODE" = check ]; then echo "All copies match."; else echo "Copied."; fi
