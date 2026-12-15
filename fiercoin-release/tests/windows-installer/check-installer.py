#!/usr/bin/env python3
"""Checks a FierCoin Windows installer before it goes on the website.

    python3 check-installer.py FierCoin-Setup-Windows.exe 0.21.4.4

It unpacks the installer and checks every program inside it:

  1. The version text is exactly "v<version>" (no commit hash, no "-dirty", no "-unk").
  2. The credit line names the Litecoin Core developers next to FierCoin's.
  3. The links are the project's real ones, and the old ones ("fiercoin.org",
     "fiercoin-project") are nowhere: not in the programs, not in the other files,
     and not in the installer's own text.
  4. With Wine installed, it also runs the programs and reads what they print.
     (--no-run skips this.)

Needs: python3, 7z (p7zip-full). Optional: wine.
Prints one line per check and exits with 1 if any check failed.
"""
import argparse
import lzma
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

OLD_LINKS = ["fiercoin.org", "fiercoin-project"]
WEBSITE = "https://nest4fier.github.io/gittest/fiercoin/"
SOURCE = "https://github.com/NEST4FIER/gittest/tree/HEAD/fiercoin-release"
ISSUES = "https://github.com/NEST4FIER/gittest/issues"
CREDIT = "The FierCoin Core and Litecoin Core developers"

# The programs in the installer, and the links each one carries. (All of them carry the
# version and the credit line.)
PROGRAMS = {
    "fiercoin-qt.exe": {"website": WEBSITE, "bug report": ISSUES, "source code": SOURCE},
    "daemon/fiercoind.exe": {"website": WEBSITE, "bug report": ISSUES, "source code": SOURCE},
    "daemon/fiercoin-wallet.exe": {"bug report": ISSUES},
    "daemon/fiercoin-cli.exe": {},
    "daemon/fiercoin-tx.exe": {},
}

failed = 0


def check(ok, what, detail=""):
    global failed
    if not ok:
        failed += 1
    print(("ok    " if ok else "FAIL  ") + what + (": " + detail if detail else ""))
    return ok


def both(text):
    """The text as plain bytes and as Windows wide characters (UTF-16)."""
    return [text.encode("ascii"), text.encode("utf-16-le")]


def contains(data, text):
    low = data.lower()
    return any(b in low for b in both(text.lower()))


def strings_starting(data, prefix):
    """Every plain and wide-character string in data that starts with prefix, up to its end."""
    found = set()
    for m in re.finditer(re.escape(prefix.encode("ascii")) + rb"[\x20-\x7e]*", data):
        found.add(m.group().decode("ascii"))
    wide = re.escape(prefix.encode("utf-16-le")) + rb"(?:[\x20-\x7e]\x00)*"
    for m in re.finditer(wide, data):
        found.add(m.group().decode("utf-16-le"))
    return found


