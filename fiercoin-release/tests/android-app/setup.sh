#!/bin/bash
# Gets what the other tests need to run the phone's node on this computer, into $WORK:
#   - Android's own system files (its program loader, C library, time zones, ...), taken from
#     Google's Android 9 system image for ARM64 phones. The node runs on these, as on a phone.
#   - QEMU, which runs ARM64 programs on any Linux computer, if it isn't installed already
#     (on Ubuntu: sudo apt install qemu-user-static).
# Downloads about 430 MB once. Every download is checked against a fixed checksum first.
cd "$(dirname "$0")" && . ./env.sh
need curl unzip debugfs python3 sha256sum
DL=$WORK/downloads
mkdir -p "$DL"

# get <file> <url> <sha256>: downloads a file once and stops if it isn't exactly the expected one.
get() {
  [ -f "$DL/$1" ] && [ "$(sha256sum "$DL/$1" | cut -d' ' -f1)" = "$3" ] && return 0
  echo "Downloading $2"
  curl -fsSL --retry 4 -o "$DL/$1.part" "$2" || { echo "The download failed."; exit 2; }
  [ "$(sha256sum "$DL/$1.part" | cut -d' ' -f1)" = "$3" ] || { echo "$1 is not the expected file (checksum mismatch). Stopping."; exit 2; }
  mv "$DL/$1.part" "$DL/$1"
}

# Google's Android 9 (API 28) system image for ARM64, as Android Studio downloads it
# (Google lists its SHA-1 as e209114dd0dfc2f4e0d328f5fd7367fec39ee1bd).
IMG=arm64-v8a-28_r02.zip
get $IMG https://dl.google.com/android/repository/sys-img/android/$IMG \
  86844d2edf6ba7c7f11261f6be3fb37788c985cfcf3b8924cfe9f57a1ccbc0a9

if [ ! -f "$ANDROID_ROOT/system/bin/linker64" ]; then
  T=$WORK/image
  rm -rf "$T" "$ANDROID_ROOT"; mkdir -p "$T" "$ANDROID_ROOT/system/bin" "$ANDROID_ROOT/system/etc" "$ANDROID_ROOT/system/usr/share"
  unzip -q -o "$DL/$IMG" arm64-v8a/system.img -d "$T"
  # system.img is a disk with one partition (ext4). Find where it starts and copy it out.
  START=$(python3 - "$T/arm64-v8a/system.img" <<'EOF'
import struct, sys
f = open(sys.argv[1], 'rb'); f.seek(512)
sig, _, _, _, _, _, _, _, _, _, entries, count, size, _ = struct.unpack('<8sIIIIQQQQ16sQIII', f.read(92))
assert sig == b'EFI PART', 'not a GPT disk image'
f.seek(entries * 512)
for _ in range(count):
    e = f.read(size)
    first = struct.unpack('<Q', e[32:40])[0]
    if e[56:128].decode('utf-16le').rstrip('\0') == 'system':
        print(first); break
EOF
)
  [ -n "$START" ] || { echo "No system partition in the image."; exit 2; }
  dd if="$T/arm64-v8a/system.img" of="$T/system.ext4" bs=4M iflag=skip_bytes skip=$((START * 512)) status=none
  rm -f "$T/arm64-v8a/system.img"
  # Only what a program like fiercoind needs: the program loader, the libraries, and the data files
  # the C library reads (ICU for character types, time zones), plus the loader's settings.
  x() { debugfs -R "$1" "$T/system.ext4" >/dev/null 2>&1; }
  x "rdump /system/lib64 $ANDROID_ROOT/system"
  x "rdump /system/usr/icu $ANDROID_ROOT/system/usr"
  x "rdump /system/usr/share/zoneinfo $ANDROID_ROOT/system/usr/share"
  x "dump /system/bin/linker64 $ANDROID_ROOT/system/bin/linker64"
  x "dump /system/etc/ld.config.28.txt $ANDROID_ROOT/system/etc/ld.config.28.txt"
  chmod 755 "$ANDROID_ROOT/system/bin/linker64"
  rm -rf "$T"
  for f in bin/linker64 lib64/libc.so lib64/libm.so lib64/libdl.so lib64/libz.so usr/icu/icudt60l.dat usr/share/zoneinfo/tzdata; do
    [ -s "$ANDROID_ROOT/system/$f" ] || { echo "Could not take /system/$f out of the image."; exit 2; }
  done
fi
echo "Android's system files: $ANDROID_ROOT ($(du -sh "$ANDROID_ROOT" | cut -f1))"

if [ ! -x "$QEMU" ]; then
  # Not installed: use the one from Debian 12's qemu-user-static package (a single program that
  # needs nothing else).
  need dpkg-deb
  DEB=qemu-user-static_7.2+dfsg-7+deb12u18+b3_amd64.deb
  get $DEB "https://deb.debian.org/debian/pool/main/q/qemu/qemu-user-static_7.2%2Bdfsg-7%2Bdeb12u18%2Bb3_amd64.deb" \
    c3e3ba2bd87f8c5b9a5da5ef21b5a3b82d7c63b89dd448d9ddaa4eabc5b6e402
  rm -rf "$WORK/qemu"; dpkg-deb -x "$DL/$DEB" "$WORK/qemu"
  QEMU=$WORK/qemu/usr/bin/qemu-aarch64-static
fi
echo "QEMU: $QEMU ($("$QEMU" --version | head -1))"

# The phone's node from the published app must start here and say its version.
for apk in "$HERE/../../../fiercoin-site/download/FierCoin-Android.apk"; do
  unpack_node "$apk" "$WORK/setup-check" || exit 2
  out=$(cd "$WORK/setup-check" && phone_node "$WORK/setup-check" -version 2>/dev/null | head -1)
  case "$out" in "FierCoin Core version v"*) echo "Ready: the published app's node runs here and says: $out";;
    *) echo "The published app's node did not run here: '$out'"; exit 2;; esac
done
rm -rf "$WORK/setup-check"
