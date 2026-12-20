#!/usr/bin/env python3
"""Patch palera1n v2.4 Linux binaries for the yoloDFU state on Linux.

palera1n v2.4 embeds libirecovery commit 7ce02c3. In yoloDFU, the iPhone
does not answer the USB serial string request (LIBUSB_ERROR_TIMEOUT), and
_irecv_handle_device_add() drops the device, so palera1n waits for devices
forever. Newer libirecovery retries and falls back to sysfs. This patch makes
the serial read failure non-fatal: it continues with the zeroed serial buffer
(already memset before the read). palera1n only needs the DFU event to run
its embedded checkra1n, which does the PongoOS upload.
"""
import sys

# Unique code windows around the libusb_get_string_descriptor_ascii() result
# check in _irecv_handle_device_add(). Both branch instructions sit at index
# 24 in the window. Replace the conditional "serial read ok" branch with an
# unconditional branch to the success path (close temp handle, emit event).
PATCHES = {
    "x86_64": (
        bytes.fromhex(
            "10feffffb9ff0000004889c7e8cd1607008945e4837de40079468b0518176c0085c07432"
            "8b45e489c7e8c51407004889c2488b05f8a32b004889d1488d15d6640800488d35a76008"
            "004889c7b800000000e828240600b800000000e975030000"
        ),
        bytes.fromhex("eb46"),
    ),
    "aarch64": (
        bytes.fromhex(
            "e20301aae103042a35c80194e03702b9e03742b91f0000718a020054a02600b0"
            "00403d91000040b91f000071a0010054600600f000b047f9130040f9e03742b9"
        ),
        bytes.fromhex("14000014"),
    ),
}


def main():
    if len(sys.argv) != 2:
        print("usage: patch_palera1n.py <palera1n-linux>", file=sys.stderr)
        return 2
    path = sys.argv[1]
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as exc:
        print(f"build-tools: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    if not data.startswith(b"\x7fELF"):
        print(f"build-tools: {path} is not an ELF binary", file=sys.stderr)
        return 1
    for arch, (old, new) in PATCHES.items():
        patched = old[:24] + new + old[26:]
        if data.count(old) == 1:
            with open(path, "r+b") as f:
                f.write(data.replace(old, patched, 1))
                f.truncate()
            print(f"build-tools: patched palera1n ({arch}) for Linux yoloDFU serial timeout", file=sys.stderr)
            return 0
        if data.count(patched) == 1:
            return 0
    print(f"build-tools: {path}: no known palera1n v2.4 Linux pattern found", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