def nsis_text(path):
    """The installer's own unpacked data (its texts, then every file), or None.

    An NSIS installer is a small program followed by one compressed block. 7z unpacks the
    files but not the installer's own texts (web link, version, registry entries), so this
    reads the block directly. Works for the "solid LZMA" kind, which is what FierCoin uses.
    """
    with open(path, "rb") as f:
        data = f.read()
    at = -1
    for pos in range(0, len(data) - 28, 512):
        if data[pos + 4:pos + 20] == b"\xef\xbe\xad\xdeNullsoftInst":
            at = pos
            break
    if at < 0:
        return None
    flags, _, _, _, _, _header_size, following = struct.unpack("<7I", data[at:at + 28])
    body = data[at + 28:at + following - (4 if flags & 4 else 0)]
    props = body[0]
    if props >= 9 * 5 * 5 or body[5:6] != b"\x00":
        return None  # not solid LZMA
    filters = [{"id": lzma.FILTER_LZMA1, "dict_size": struct.unpack("<I", body[1:5])[0],
                "lc": props % 9, "lp": props // 9 % 5, "pb": props // 45}]
    unpacker = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=filters)
    out = bytearray()
    try:
        for pos in range(5, len(body), 1 << 20):
            out += unpacker.decompress(body[pos:pos + (1 << 20)])
    except lzma.LZMAError:
        pass  # the end of the block
    return bytes(out) if len(out) > 4 else None


def wine_output(exe, arg, prefix):
    env = dict(os.environ, WINEPREFIX=prefix, WINEDEBUG="-all", WINEDLLOVERRIDES="mscoree,mshtml=")
    env.pop("TMPDIR", None)  # Ubuntu 24.04's wine crashes at start when TMPDIR is set
    env.pop("DISPLAY", None)
    try:
        if not os.path.isdir(prefix):  # first use: let Wine set itself up
            subprocess.run(["wine", "wineboot", "-i"], env=env, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=600)
        done = subprocess.run(["wine", exe, arg], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "could not run: %s" % e
    return done.stdout.decode("utf-8", "replace").replace("\r", "")


def main():
    ap = argparse.ArgumentParser(description="Check a FierCoin Windows installer.")
    ap.add_argument("installer")
    ap.add_argument("version", help="the version it must be, for example 0.21.4.4")
    ap.add_argument("--no-run", action="store_true", help="don't run the programs with Wine")
    args = ap.parse_args()
    want = "v" + args.version
    series = "v" + ".".join(args.version.split(".")[:2]) + "."  # "v0.21."

    work = tempfile.mkdtemp(prefix="fiercoin-installer-check-")
    try:
        files = os.path.join(work, "files")
        unpack = subprocess.run(["7z", "x", "-y", "-o" + files, args.installer],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if not check(unpack.returncode == 0, "7z unpacks the installer"):
            print(unpack.stdout.decode("utf-8", "replace"))
            return 1

        print("\n== The programs ==")
        for name, links in PROGRAMS.items():
            path = os.path.join(files, name)
            if not check(os.path.isfile(path), name + " is in the installer"):
                continue
            with open(path, "rb") as f:
                data = f.read()
            # "v0.21.4.4", or a bad one such as "v0.21.4.4-b6b5a1e-dirty". Not help text like "v0.21.0 and up".
            versions = sorted(v for v in strings_starting(data, series) if re.fullmatch(r"v[\d.]+(-[\w.-]+)?", v))
            check(versions == [want], name + ": version text is exactly " + want, "found " + ", ".join(versions or ["none"]))
            numbers = sorted(v for v in strings_starting(data, series[1:]) if re.fullmatch(r"[\d.]+", v))
            check(numbers == [args.version], name + ": Windows file details say " + args.version, "found " + ", ".join(numbers or ["none"]))
            check(contains(data, "FierCoin Core and Litecoin Core"), name + ": credit names the Litecoin Core developers")
            check(data.find(CREDIT.encode("utf-16-le")) >= 0, name + ": Windows file details credit the Litecoin Core developers")
            for old in OLD_LINKS:
                check(not contains(data, old), name + ": no \"" + old + "\"")
            for kind, link in links.items():
                check(contains(data, link), name + ": has the " + kind + " link")

        print("\n== Every other file in the installer ==")
        bad = []
        count = 0
        for folder, _, names in os.walk(files):
            for n in names:
                path = os.path.join(folder, n)
                rel = os.path.relpath(path, files).replace(os.sep, "/")
                if rel in PROGRAMS:
                    continue
                count += 1
                with open(path, "rb") as f:
                    data = f.read()
                bad += [rel + " has \"" + old + "\"" for old in OLD_LINKS if contains(data, old)]
        check(not bad, "no old link in the %d other files" % count, "; ".join(bad))
        license_file = os.path.join(files, "COPYING.txt")
        license_text = open(license_file, "rb").read().decode("utf-8", "replace") if os.path.isfile(license_file) else ""
        for holder in ["The Bitcoin Core developers", "The Litecoin Core developers", "The FierCoin Core developers"]:
            check(holder in license_text, "COPYING.txt (the license) names " + holder)

        print("\n== The installer's own text ==")
        for label, path in [("installer", args.installer), ("uninstaller", os.path.join(files, "uninstall.exe"))]:
            text = nsis_text(path) if os.path.isfile(path) else None
            if not check(text is not None, "the " + label + "'s own text can be read"):
                continue
            with open(path, "rb") as f:
                text += f.read()  # the Windows file details (version, credit, website) aren't packed
            for old in OLD_LINKS:
                check(not contains(text, old), label + ": no \"" + old + "\"")
            if label == "installer":
                check(contains(text, WEBSITE), "installer: has the website link")
                check(contains(text, args.version), "installer: says version " + args.version)
                check(contains(text, CREDIT), "installer: credits the Litecoin Core developers")

        if args.no_run:
            print("\n(Not running the programs: --no-run.)")
        elif not shutil.which("wine"):
            print("\n(Not running the programs: Wine isn't installed.)")
        else:
            print("\n== Running the programs (with Wine) ==")
            prefix = os.path.join(work, "wine")
            first_lines = {
                "daemon/fiercoind.exe": ("--version", "FierCoin Core version " + want),
                "daemon/fiercoin-cli.exe": ("--version", "FierCoin Core RPC client version " + want),
                "daemon/fiercoin-tx.exe": ("-help", "FierCoin Core fiercoin-tx utility version " + want),
                "daemon/fiercoin-wallet.exe": ("-help", "FierCoin Core fiercoin-wallet version " + want),
            }
            for name, (arg, line) in first_lines.items():
                out = wine_output(os.path.join(files, name), arg, prefix)
                first = out.split("\n")[0].strip()
                check(first == line, name + " " + arg + " starts with \"" + line + "\"", "it said \"" + first + "\"")
                if name == "daemon/fiercoind.exe":
                    flat = " ".join(out.split())
                    check(CREDIT in flat, "fiercoind.exe --version credits the Litecoin Core developers")
                    check("<" + WEBSITE + ">" in flat, "fiercoind.exe --version shows the website link")
                    check("<" + SOURCE + ">" in flat, "fiercoind.exe --version shows the source code link")
                    for old in OLD_LINKS:
                        check(old not in flat.lower(), "fiercoind.exe --version: no \"" + old + "\"")
            subprocess.run(["wineserver", "-k"], env=dict(os.environ, WINEPREFIX=prefix),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print("\n%s" % ("All checks passed." if not failed else "%d check(s) FAILED." % failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
