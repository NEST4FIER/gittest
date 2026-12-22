#!/bin/bash
# Prints which app in ../../android-app/next/ has to be tested before it goes on the website:
#
#   ./waiting-app.sh 0.21.4.4
#
# The signed app, if it is the waiting one with the owner's signature: then both have the same
# AndroidManifest.xml, which holds the date and time the app was built. Else the unsigned one: it isn't
# signed yet, or the signed app next to it is an older one, signed before this one was built.
set -e
next=$(cd "$(dirname "$0")/../../android-app/next" && pwd)
signed=$next/FierCoin-Android-${1:?usage: waiting-app.sh <version>}.apk
unsigned=$next/FierCoin-Android-$1-unsigned.apk
built() { unzip -p "$1" AndroidManifest.xml | sha256sum; }
if [ ! -f "$unsigned" ]; then app=$signed
elif [ -f "$signed" ] && [ "$(built "$signed")" = "$(built "$unsigned")" ]; then app=$signed
else app=$unsigned; fi
[ -f "$app" ] || { echo "No app for version $1 in $next" >&2; exit 1; }
echo "$app"
