#!/usr/bin/env python3
"""Repack the verified turner RC2 with the 06dee256 Recovery/GUI2 pair."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import stat
import struct
import sys

from elftools.elf.elffile import ELFFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage48"))
from build import align, compress, cpio_entries, decompress, digest, layout
from build import new_entry, pack_cpio, repack_image, require, verify_avb

BASE_SHA = "e9ede605818609f9cbb7725feef7bbfc0490b15200f2d88d85ee87051af3714a"
DONOR_SHA = "e0efade45a5546842421e56ac133827b8774e9357fddeecf0905adb6bd0052ad"
RECOVERY = "system/bin/recovery"
LIBDIR = "system/lib64/"
PRIVATE = LIBDIR + "twrp16/"
GUI = "libgui2.so"
EXTRA = ("android.hardware.secure_element-V1-ndk.so", "android.se.omapi-V1-ndk.so")


def index(entries):
    files = {e["name"]: e for e in entries}
    require(len(files) == len(entries), "duplicate archive path")
    return files


def donor_entries(data):
    require(data[:8] == b"ANDROID!", "expected Android recovery image")
    kernel, ramdisk, _, header = struct.unpack_from("<4I", data, 8)
    version, = struct.unpack_from("<I", data, 40)
    require(kernel == 0 and version == 4 and header == 1584, "unexpected donor header")
    start = align(header)
    require(0 < ramdisk <= len(data) - start, "donor ramdisk is out of bounds")
    return index(cpio_entries(decompress(data[start:start + ramdisk])))


def elf_metadata(body):
    elf = ELFFile(BytesIO(body))
    require(elf["e_machine"] == "EM_AARCH64", "expected AArch64 ELF")
    dynamic = elf.get_section_by_name(".dynamic")
    symbols = elf.get_section_by_name(".dynsym")
    needed = [tag.needed for tag in dynamic.iter_tags("DT_NEEDED")]
    imports, exports = set(), set()
    for symbol in symbols.iter_symbols():
        if not symbol.name or symbol["st_info"]["bind"] == "STB_LOCAL":
            continue
        if symbol["st_shndx"] == "SHN_UNDEF":
            if symbol["st_info"]["bind"] != "STB_WEAK":
                imports.add(symbol.name)
        elif symbol["st_other"]["visibility"] in ("STV_DEFAULT", "STV_PROTECTED"):
            exports.add(symbol.name)
    return needed, imports, exports


def link_check(files, changes):
    pending = [RECOVERY]
    visited = {}
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        payload = changes[path] if path in changes else files[path]["body"]
        needed, imports, exports = visited[path] = elf_metadata(payload)
        for name in needed:
            match = next((d + name for d in (PRIVATE, LIBDIR)
                          if d + name in changes or d + name in files), None)
            require(match is not None, f"missing dependency {name} for {path}")
            pending.append(match)
    available = set().union(*(item[2] for item in visited.values()))
    unresolved = {path: imports - available for path, (_, imports, _) in visited.items()
                  if imports - available}
    return visited, unresolved


def build(base, donor, output):
    require(output.resolve() not in (base.resolve(), donor.resolve()), "output overlaps input")
    data, upstream = base.read_bytes(), donor.read_bytes()
    require(digest(data) == BASE_SHA and digest(upstream) == DONOR_SHA, "input checksum mismatch")
    info, avb = layout(data), verify_avb(data)
    f0, f1 = info["fragments"]
    entries = cpio_entries(decompress(f1))
    old = index(entries)
    merged = index(cpio_entries(decompress(f0))) | old
    source = donor_entries(upstream)
    require(b"06dee256\0" in source[RECOVERY]["body"], "donor is missing version marker")
    changes = {RECOVERY: source[RECOVERY]["body"], PRIVATE + GUI: source[LIBDIR + GUI]["body"]}
    require(set(changes) <= old.keys(), "missing RC2 replacement target")
    additions = []
    next_inode = max(e["fields"][0] for e in entries) + 1
    for name in EXTRA:
        target = PRIVATE + name
        require(target not in merged and LIBDIR + name not in merged, "unexpected library collision")
        entry = source[LIBDIR + name]
        require(stat.S_ISREG(entry["fields"][1]), "donor library must be regular")
        changes[target] = entry["body"]
        additions.append(new_entry(target, entry["body"], 0o100644, next_inode))
        next_inode += 1
    _, before = link_check(merged, {})
    closure, after = link_check(merged, changes)
    regressions = {p: sorted(s - before.get(p, set())) for p, s in after.items()
                   if s - before.get(p, set())}
    require(not regressions, f"new unresolved strong ELF symbols: {regressions}")
    result = repack_image(data, info, avb, [f0, compress(pack_cpio(entries, changes, additions))])
    new_f0, new_f1 = layout(result)["fragments"]
    require(new_f0 == f0, "platform ramdisk changed")
    actual = index(cpio_entries(decompress(new_f1)))
    require(set(actual) == set(old) | set(changes), "unexpected archive paths")
    for name, entry in actual.items():
        if name in changes:
            require(entry["body"] == changes[name], f"payload mismatch: {name}")
        else:
            require(entry["raw"] == old[name]["raw"], f"unexpected update: {name}")
    report = dict(status="STATIC_CHECKED_NOT_DEVICE_TESTED", base_sha256=BASE_SHA,
                  donor_sha256=DONOR_SHA, image_sha256=digest(result), size=len(result),
                  changed=sorted(changes), dependency_closure_count=len(closure),
                  baseline_unresolved_symbols={p: sorted(s) for p, s in before.items()})
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(result)
    output.with_suffix(".verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("base", "donor", "output"):
        parser.add_argument("--" + argument, required=True, type=Path)
    args = parser.parse_args()
    build(args.base, args.donor, args.output)
