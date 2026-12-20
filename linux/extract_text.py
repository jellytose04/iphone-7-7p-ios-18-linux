#!/usr/bin/env python3
"""extract_text.py <macho-object> <out.bin>: write the bytes of __TEXT,__text.

Used by build-tools.sh to turn the openra1n payload .S files, assembled to
Mach-O objects, into raw shellcode blobs (same bytes the Mach-O toolchain's
objcopy/vmacho step produces).
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import macho


def main():
    if len(sys.argv) != 3:
        sys.stderr.write('usage: extract_text.py <macho-object> <out.bin>\n')
        sys.exit(1)
    m = macho.MachO(sys.argv[1])
    sec = None
    for s in m.sections:
        if s['sectname'] == b'__text' and s['segname'] == b'__TEXT':
            sec = s
            break
    if sec is None:
        sys.stderr.write('extract_text: no __TEXT,__text section in %s\n' % sys.argv[1])
        sys.exit(1)
    data = m.slice_bytes(sec['offset'], sec['size'])
    if len(data) != sec['size']:
        sys.stderr.write('extract_text: short section read in %s\n' % sys.argv[1])
        sys.exit(1)
    with open(sys.argv[2], 'wb') as f:
        f.write(data)


if __name__ == '__main__':
    main()
