#!/bin/sh
# Makes style/fonts/cinzel-fier.woff2: only the letters, digits and signs our pages use, weights 400 to 700.
# Needs: pip install fonttools brotli        (PYTHON=... picks another Python)
set -eu
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
"$PY" -m fontTools.varLib.instancer font/Cinzel-wght.ttf wght=400:700 -o "$T/cinzel.ttf" -q
"$PY" -m fontTools.subset "$T/cinzel.ttf" --output-file=style/fonts/cinzel-fier.woff2 --flavor=woff2 \
  --unicodes="U+0020-007E,U+00A0,U+00A9,U+00B7,U+00D7,U+2013,U+2014,U+2018,U+2019,U+201C,U+201D,U+2022,U+2026" \
  --layout-features=kern --no-hinting --desubroutinize --name-IDs=0,1,2,13,14 --notdef-outline
cp font/OFL.txt style/fonts/OFL.txt
ls -l style/fonts
