#!/usr/bin/env python3
"""Build a turner Keystore2-local test from RC3 and the matched stock files."""
import argparse
from collections import defaultdict
from io import BytesIO
from pathlib import Path
import posixpath
import stat
import subprocess
import sys

from elftools.elf.elffile import ELFFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage48"))
from build import compress, cpio_entries, decompress, digest, layout
from build import new_entry, pack_cpio, repack_image, require, verify_avb

BASE = "4a558c8ed44dc30b10f5f4ca7b66f6e3e3380aeeef803eff03b865938ed61786"
STOCK = "d03088ea6163bad9abae09e0e1cd35b542e3b1f6774161e0378c5a968b951e28"
MISIGHT = "f0f98c7b88b12906a9a740053acae142224f8d47a7f59ff95f8eeacadfcb8eab"
ROOT = "system/etc/hybrid/"
BINDER = ROOT + "twrpbinder/"
LIB = ROOT + "ks2lib/"
DAEMON = ROOT + "ks2/keystore2"
LAUNCHER = "system/bin/turner-ks2-sup.sh"
SEARCH = ("system/lib64/twrp16/", "system/lib64/")
PRELOADS = ("libfaultlog.so", "liblogcapture.so", "libkmsglog.so")


def get_body(files, path):
    seen = set()
    while path in files and path not in seen:
        seen.add(path)
        entry = files[path]
        body = entry["body"]
        if not stat.S_ISLNK(entry["fields"][1]):
            return body
        link = body.decode()
        path = (link.lstrip("/") if link.startswith("/") else
                posixpath.normpath(posixpath.join(posixpath.dirname(path), link)))
    return b""


def elf_info(data):
    elf = ELFFile(BytesIO(data))
    require(elf["e_machine"] == "EM_AARCH64", "expected an ARM64 ELF")
    dynamic = elf.get_section_by_name(".dynamic")
    needed = [tag.needed for tag in dynamic.iter_tags("DT_NEEDED")]
    vneed = elf.get_section_by_name(".gnu.version_r")
    vdef = elf.get_section_by_name(".gnu.version_d")
    versions = elf.get_section_by_name(".gnu.version")
    requires = {a["vna_other"]: a.name for _, aux in vneed.iter_versions() for a in aux} if vneed else {}
    provides = {v["vd_ndx"]: next(aux).name for v, aux in vdef.iter_versions()} if vdef else {}
    imports, exports = set(), defaultdict(set)
    for index, sym in enumerate(elf.get_section_by_name(".dynsym").iter_symbols()):
        if not sym.name or sym["st_info"]["bind"] == "STB_LOCAL":
            continue
        raw = versions.get_symbol(index)["ndx"] if versions else None
        version = raw & 0x7fff if isinstance(raw, int) else None
        if sym["st_shndx"] == "SHN_UNDEF":
            if sym["st_info"]["bind"] != "STB_WEAK":
                imports.add((sym.name, requires.get(version)))
        elif sym["st_other"]["visibility"] in ("STV_DEFAULT", "STV_PROTECTED"):
            exports[sym.name].add(provides.get(version))
    return needed, imports, exports


