#!/usr/bin/env python3
"""Build the early-touch A/B test variant from the exact turner RC3."""
import argparse
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage48"))
from build import compress, cpio_entries, decompress, digest, layout
from build import pack_cpio, repack_image, require, verify_avb

BASE_SHA = "4a558c8ed44dc30b10f5f4ca7b66f6e3e3380aeeef803eff03b865938ed61786"
SETUP = "system/bin/turner-setup.sh"
ENVIRONMENT = b'log_msg "step:environment assembled"\n'
ORIGINAL_START = b'\nfire_service vendor.touchfeature-sup\n'
EARLY_START = b'''
# The mounted firmware, linker environment and touch nodes are ready.
# Start touch before the late persist recheck and the vibrator setup.
if is_mounted /vendor && is_mounted /odm &&
   [ -c /dev/xiaomi-touch ] &&
   [ -x /odm/bin/hw/vendor.xiaomi.hw.touchfeature-service ]; then
    log_msg "step:early touch HAL start"
    fire_service vendor.touchfeature-sup
fi
'''
FALLBACK = b'''
if [ "$(getprop init.svc.vendor.touchfeature-sup)" != running ]; then
    fire_service vendor.touchfeature-sup
fi
'''


def update_setup(script):
    require(script.count(ENVIRONMENT) == 1 and script.count(ORIGINAL_START) == 1,
            "unexpected turner setup layout")
    require(script.index(ENVIRONMENT) < script.index(ORIGINAL_START),
            "unexpected service order")
    updated = script.replace(ORIGINAL_START, FALLBACK)
    return updated.replace(ENVIRONMENT, ENVIRONMENT + EARLY_START)


def build(base, output):
    require(base.resolve() != output.resolve(), "output overlaps input")
    data = base.read_bytes()
    require(digest(data) == BASE_SHA, "expected exact RC3 test image")
    info, avb = layout(data), verify_avb(data)
    f0, f1 = info["fragments"]
    entries = cpio_entries(decompress(f1))
    matches = [entry for entry in entries if entry["name"] == SETUP]
    require(len(matches) == 1, "expected one turner setup script")
    updated = update_setup(matches[0]["body"])
    subprocess.run(["sh", "-n"], input=updated, check=True)
    repacked = compress(pack_cpio(entries, {SETUP: updated}, []))
    result = repack_image(data, info, avb, [f0, repacked])
    current_f0, current_f1 = layout(result)["fragments"]
    require(current_f0 == f0, "platform ramdisk changed")
    current = cpio_entries(decompress(current_f1))
    require([entry["name"] for entry in current] == [entry["name"] for entry in entries],
            "archive entry sequence changed")
    for old, new in zip(entries, current):
        if old["name"] == SETUP:
            require(new["body"] == updated, "incorrect setup replacement")
        else:
            require(old["raw"] == new["raw"], f"unexpected change: {old['name']}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(result)
    print(f"{digest(result)}  {output.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.base, args.output)
