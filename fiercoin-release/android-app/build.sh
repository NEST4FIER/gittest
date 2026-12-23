#!/bin/bash
# Builds FierCoin.apk without Gradle. Needs: Android SDK build-tools 34, platform android-34, JDK 17,
# and an arm64 fiercoind built from the FierCoin source (pass its path as $1).
set -e
A=$(cd "$(dirname "$0")" && pwd)
SDK=${ANDROID_SDK:-/home/user/android/sdk}
BT=$SDK/build-tools/34.0.0
JAR=$SDK/platforms/android-34/android.jar
NODE_BIN=${1:?path to arm64 fiercoind}
O=$A/build
rm -rf "$O"; mkdir -p "$O/gen" "$O/classes" "$O/dex" "$O/lib/arm64-v8a"
cd "$A"
"$BT/aapt2" compile --dir res -o "$O/res.zip"
# The version name: the node's version, and -2, -3... for a newer app around the same node.
"$BT/aapt2" link -I "$JAR" --manifest AndroidManifest.xml -A assets --java "$O/gen" -o "$O/unsigned.apk" "$O/res.zip" \
  --min-sdk-version 26 --target-sdk-version 34 --version-code "$(date -u +%y%j%H%M)" --version-name 0.21.4.4-3 --replace-version
javac -source 8 -target 8 -bootclasspath "$JAR" -Xlint:-options -d "$O/classes" $(find src "$O/gen" -name '*.java')
"$BT/d8" --lib "$JAR" --min-api 26 --release --output "$O/dex" $(find "$O/classes" -name '*.class')
cp "$NODE_BIN" "$O/lib/arm64-v8a/libfiercoind.so"
cp "${LIBCXX:-${ANDROID_NDK:-/home/user/android/android-ndk-r26d}/toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/aarch64-linux-android/libc++_shared.so}" "$O/lib/arm64-v8a/"
(cd "$O/dex" && zip -q "$O/unsigned.apk" classes.dex)
(cd "$O" && zip -q -r -D unsigned.apk lib)   # -D: no folder entries, like the published app
"$BT/zipalign" -p -f 4 "$O/unsigned.apk" "$O/aligned.apk"
# UNSIGNED=1: stop here with the finished app, not yet signed (FierCoin-unsigned.apk).
# The keystore's owner signs it on their own computer with sign.sh, so the key never leaves it.
if [ -n "${UNSIGNED:-}" ]; then cp "$O/aligned.apk" "$A/FierCoin-unsigned.apk"; ls -la "$A/FierCoin-unsigned.apk"; exit 0; fi
# The keystore password: from a file (KEYPASS_FILE, so it never shows in the command line), or KEYPASS.
if [ -n "${KEYPASS_FILE:-}" ]; then PASS="file:$KEYPASS_FILE"; else PASS="pass:${KEYPASS:?set KEYPASS_FILE or KEYPASS}"; fi
"$BT/apksigner" sign --ks "${KEYSTORE:-$A/fiercoin-release.keystore}" --ks-pass "$PASS" --ks-key-alias fiercoin \
  --out "$A/FierCoin.apk" "$O/aligned.apk"
"$BT/apksigner" verify --print-certs "$A/FierCoin.apk" | head -3
ls -la "$A/FierCoin.apk"
