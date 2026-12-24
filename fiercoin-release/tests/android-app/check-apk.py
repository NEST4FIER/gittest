#!/usr/bin/env python3
"""Checks a FierCoin Android app (APK) before it goes on the website.

    python3 check-apk.py FierCoin-Android.apk 0.21.4.4 [--older-than PUBLISHED.apk] [--signed] [--no-run]

  The version is the app's: its node's version, and -2, -3... for a newer app around the same
  node (0.21.4.4-2 is the second app with a 0.21.4.4 node).

  1. The app: its ID is org.fiercoin.wallet and its version name is the version. With
     --older-than, its version number is higher than the published app's (or phones refuse
     the update) and nothing else about it changed (same Android versions, same permissions).
     From 0.21.4.4-3 on, it has one permission more, only for Android 8 and 9 (to save backups in Downloads), and
     the code that restore.sh and damaged.sh test (WalletFolders.java and NodeProcess.java).
  2. Its node (lib/arm64-v8a/libfiercoind.so): an ARM64 Android program whose version text is
     exactly "v<node's version>" (no commit hash, no "-dirty"), with the credit to the Litecoin Core
     developers and the project's real links. Every library it needs is Android's own or in the app.
     From 0.21.4.4-3 on, it can be loaded on every phone, with memory pages of 4 KB or of 16 KB.
  3. The old links ("fiercoin.org", "fiercoin-project") are nowhere: every file in the app is
     read as plain text and as UTF-16 (both byte orders), plus the app file itself and the
     text inside its pictures.
  4. The licenses folder holds FierCoin's MIT license and the complete qrcode-generator and
     jsQR licenses, the same files as in this folder's copy of the app's source.
  5. The signature: if the app is signed, it must be signed with FierCoin's certificate (the one
     the published app has), or phones refuse the update. --signed: it must be signed.
  6. Unless --no-run: runs the node on this computer (QEMU and Android's own system files,
     from setup.sh) and reads what it prints.

Needs: python3. Optional: apksigner (checks the signature itself, not only the certificate).
Prints one line per check and exits with 1 if any check failed.
"""
import argparse
import glob
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

APP_ID = "org.fiercoin.wallet"
OLD_LINKS = ["fiercoin.org", "fiercoin-project"]
WEBSITE = "https://nest4fier.github.io/gittest/fiercoin/"
SOURCE = "https://github.com/NEST4FIER/gittest/tree/HEAD/fiercoin-release"
ISSUES = "https://github.com/NEST4FIER/gittest/issues"
CREDIT = "The FierCoin Core and Litecoin Core developers"
# SHA-256 of FierCoin's app signing certificate (CN=FierCoin, O=FierCoin, C=US), the one the
# published app is signed with. Android installs an update only if this is the same.
CERT_SHA256 = "6b800fb38d2537996514d708d30f67d9b2eee3c6c7342bd18e42c9af9ebdcc2e"
LIBS = "lib/arm64-v8a/"
NODE = LIBS + "libfiercoind.so"
# Android's own libraries that an app's program may use (from the NDK's list of stable libraries).
ANDROID_LIBS = {"libc.so", "libm.so", "libdl.so", "libz.so", "liblog.so", "libandroid.so"}
PAGES = (4096, 16384)  # the size of a phone's memory pages: 4 KB, or 16 KB on some of the newest phones
DOWNLOADS = "android.permission.WRITE_EXTERNAL_STORAGE up to Android API 28"  # newer phones don't need it for that
HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE_LICENSES = os.path.join(HERE, "..", "..", "android-app", "assets", "licenses")
WEB_WALLET_LICENSES = os.path.join(HERE, "..", "..", "explorer", "web", "wallet", "licenses")

failed = 0


def check(ok, what, detail=""):
    global failed
    if not ok:
        failed += 1
    print(("ok    " if ok else "FAIL  ") + what + (": " + detail if detail else ""))
    return ok


def note(what):
    print("note  " + what)


def contains(data, text):
    """True if text is in data as plain text or as UTF-16 (either byte order), ignoring case."""
    low = data.lower()
    t = text.lower()
    return any(b in low for b in (t.encode("ascii"), t.encode("utf-16-le"), t.encode("utf-16-be")))