def collect(files, stock, ext, i18n):
    daemon = (stock / "bin/keystore2").read_bytes()
    require(digest(daemon) == STOCK, "unexpected stock Keystore2")
    require(digest((ext / "lib64/libmisight.so").read_bytes()) == MISIGHT, "unexpected MiSight")
    pack = {DAEMON: daemon}
    visited = {"keystore2": elf_info(daemon)}
    pending = list(visited["keystore2"][0])
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        private = get_body(files, BINDER + name)
        existing = next((b for folder in SEARCH if (b := get_body(files, folder + name))
                         .startswith(b"\x7fELF")), b"")
        sources = (stock / "lib64" / name, ext / "lib64" / name, i18n / "lib64" / name)
        source = next((p for p in sources if p.is_file() and not p.is_symlink()), None)
        body = private or (source.read_bytes() if source else existing)
        require(body.startswith(b"\x7fELF"), f"missing dependency {name}")
        if not private and body != existing:
            pack[LIB + name] = body
        visited[name] = elf_info(body)
        pending.extend(visited[name][0])
    provided = defaultdict(set)
    imports = set()
    unversioned_preload_exports = set()
    for name in PRELOADS:
        body = get_body(files, ROOT + name)
        visited[name] = elf_info(body)
        if ELFFile(BytesIO(body)).get_section_by_name(".gnu.version") is None:
            unversioned_preload_exports.update(visited[name][2])
    for _, required, exports in visited.values():
        imports.update(required)
        for name, versions in exports.items():
            provided[name].update(versions)
    unresolved = sorted(f"{name}@{version or '*'}" for name, version in imports
                        if name not in provided or (version and version not in provided[name]
                            and not (version == "LIBBINDER" and name in unversioned_preload_exports)))
    require(not unresolved, f"unresolved versioned ELF imports: {unresolved}")
    return pack


def build(base, stock, ext, i18n, output):
    require(base.resolve() != output.resolve(), "output overlaps input")
    data = base.read_bytes()
    require(digest(data) == BASE, "expected RC3 A")
    info, avb = layout(data), verify_avb(data)
    f0, f1 = info["fragments"]
    platform = {e["name"]: e for e in cpio_entries(decompress(f0))}
    recovery = cpio_entries(decompress(f1))
    original = {e["name"]: e for e in recovery}
    files = platform | original
    updates = collect(files, stock, ext, i18n)
    launcher = original[LAUNCHER]["body"]
    daemon_line = b"daemon=/mnt/system/system/bin/keystore2\n"
    libs_line = b":/mnt/system/system/lib64:/apex/com.android.i18n/lib64:"
    require(launcher.count(daemon_line) == launcher.count(libs_line) == 1, "unexpected launcher")
    launcher = launcher.replace(daemon_line, b"daemon=/" + DAEMON.encode() + b"\n")
    launcher = launcher.replace(libs_line, b":/" + LIB.rstrip("/").encode() + b":")
    subprocess.run(["sh", "-n"], input=launcher, check=True)
    updates[LAUNCHER] = launcher
    duplicate_paths = set()
    for name, entry in original.items():
        other = platform.get(name)
        fields = entry["fields"]
        if (name.startswith("system/lib64/") and other and stat.S_ISREG(fields[1])
            and fields[4] == 1 and fields[1:] == other["fields"][1:]
            and entry["body"] == other["body"]):
            duplicate_paths.add(name)
    require(not (updates.keys() & duplicate_paths), "replacement overlaps duplicate")
    filtered = [e for e in recovery if e["name"] not in duplicate_paths]
    next_inode = max(e["fields"][0] for e in recovery) + 1
    extra = [new_entry(path, updates[path], 0o100644, next_inode + i)
             for i, path in enumerate(sorted(updates.keys() - original.keys()))]
    packed = compress(pack_cpio(filtered, updates, extra))
    result = repack_image(data, info, avb, [f0, packed])
    f0_check, f1_check = layout(result)["fragments"]
    require(f0_check == f0, "platform fragment changed")
    final = {e["name"]: e for e in cpio_entries(decompress(f1_check))}
    require(final.keys() == (original.keys() - duplicate_paths) | updates.keys(), "unexpected paths")
    for path, entry in final.items():
        if path in updates:
            require(entry["body"] == updates[path], f"update differs for {path}")
        else:
            require(entry["raw"] == original[path]["raw"], f"entry changed: {path}")
    output.write_bytes(result)
    print(f"{digest(result)}  {output.name}")
    print(f"Removed {len(duplicate_paths)} identical overlays, updated {len(updates)} entries")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "stock", "ext", "i18n", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    build(args.base, args.stock, args.ext, args.i18n, args.output)
