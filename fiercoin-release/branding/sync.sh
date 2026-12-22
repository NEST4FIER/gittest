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

MODE=copy
if [ "${1:-}" = --check ]; then MODE=check; fi
for place in "$SITE" "$WEB" "$WALLET" "$APP"; do
  put style/fier-gold.css "$place/fier-gold.css"
  put style/fonts/cinzel-fier.woff2 "$place/fonts/cinzel-fier.woff2"
  put style/fonts/OFL.txt "$place/fonts/OFL.txt"
  put logo.svg "$place/logo.svg"
  put logo-small.svg "$place/logo-small.svg"
done
for place in "$WALLET" "$APP"; do
  put style/fier-gold-app.css "$place/fier-gold-app.css"
done
if [ "$bad" = 1 ]; then echo "Run fiercoin-release/branding/sync.sh"; exit 1; fi
if [ "$MODE" = check ]; then echo "All copies match."; else echo "Copied."; fi