def png_texts(data):
    """The text chunks of a PNG picture (tEXt, zTXt, iTXt), unpacked."""
    out = []
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return out
    pos = 8
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        try:
            if kind == b"tEXt":
                out.append(body)
            elif kind == b"zTXt":
                key, _, rest = body.partition(b"\0")
                out.append(key + b" " + zlib.decompress(rest[1:]))
            elif kind == b"iTXt":
                key, _, rest = body.partition(b"\0")
                compressed = rest[0] == 1
                rest = rest[2:].split(b"\0", 2)[2]  # skip language and translated keyword
                out.append(key + b" " + (zlib.decompress(rest) if compressed else rest))
        except (zlib.error, IndexError):
            out.append(body)
    return out


# ---- Android's binary XML (the AndroidManifest.xml inside an app) ----

def _string_pool(data, at):
    _, header_size, _, count, _, flags, strings_start, _ = struct.unpack("<HHIIIIII", data[at:at + 28])
    offsets = struct.unpack("<%dI" % count, data[at + header_size:at + header_size + 4 * count])
    base = at + strings_start
    strings = []
    for off in offsets:
        p = base + off
        if flags & 0x100:  # UTF-8
            p += 2 if data[p] & 0x80 else 1      # length in UTF-16 units
            n = data[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | data[p + 1]
                p += 2
            else:
                p += 1
            strings.append(data[p:p + n].decode("utf-8", "replace"))
        else:  # UTF-16
            n = struct.unpack("<H", data[p:p + 2])[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack("<H", data[p:p + 2])[0]
                p += 2
            strings.append(data[p:p + 2 * n].decode("utf-16-le", "replace"))
    return strings


def manifest(data):
    """{element name: [{attribute: value}]} from a binary AndroidManifest.xml."""
    strings, elements = [], {}
    pos = struct.unpack("<H", data[2:4])[0]
    while pos + 8 <= len(data):
        kind, header_size, size = struct.unpack("<HHI", data[pos:pos + 8])
        if size < 8:
            break
        if kind == 0x0001:
            strings = _string_pool(data, pos)
        elif kind == 0x0102:  # an element starts
            name, attr_start, attr_size, attr_count = struct.unpack("<xxxxIHHH", data[pos + 16:pos + 30])
            attrs = {}
            for i in range(attr_count):
                a = pos + 16 + attr_start + i * attr_size
                _, aname, raw, _, _, dtype, value = struct.unpack("<IIIHBBI", data[a:a + 20])
                if raw != 0xFFFFFFFF:
                    v = strings[raw]
                elif dtype == 0x03:
                    v = strings[value]
                elif dtype == 0x12:
                    v = value != 0
                elif dtype in (0x10, 0x11):
                    v = value - (1 << 32) if value >= 1 << 31 else value
                else:
                    v = "@0x%08x" % value
                attrs[strings[aname]] = v
            elements.setdefault(strings[name], []).append(attrs)
        pos += size
    return elements


def app_facts(apk):
    m = manifest(apk.read("AndroidManifest.xml"))
    top = m.get("manifest", [{}])[0]
    sdk = m.get("uses-sdk", [{}])[0]
    return {
        "package": top.get("package"),
        "versionCode": top.get("versionCode"),
        "versionName": top.get("versionName"),
        "minSdkVersion": sdk.get("minSdkVersion"),
        "targetSdkVersion": sdk.get("targetSdkVersion"),
        "permissions": sorted(p.get("name", "?") + (" up to Android API %s" % p["maxSdkVersion"] if "maxSdkVersion" in p else "")
                              for p in m.get("uses-permission", [])),
    }


# ---- A program or library (ELF file) ----

def segments(elf):
    """[(type, flags, offset, address, size in the file, size in memory, alignment)]: how it is loaded."""
    at = struct.unpack("<Q", elf[32:40])[0]
    size, count = struct.unpack("<HH", elf[54:58])
    found = []
    for i in range(count):
        kind, flags, offset, vaddr, _, filesz, memsz, align = struct.unpack("<IIQQQQQQ", elf[at + i * size:at + i * size + 56])
        found.append((kind, flags, offset, vaddr, filesz, memsz, align))
    return found


def needed_libraries(elf):
    """The names of the libraries it can't start without."""
    parts = segments(elf)

    def in_file(address):
        return next(offset + address - vaddr for kind, _, offset, vaddr, filesz, _, _ in parts
                    if kind == 1 and vaddr <= address < vaddr + filesz)
    names, strings = [], 0
    for kind, _, offset, _, filesz, _, _ in parts:
        if kind == 2:  # the "dynamic" part: pairs of a tag and a value
            for tag, value in struct.iter_unpack("<QQ", elf[offset:offset + filesz]):
                if tag == 0:
                    break
                if tag == 1:
                    names.append(value)
                elif tag == 5:
                    strings = in_file(value)
    return [elf[strings + n:elf.index(b"\0", strings + n)].decode() for n in names]


def cannot_load(elf, page):
    """Why a phone with memory pages of this size can't start it, or "" if it can."""
    parts = segments(elf)
    loads = [p for p in parts if p[0] == 1]

    def whole(address):  # the end of the page
        return -(-address // page) * page
    if any(align < page or (vaddr - offset) % page for _, _, offset, vaddr, _, _, align in loads):
        return "it is made for smaller pages"
    # Once it is loaded, Android locks one part (RELRO), in whole pages. They must all be there, and nothing in them may change later.
    for kind, _, _, start, _, memsz, _ in parts:
        if kind == 0x6474E552:
            for _, flags, _, vaddr, _, size, _ in loads:
                if vaddr <= start < vaddr + size and whole(start + memsz) > whole(vaddr + size):
                    return "Android would lock pages that aren't there"
                if flags & 2 and max(vaddr, start + memsz) < min(vaddr + size, whole(start + memsz)):
                    return "Android would lock data that has to stay writable"
    return ""


# ---- The signature ----

def find_apksigner():
    found = shutil.which("apksigner")
    if found:
        return found
    for home in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"), "/usr/local/lib/android/sdk"):
        if home:
            tools = sorted(glob.glob(os.path.join(home, "build-tools", "*", "apksigner")))
            if tools:
                return tools[-1]
    return None


def signing_block_certificates(path):
    """SHA-256 of each certificate in the app's v2/v3 signing block (read only, not verified)."""
    with open(path, "rb") as f:
        data = f.read()
    eocd = data.rfind(b"PK\x05\x06")
    if eocd < 0:
        return None
    cd_offset = struct.unpack("<I", data[eocd + 16:eocd + 20])[0]
    if data[cd_offset - 16:cd_offset] != b"APK Sig Block 42":
        return []
    size = struct.unpack("<Q", data[cd_offset - 24:cd_offset - 16])[0]
    block = data[cd_offset - size - 8:cd_offset - 24]
    certs, pos = set(), 8
    while pos + 12 <= len(block):
        length, kind = struct.unpack("<QI", block[pos:pos + 12])
        value = block[pos + 12:pos + 8 + length]
        pos += 8 + length
        if kind not in (0x7109871A, 0xF05368C0):  # v2, v3
            continue

        def items(buf):  # a list of length-prefixed items
            out, p = [], 4
            while p + 4 <= len(buf):
                n = struct.unpack("<I", buf[p:p + 4])[0]
                out.append(buf[p + 4:p + 4 + n])
                p += 4 + n
            return out
        for signer in items(value):
            signed = signer[4:4 + struct.unpack("<I", signer[:4])[0]]
            digests_len = struct.unpack("<I", signed[:4])[0]
            certificates = signed[4 + digests_len:]
            certificates = certificates[:4 + struct.unpack("<I", certificates[:4])[0]]
            for cert in items(certificates):
                certs.add(hashlib.sha256(cert).hexdigest())
    return sorted(certs)


def signature(path):
    """(signed?, [certificate SHA-256], how it was read)."""
    tool = find_apksigner()
    if tool:
        done = subprocess.run([tool, "verify", "--print-certs", path], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        out = done.stdout.decode("utf-8", "replace")
        certs = sorted(set(re.findall(r"certificate SHA-256 digest: ([0-9a-f]{64})", out)))
        if done.returncode == 0:
            return True, certs, "apksigner checked the signature"
        if "Missing META-INF/MANIFEST.MF" in out or "no signatures" in out.lower() or "not signed" in out.lower():
            return False, [], "apksigner: not signed"
        return True, certs, "apksigner says the signature is BROKEN: " + " ".join(out.split())[:300]
    certs = signing_block_certificates(path)
    with zipfile.ZipFile(path) as z:
        v1 = [n for n in z.namelist() if re.fullmatch(r"META-INF/[^/]+\.(RSA|DSA|EC)", n)]
    if not certs and not v1:
        return False, [], "no signature found"
    return True, certs or [], "certificate read from the app (install apksigner to check the signature itself)"


def run_node(folder, args):
    root = os.environ.get("ANDROID_ROOT") or os.path.join(
        os.environ.get("WORK") or os.path.expanduser("~/fiercoin-android-app-test"), "android-root")
    qemu = os.environ.get("QEMU") or shutil.which("qemu-aarch64-static") or os.path.join(
        os.path.dirname(root), "qemu", "usr", "bin", "qemu-aarch64-static")
    if not (os.path.isfile(qemu) and os.path.isfile(os.path.join(root, "system", "bin", "linker64"))):
        return None
    done = subprocess.run([qemu, "-L", root, "-E", "LD_LIBRARY_PATH=" + folder,
                           os.path.join(folder, "libfiercoind.so")] + args,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=300, cwd=folder)
    return done.stdout.decode("utf-8", "replace")


def main():
    ap = argparse.ArgumentParser(description="Check a FierCoin Android app.")
    ap.add_argument("apk")
    ap.add_argument("version", help="the app's version, for example 0.21.4.4 or 0.21.4.4-2")
    ap.add_argument("--older-than", metavar="PUBLISHED.apk",
                    help="the app people have today: this one must be able to update it")
    ap.add_argument("--signed", action="store_true", help="the app must be signed (to be published)")
    ap.add_argument("--no-run", action="store_true", help="don't run the node with QEMU")
    args = ap.parse_args()
    node = re.sub(r"-\d+$", "", args.version)  # 0.21.4.4-2 is a newer app with a 0.21.4.4 node
    want = "v" + node
    series = "v" + ".".join(node.split(".")[:2]) + "."  # "v0.21."

    with open(args.apk, "rb") as f:
        whole = f.read()
    try:
        apk = zipfile.ZipFile(args.apk)
    except zipfile.BadZipFile as e:
        check(False, "the app can be opened", str(e))
        return 1
    names = apk.namelist()
    check(apk.testzip() is None, "the app opens and every file in it is intact (%d files)" % len(names))

    print("\n== The app ==")
    facts = app_facts(apk)
    check(facts["package"] == APP_ID, "app ID is " + APP_ID, "it is %s" % facts["package"])
    check(facts["versionName"] == args.version, "version name is " + args.version, "it is %s" % facts["versionName"])
    print("      version number %s, Android %s and up (made for %s), permissions: %s" % (
        facts["versionCode"], facts["minSdkVersion"], facts["targetSdkVersion"], ", ".join(facts["permissions"])))
    for need in ["AndroidManifest.xml", "classes.dex", "resources.arsc", NODE, "assets/index.html"]:
        check(need in names, need + " is in the app")
    suffix = re.search(r"-(\d+)$", args.version)
    from_3 = ([int(n) for n in node.split(".")], int(suffix.group(1)) if suffix else 1) > ([0, 21, 4, 4], 2)
    if from_3:
        code = apk.read("classes.dex") if "classes.dex" in names else b""
        check(b"WalletFolders" in code, "it has the code that keeps every wallet in the list after a restore (restore.sh tests that code)")
        check(b"NodeProcess" in code, "it has the code that starts the node without its list if a damaged wallet stops it (damaged.sh tests that code)")
    old = None
    if args.older_than:
        old = zipfile.ZipFile(args.older_than)
        was = app_facts(old)
        print("      the published app: version %s, version number %s" % (was["versionName"], was["versionCode"]))
        check(facts["package"] == was["package"], "same app ID as the published app")
        check(isinstance(facts["versionCode"], int) and isinstance(was["versionCode"], int)
              and facts["versionCode"] > was["versionCode"],
              "version number is higher than the published app's, so phones take it as an update",
              "%s, published %s" % (facts["versionCode"], was["versionCode"]))
        check((facts["minSdkVersion"], facts["targetSdkVersion"]) == (was["minSdkVersion"], was["targetSdkVersion"]),
              "same Android versions as the published app")
        wanted = set(was["permissions"]) | ({DOWNLOADS} if from_3 else set())
        check(set(facts["permissions"]) == wanted, "same permissions as the published app" +
              (", and on Android 8 and 9 the one for backups in Downloads" if from_3 else ""),
              "different: " + ", ".join(set(facts["permissions"]) ^ wanted) if set(facts["permissions"]) != wanted else "")

    print("\n== Its node (%s) ==" % NODE)
    node = apk.read(NODE) if NODE in names else b""
    elf = len(node) > 64 and node[:4] == b"\x7fELF"
    if elf:
        e_type, e_machine = struct.unpack("<HH", node[16:20])
        check(node[4] == 2 and e_machine == 183 and e_type == 3,
              "an ARM64 Linux/Android program, built to run from any address (as Android requires)",
              "class %d, machine %d, type %d" % (node[4], e_machine, e_type))
        check(b"/system/bin/linker64" in node[:4096], "uses Android's own program loader")
        own = [n[len(LIBS):] for n in names if n.startswith(LIBS) and n != LIBS]
        missing = [lib for n in own for lib in needed_libraries(apk.read(LIBS + n)) if lib not in own and lib not in ANDROID_LIBS]
        check(not missing, "every library it needs is Android's own or in the app (in the app: %s)" % ", ".join(sorted(own)),
              "missing: " + ", ".join(missing) if missing else "")
        if from_3:
            for n in sorted(own):
                for page in PAGES:
                    why = cannot_load(apk.read(LIBS + n), page)
                    check(not why, "%s can be loaded on phones with memory pages of %d KB" % (n, page // 1024), why)
    else:
        check(False, "the node is a program", "it is not an ELF file")
    found = sorted(set(m.group().decode() for m in re.finditer(re.escape(series.encode()) + rb"[\x21-\x7e]*", node)))
    versions = sorted(v for v in found if re.fullmatch(r"v[\d.]+(-[\w.-]+)?", v))
    check(versions == [want], "version text is exactly " + want, "found " + ", ".join(versions or ["none"]))
    # The node puts the credit line together when it runs: "The %s developers" with this name in it.
    check(contains(node, "FierCoin Core and Litecoin Core"), "the credit names the Litecoin Core developers "
          "(\"FierCoin Core and Litecoin Core\")")
    for kind, link in (("website", WEBSITE), ("source code", SOURCE), ("bug report", ISSUES)):
        check(contains(node, link), "has the " + kind + " link (" + link + ")")

    print("\n== No old link anywhere in the app ==")
    bad = []
    for name in names:
        data = apk.read(name)
        for old_link in OLD_LINKS:
            if contains(data, old_link):
                bad.append("%s has \"%s\"" % (name, old_link))
            for text in png_texts(data) if name.endswith(".png") else []:
                if contains(text, old_link):
                    bad.append("%s (text inside the picture) has \"%s\"" % (name, old_link))
    for old_link in OLD_LINKS:
        if contains(whole, old_link):
            bad.append("the app file itself (file names, notes, signature) has \"%s\"" % old_link)
    check(not bad, "no \"fiercoin.org\" or \"fiercoin-project\" in any of the %d files (plain text, UTF-16 both "
          "byte orders, text in pictures) or in the app file itself" % len(names), "; ".join(bad))

    print("\n== Licenses (assets/licenses) ==")
    lic = {n[len("assets/licenses/"):]: apk.read(n) for n in names if n.startswith("assets/licenses/") and not n.endswith("/")}
    print("      files: " + ", ".join(sorted(lic)))
    def text(name):  # a license file as one line, so a line break in the middle of a sentence doesn't matter
        return " ".join(lic.get(name, b"").decode("utf-8", "replace").split())
    mit = text("FierCoin-LICENSE.txt")
    check("Permission is hereby granted, free of charge" in mit and "THE SOFTWARE IS PROVIDED \"AS IS\"" in mit,
          "FierCoin-LICENSE.txt is the full MIT license")
    for holder in ["The Bitcoin Core developers", "The Litecoin Core developers", "The FierCoin Core developers"]:
        check(holder in mit, "FierCoin-LICENSE.txt names " + holder)
    qr = text("qrcode-generator-LICENSE.txt")
    check("Kazuhiko Arase" in qr and "Permission is hereby granted, free of charge" in qr
          and "OTHER DEALINGS IN THE SOFTWARE" in qr, "qrcode-generator-LICENSE.txt is complete (%d bytes)"
          % len(lic.get("qrcode-generator-LICENSE.txt", b"")))
    jsqr = text("jsQR-LICENSE.txt")
    check("Apache License" in jsqr and "END OF TERMS AND CONDITIONS" in jsqr, "jsQR-LICENSE.txt is complete")
    if os.path.isdir(SOURCE_LICENSES):
        for n in sorted(os.listdir(SOURCE_LICENSES)):
            with open(os.path.join(SOURCE_LICENSES, n), "rb") as f:
                check(lic.get(n) == f.read(), n + " is the same as in android-app/assets/licenses")
        web = os.path.join(WEB_WALLET_LICENSES, "qrcode-generator-LICENSE.txt")
        if os.path.isfile(web):
            with open(web, "rb") as f:
                check(lic.get("qrcode-generator-LICENSE.txt") == f.read(),
                      "the web wallet's qrcode-generator-LICENSE.txt is the same complete file")

    if old is not None:
        print("\n== What is different from the published app ==")
        before = {i.filename: i.CRC for i in old.infolist()}
        after = {i.filename: i.CRC for i in apk.infolist()}
        for n in sorted(set(before) | set(after)):
            if n.startswith("META-INF/"):
                continue  # the signature
            if n not in before:
                print("      new:     " + n)
            elif n not in after:
                print("      removed: " + n)
            elif before[n] != after[n]:
                print("      changed: " + n)

    print("\n== The signature ==")
    signed, certs, how = signature(args.apk)
    if not signed:
        check(not args.signed, "the app is signed", "it is not signed yet") if args.signed else \
            note("the app is not signed yet. Before it goes on the website, the owner signs it with FierCoin's key "
                 "(android-app/sign.sh), and this check runs again with --signed.")
    else:
        print("      " + how)
        check("BROKEN" not in how, "the signature is intact")
        check(certs == [CERT_SHA256], "signed with FierCoin's certificate (the published app's), so phones "
              "accept it as an update", "certificate SHA-256: " + (", ".join(certs) or "none found"))
    if old is not None:
        old_signed, old_certs, _ = signature(args.older_than)
        if old_signed:
            check(old_certs == [CERT_SHA256], "the published app is signed with FierCoin's certificate",
                  ", ".join(old_certs))

    if args.no_run:
        print("\n(Not running the node: --no-run.)")
    else:
        work = tempfile.mkdtemp(prefix="fiercoin-apk-check-")
        try:
            for n in names:
                if n.startswith("lib/arm64-v8a/") and not n.endswith("/"):
                    with open(os.path.join(work, os.path.basename(n)), "wb") as f:
                        f.write(apk.read(n))
            os.chmod(os.path.join(work, "libfiercoind.so"), 0o755)
            out = run_node(work, ["-version"])
            if out is None:
                print("\n(Not running the node: QEMU or Android's system files are missing. Run ./setup.sh first.)")
            else:
                print("\n== Running the node (QEMU, on Android's own system files) ==")
                first = out.split("\n")[0].strip()
                check(first == "FierCoin Core version " + want, "-version starts with \"FierCoin Core version " + want + "\"",
                      "it said \"" + first + "\"")
                flat = " ".join(out.split())
                check(CREDIT in flat, "-version credits \"" + CREDIT + "\"")
                check("<" + WEBSITE + ">" in flat, "-version shows the website link")
                check("<" + SOURCE + ">" in flat, "-version shows the source code link")
                for old_link in OLD_LINKS:
                    check(old_link not in flat.lower(), "-version: no \"" + old_link + "\"")
                flat = " ".join(run_node(work, ["-help"]).split())
                # The real network's ports must not change, or the app could not reach the other nodes.
                check("(default: 29333," in flat, "-help: the real network's port is still 29333")
                check("Listen for JSON-RPC connections on <port> (default: 29332," in flat,
                      "-help: the app's own control port is still 29332")
                for old_link in OLD_LINKS:
                    check(old_link not in flat.lower(), "-help: no \"" + old_link + "\"")
        finally:
            shutil.rmtree(work, ignore_errors=True)

    print("\n%s" % ("All checks passed." if not failed else "%d check(s) FAILED." % failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
