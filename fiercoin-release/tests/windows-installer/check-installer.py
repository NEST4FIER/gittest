#!/usr/bin/env python3
"""Checks a FierCoin Windows installer before it goes on the website.

    python3 check-installer.py FierCoin-Setup-Windows.exe 0.21.4.4

It unpacks the installer and checks:

  1. Every program: its version text is exactly "v<version>" (no commit hash, no "-dirty", no
     "-unk"); its Windows file details (Properties > Details in Windows) say <version> and give
     the credit; and it holds the credit line exactly as the programs print it ("The %s
     developers" with "FierCoin Core and Litecoin Core").
  2. The links are the project's real ones, and the old ones ("fiercoin.org",
     "fiercoin-project") are nowhere: not in the programs, not in the other files, and not in
     the installer's own text. It reads text stored as plain bytes and as Windows wide
     characters (in both byte orders), also inside zlib- and gzip-compressed data (the wallet's
     translations and pictures, PDF pages, .gz files). A file packed in another way (zip, 7z,
     cab, xz, bzip2, ...) is a FAIL, because it can't look inside.
  3. The installer's own text (what Windows' list of apps shows) says <version> and has the
     website link, and the Windows file details of the installer and the uninstaller say
     <version> and give the credit.
  4. Nothing unexpected: no program it doesn't know, and no file packed twice.
  5. It runs the command-line programs with Wine and reads what they print. Without Wine this is
     a FAIL, unless you pass --no-run.

Needs: python3, 7z (p7zip-full), and wine (or --no-run).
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
import zlib

OLD_LINKS = ["fiercoin.org", "fiercoin-project"]
WEBSITE = "https://nest4fier.github.io/gittest/fiercoin/"
SOURCE = "https://github.com/NEST4FIER/gittest/tree/HEAD/fiercoin-release"
ISSUES = "https://github.com/NEST4FIER/gittest/issues"
CREDIT = "The FierCoin Core and Litecoin Core developers"
# The programs print the credit by putting "FierCoin Core and Litecoin Core" into "The %s
# developers" (the wallet's About window and splash screen, and --version). Both pieces must be
# there exactly, as the C strings the programs use.
PRINTED_CREDIT = [b"The %s developers\x00", b"FierCoin Core and Litecoin Core\x00"]

# The programs in the installer, and the links each one carries. (All of them carry the
# version and the credit line.) A new program needs a line here, or the check fails.
PROGRAMS = {
    "fiercoin-qt.exe": {"website": WEBSITE, "bug report": ISSUES, "source code": SOURCE},
    "daemon/fiercoind.exe": {"website": WEBSITE, "bug report": ISSUES, "source code": SOURCE},
    "daemon/fiercoin-wallet.exe": {"bug report": ISSUES},
    "daemon/fiercoin-cli.exe": {},
    "daemon/fiercoin-tx.exe": {},
}
# The other programs an installer holds: the uninstaller, and the installer's own helpers in
# $PLUGINSDIR (they only run while installing).
UNINSTALLER = "uninstall.exe"
HELPERS = "$pluginsdir/"

# Packed files it can't look inside.
CANT_READ = [(b"PK\x03\x04", "zip"), (b"7z\xbc\xaf\x27\x1c", "7z"), (b"MSCF", "cab"),
             (b"\xfd7zXZ\x00", "xz"), (b"BZh", "bzip2"), (b"Rar!", "rar"),
             (b"\x28\xb5\x2f\xfd", "zstd"), (b"\x5d\x00\x00", "lzma"), (b"\xd0\xcf\x11\xe0", "msi/ole")]


def cant_read(data):
    """The kinds of packing in this file that this checker can't look inside. A PDF counts: its
    text is often packed (for example ASCII85 over zlib) or split into pieces."""
    kinds = [kind for magic, kind in CANT_READ if data.startswith(magic)]
    return kinds + (["PDF"] if b"%PDF-" in data[:1024] else [])  # a PDF may start a little way in

checks = 0
failed = 0


def check(ok, what, detail=""):
    global checks, failed
    checks += 1
    if not ok:
        failed += 1
    print(("ok    " if ok else "FAIL  ") + what + (": " + detail if detail else ""))
    return ok


def encodings(text):
    """The text as plain bytes and as Windows wide characters (UTF-16, both byte orders)."""
    return [text.encode("ascii"), text.encode("utf-16-le"), text.encode("utf-16-be")]


def contains(data, text):
    low = data.lower()
    return any(b in low for b in encodings(text.lower()))


STREAM_START = re.compile(rb"\x78[\x01\x5e\x9c\xda]|\x1f\x8b\x08")   # zlib, gzip


def unpacked_streams(data, limit=256 << 20):
    """Every complete zlib or gzip stream inside data, unpacked."""
    view = memoryview(data)
    pos = 0
    while True:
        m = STREAM_START.search(data, pos)
        if not m:
            return
        start = m.start()
        unpacker = zlib.decompressobj(31 if data[start] == 0x1F else 15)
        parts, size, at = [], 0, start
        try:
            while not unpacker.eof and at < len(data) and size <= limit:
                piece = view[at:at + 65536]
                parts.append(unpacker.decompress(piece))
                size += len(parts[-1])
                at += len(piece)
        except zlib.error:
            pos = start + 1  # not a stream after all
            continue
        if unpacker.eof:
            yield b"".join(parts)
            pos = at - len(unpacker.unused_data)
        else:
            pos = start + 1


def old_links_in(data):
    """The old links found in data, also inside its compressed parts."""
    found = [old for old in OLD_LINKS if contains(data, old)]
    for part in unpacked_streams(data):
        found += [old + " (in compressed data)" for old in OLD_LINKS if contains(part, old)]
    return sorted(set(found))


def strings_starting(data, prefix):
    """Every plain and wide-character string in data that starts with prefix, up to its end."""
    found = set()
    for m in re.finditer(re.escape(prefix.encode("ascii")) + rb"[\x20-\x7e]*", data):
        found.add(m.group().decode("ascii"))
    wide = re.escape(prefix.encode("utf-16-le")) + rb"(?:[\x20-\x7e]\x00)*"
    for m in re.finditer(wide, data):
        found.add(m.group().decode("utf-16-le"))
    return found


def text_runs(data):
    """The readable strings in data: plain, and Windows wide characters."""
    runs = {m.group().decode("ascii") for m in re.finditer(rb"[\x20-\x7e]{4,}", data)}
    runs |= {m.group().decode("utf-16-le") for m in re.finditer(rb"(?:[\x20-\x7e]\x00){4,}", data)}
    return runs


def version_info(data):
    """A program's Windows file details: ({"FILEVERSION": .., "PRODUCTVERSION": ..}, {name: text}).

    None if it has none. These are what Windows shows under Properties > Details.
    """
    try:
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[:2] != b"MZ" or data[pe:pe + 4] != b"PE\0\0":
            return None
        sections_count, optional_size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
        opt = pe + 24
        directories = opt + (112 if struct.unpack_from("<H", data, opt)[0] == 0x20B else 96)
        resources_rva = struct.unpack_from("<I", data, directories + 2 * 8)[0]
        sections = []
        for i in range(sections_count):
            vsize, va, rawsize, raw = struct.unpack_from("<IIII", data, opt + optional_size + 40 * i + 8)
            sections.append((va, max(vsize, rawsize), raw))

        def offset(rva):
            for va, size, raw in sections:
                if va <= rva < va + size:
                    return rva - va + raw
            raise ValueError("address outside the file")

        def entries(at):
            named, numbered = struct.unpack_from("<HH", data, at + 12)
            return [struct.unpack_from("<II", data, at + 16 + 8 * i) for i in range(named + numbered)]

        if not resources_rva:
            return None
        base = offset(resources_rva)
        for kind, target in entries(base):
            if kind == 16 and target & 0x80000000:  # 16: the version details
                for _, t2 in entries(base + (target & 0x7FFFFFFF)):
                    for _, t3 in entries(base + (t2 & 0x7FFFFFFF)):
                        rva, size = struct.unpack_from("<II", data, base + t3)
                        return parse_version_info(data[offset(rva):offset(rva) + size])
    except (struct.error, ValueError, IndexError, UnicodeDecodeError):
        return None
    return None


def parse_version_info(buf):
    def align(x):
        return (x + 3) & ~3

    def block(at):  # length, value length, value type, name, where the value starts
        length, value_length, value_type = struct.unpack_from("<HHH", buf, at)
        end = at + 6
        while buf[end:end + 2] != b"\0\0":
            end += 2
        return length, value_length, value_type, buf[at + 6:end].decode("utf-16-le"), align(end + 2)

    length, value_length, _, name, at = block(0)
    if name != "VS_VERSION_INFO" or value_length < 52:
        return None
    signature, _, fms, fls, pms, pls = struct.unpack_from("<6I", buf, at)
    if signature != 0xFEEF04BD:
        return None
    fixed = {"FILEVERSION": "%d.%d.%d.%d" % (fms >> 16, fms & 0xFFFF, fls >> 16, fls & 0xFFFF),
             "PRODUCTVERSION": "%d.%d.%d.%d" % (pms >> 16, pms & 0xFFFF, pls >> 16, pls & 0xFFFF)}
    strings = {}

    def walk(start, end, depth):  # VS_VERSION_INFO > StringFileInfo > one table > the strings
        at = start
        while at + 6 <= end:
            length, value_length, value_type, name, value = block(at)
            if length == 0:
                break
            if depth == 2 and value_type == 1:
                strings[name] = buf[value:value + 2 * value_length].decode("utf-16-le", "replace").rstrip("\0")
            elif (depth == 0 and name == "StringFileInfo") or depth == 1:
                walk(align(value + (value_length if value_type == 0 else 2 * value_length)), at + length, depth + 1)
            at = align(at + length)

    walk(align(at + value_length), length, 0)
    return fixed, strings


def check_version_info(data, label, version):
    info = version_info(data)
    if not check(info is not None, label + ": has Windows file details"):
        return
    fixed, strings = info
    got = [fixed["FILEVERSION"], fixed["PRODUCTVERSION"], strings.get("FileVersion", "none"), strings.get("ProductVersion", "none")]
    check(got == [version] * 4, label + ": Windows file details say " + version,
          "file version %s, product version %s, and as text: %s, %s" % tuple(got))
    legal = strings.get("LegalCopyright", "")
    check(legal.endswith(CREDIT), label + ": Windows file details credit the Litecoin Core developers", "it says \"" + legal + "\"")


def nsis_parts(path):
    """The installer's own text (NSIS calls it the header), everything it packs, and the program
    in front of it. Returns (parts, None) or (None, why it can't read them).

    An NSIS installer is a small program followed by one compressed block. 7z unpacks the files
    but not the installer's own texts (web link, version, registry entries), so this reads the
    block directly. It reads the "solid LZMA" kind, which is what FierCoin's setup script uses.
    """
    with open(path, "rb") as f:
        data = f.read()
    for at in range(0, len(data) - 28, 512):
        if data[at + 4:at + 20] == b"\xef\xbe\xad\xdeNullsoftInst":
            break
    else:
        return None, "it is not an NSIS installer"
    flags, _, _, _, _, header_size, following = struct.unpack("<7I", data[at:at + 28])
    body = data[at + 28:at + following - (0 if flags & 4 else 4)]  # flag 4: no checksum at the end
    unreadable = "it is not packed as one solid LZMA block (SetCompressor /SOLID lzma in the setup script)"
    if len(body) < 6 or body[0] >= 9 * 5 * 5 or body[5] != 0:
        return None, unreadable
    props = body[0]
    out = bytearray()
    try:
        unpacker = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[{
            "id": lzma.FILTER_LZMA1, "dict_size": struct.unpack("<I", body[1:5])[0],
            "lc": props % 9, "lp": props // 9 % 5, "pb": props // 45}])
        for pos in range(5, len(body), 1 << 20):
            out += unpacker.decompress(body[pos:pos + (1 << 20)])
    except lzma.LZMAError:
        pass  # the end of the block
    except ValueError:
        return None, unreadable
    if len(out) < 4 or struct.unpack("<I", out[:4])[0] & 0x7FFFFFFF != header_size:
        return None, unreadable
    return {"header": bytes(out[4:4 + header_size]), "block": bytes(out), "stub": data[:at], "raw": data}, None


def listed_paths(installer):
    """The path of every file in the installer, as 7z lists them (a path can appear twice)."""
    done = subprocess.run(["7z", "l", "-slt", installer], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = done.stdout.decode("utf-8", "replace").splitlines()
    if "----------" not in lines:
        return []
    return [line[7:] for line in lines[lines.index("----------"):] if line.startswith("Path = ")]


def wine_output(exe, arg, prefix):
    env = dict(os.environ, WINEPREFIX=prefix, WINEDEBUG="-all",
               WINEDLLOVERRIDES="mscoree,mshtml=;winemenubuilder.exe=d")  # no pop-ups, no menu entries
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
    if not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", args.version):
        ap.error("the version must have four numbers, for example 0.21.4.4")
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
        # Windows doesn't tell "Daemon" from "daemon", so neither does this.
        unpacked = {}
        for folder, _, names in os.walk(files):
            for n in names:
                path = os.path.join(folder, n)
                unpacked[os.path.relpath(path, files).replace(os.sep, "/").lower()] = path
        listed = [p.replace("\\", "/").lower() for p in listed_paths(args.installer)]
        twice = sorted({p for p in listed if listed.count(p) > 1})
        check(listed and not twice, "every file is in the installer once",
              "packed more than once: " + ", ".join(twice) if twice else "" if listed else "7z listed no files")

        print("\n== The programs ==")
        for name, links in PROGRAMS.items():
            path = unpacked.get(name)
            if not check(path is not None, name + " is in the installer"):
                continue
            with open(path, "rb") as f:
                data = f.read()
            # "v0.21.4.4", or a bad one such as "v0.21.4.4-b6b5a1e-dirty". Not help text like "v0.21.0 and up".
            versions = sorted(v for v in strings_starting(data, series) if re.fullmatch(r"v\d+\.\d+\.\d+\.\d+(-[\w.-]+)?", v))
            check(versions == [want], name + ": version text is exactly " + want, "found " + ", ".join(versions or ["none"]))
            check_version_info(data, name, args.version)
            missing = [p.decode()[:-1] for p in PRINTED_CREDIT if p not in data]
            check(not missing, name + ": the credit it prints names the Litecoin Core developers",
                  "missing \"" + "\", \"".join(missing) + "\"" if missing else "")
            found = old_links_in(data)
            for old in OLD_LINKS:
                hits = [f for f in found if f.startswith(old)]
                check(not hits, name + ": no \"" + old + "\"", "; ".join(hits))
            for kind, link in links.items():
                check(contains(data, link), name + ": has the " + kind + " link")

        print("\n== Every other file in the installer ==")
        bad, unknown, closed = [], [], []
        others = sorted(p for p in unpacked if p not in PROGRAMS)
        for rel in others:
            with open(unpacked[rel], "rb") as f:
                data = f.read()
            shown = os.path.relpath(unpacked[rel], files).replace(os.sep, "/")  # its name as packed
            if data[:2] == b"MZ" and rel != UNINSTALLER and not rel.startswith(HELPERS):
                unknown.append(shown)
            closed += ["%s (%s)" % (shown, kind) for kind in cant_read(data)]
            bad += [shown + " has \"" + old + "\"" for old in old_links_in(data)]
        check(not unknown, "no program that this checker doesn't know",
              "add it to PROGRAMS in check-installer.py, with its checks: " + ", ".join(unknown) if unknown else "")
        check(not closed, "no packed file or PDF that this checker can't look inside",
              ", ".join(closed) + ": open each one and search it for the old links by hand, or leave it out"
              if closed else "")
        check(not bad, "no old link in the %d other files" % len(others), "; ".join(bad))
        license_file = unpacked.get("copying.txt")
        license_text = open(license_file, "rb").read().decode("utf-8", "replace") if license_file else ""
        for holder in ["The Bitcoin Core developers", "The Litecoin Core developers", "The FierCoin Core developers"]:
            check(holder in license_text, "COPYING.txt (the license) names " + holder)

        print("\n== The installer's own text ==")
        for label, path in [("installer", args.installer), ("uninstaller", unpacked.get(UNINSTALLER))]:
            if not check(path is not None, "the " + label + " is there"):
                continue
            parts, why = nsis_parts(path)
            if not check(parts is not None, "the " + label + "'s own text can be read", why):
                continue
            found = sorted(set(old_links_in(parts["block"]) + old_links_in(parts["raw"])))  # its own text, its files, the program in front
            for old in OLD_LINKS:
                hits = [f for f in found if f.startswith(old)]
                check(not hits, label + ": no \"" + old + "\"", "; ".join(hits))
            check_version_info(parts["stub"], label, args.version)
            if label == "installer":
                runs = text_runs(parts["header"])
                said = sorted(r for r in runs if re.fullmatch(r"v?\d+\.\d+\.\d+\.\d+(-[\w.-]+)?", r))
                check(said == [args.version], "installer: its own text (the list of apps) says version " + args.version,
                      "found " + ", ".join(said or ["none"]))
                check(WEBSITE in runs, "installer: its own text (the list of apps) has the website link")

        print()
        if args.no_run:
            print("(Not running the programs: --no-run.)")
        elif not shutil.which("wine"):
            check(False, "Wine is installed, to run the programs", "install it (see README.md), or pass --no-run to skip this part")
        else:
            print("== Running the programs (with Wine) ==")
            prefix = os.path.join(work, "wine")
            first_lines = {
                "daemon/fiercoind.exe": ("--version", "FierCoin Core version " + want),
                "daemon/fiercoin-cli.exe": ("--version", "FierCoin Core RPC client version " + want),
                "daemon/fiercoin-tx.exe": ("-help", "FierCoin Core fiercoin-tx utility version " + want),
                "daemon/fiercoin-wallet.exe": ("-help", "FierCoin Core fiercoin-wallet version " + want),
            }
            for name, (arg, line) in first_lines.items():
                if name not in unpacked:
                    continue  # already a FAIL above
                out = wine_output(unpacked[name], arg, prefix)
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

    print("\n%s" % ("All %d checks passed." % checks if not failed else "%d of %d checks FAILED." % (failed, checks)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
