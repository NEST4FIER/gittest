#!/bin/bash
# Signs the waiting app in next/ with FierCoin's own key. For the keystore's owner, on their own computer:
# the key and its password never leave it.
#
#   ./sign.sh /path/to/fiercoin-release.keystore
#
# 1. Checks that next/FierCoin-Android-<version>-unsigned.apk is exactly the tested file (next/SHA256SUMS).
# 2. Signs it with apksigner, which asks for the keystore password itself (or set KEYPASS_FILE to a
#    file holding it). The password is never shown or stored.
# 3. Refuses the result unless it carries FierCoin's certificate (the published app's). Phones only
#    accept an update signed with the same certificate; any other key would make people uninstall
#    the app, and lose their wallet, to update.
# 4. Writes next/FierCoin-Android-<version>.apk and adds its checksum to next/SHA256SUMS.
#
# Needs apksigner, from Android's build tools (SDK build-tools 34 or 36; it needs Java 17 or newer). On
# Windows, run it in Git Bash or WSL. Set APKSIGNER if apksigner is somewhere this script doesn't look.
set -e
cd "$(dirname "$0")/next"
KS=${1:-${KEYSTORE:?usage: sign.sh /path/to/your/keystore}}
CERT=6b800fb38d2537996514d708d30f67d9b2eee3c6c7342bd18e42c9af9ebdcc2e   # FierCoin's certificate (CN=FierCoin)
[ -f "$KS" ] || { echo "No keystore at $KS"; exit 1; }
IN=$(ls FierCoin-Android-*-unsigned.apk 2>/dev/null | tail -1)
[ -n "$IN" ] || { echo "No unsigned app waiting in next/."; exit 1; }
OUT=${IN%-unsigned.apk}.apk
sha() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }
grep -q "^$(sha "$IN")  $IN\$" SHA256SUMS || { echo "$IN is not the tested file (its checksum is not in next/SHA256SUMS). Stopping."; exit 1; }
echo "$IN is the tested file."

if [ -z "${APKSIGNER:-}" ]; then
  APKSIGNER=$(command -v apksigner || command -v apksigner.bat || true)
  for sdk in "${ANDROID_HOME:-}" "${ANDROID_SDK_ROOT:-}" "$HOME/Android/Sdk" "$HOME/Library/Android/sdk" "${LOCALAPPDATA:-}/Android/Sdk"; do
    [ -n "$APKSIGNER" ] || [ -z "$sdk" ] && continue
    APKSIGNER=$(ls "$sdk"/build-tools/*/apksigner "$sdk"/build-tools/*/apksigner.bat 2>/dev/null | tail -1)
  done
fi
[ -n "$APKSIGNER" ] || { echo "apksigner not found. Install Android's build tools, or set APKSIGNER to it."; exit 1; }

echo "Signing with the key 'fiercoin' in $KS. apksigner asks for the keystore password now."
PASS=()
[ -n "${KEYPASS_FILE:-}" ] && PASS=(--ks-pass "file:$KEYPASS_FILE")
rm -f "$OUT.part"
"$APKSIGNER" sign --ks "$KS" --ks-key-alias fiercoin "${PASS[@]}" --out "$OUT.part" "$IN"
rm -f "$OUT.part.idsig"
got=$("$APKSIGNER" verify --print-certs "$OUT.part" | sed -n 's/.*certificate SHA-256 digest: //p' | sort -u)
if [ "$got" != "$CERT" ]; then
  rm -f "$OUT.part"
  echo "STOP: this key is not FierCoin's own (certificate $got)."
  echo "Phones would refuse the update. Nothing was written. Find the keystore the published app was signed with."
  exit 1
fi
mv "$OUT.part" "$OUT"
grep -v "  $OUT\$" SHA256SUMS > SHA256SUMS.new || true
echo "$(sha "$OUT")  $OUT" >> SHA256SUMS.new && mv SHA256SUMS.new SHA256SUMS
echo "Signed with FierCoin's certificate: next/$OUT"
echo "Its checksum is now in next/SHA256SUMS: $(sha "$OUT")"
echo "Next: try it on one phone over the published app, then ask for it to go on the website."
