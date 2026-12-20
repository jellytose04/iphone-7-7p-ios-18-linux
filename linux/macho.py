#!/usr/bin/env python3
"""macho.py: minimal Mach-O reader for the Linux host shims (otool, codesign).

Reads thin and universal (fat) Mach-O files: load commands, sections, dylib load
commands, symbol table.  iOS binaries are little-endian 64-bit Mach-O.
"""
import struct

MH_MAGIC_64 = 0xFEEDFACF
FAT_MAGIC = 0xCAFEBABE
FAT_MAGIC_64 = 0xCAFEBABF
LC_SYMTAB = 0x2
LC_SEGMENT_64 = 0x19
LC_CODE_SIGNATURE = 0x1D
LC_LOAD_DYLIB = 0xC
LC_LAZY_LOAD_DYLIB = 0x20
LC_LOAD_WEAK_DYLIB = 0x80000018
LC_REEXPORT_DYLIB = 0x8000001F
LC_LOAD_UPWARD_DYLIB = 0x80000023
DYLIB_CMDS = (LC_LOAD_DYLIB, LC_LAZY_LOAD_DYLIB, LC_LOAD_WEAK_DYLIB,
              LC_REEXPORT_DYLIB, LC_LOAD_UPWARD_DYLIB)
CPU_ARM64 = 0x0100000C
CPU_X86_64 = 0x01000007


def slices(data):
    """[(offset, size)] of every Mach-O slice in data."""
    if len(data) < 8:
        return []
    magic_be = struct.unpack('>I', data[:4])[0]
    if magic_be in (FAT_MAGIC, FAT_MAGIC_64):
        n = struct.unpack('>I', data[4:8])[0]
        out = []
        for i in range(n):
            if magic_be == FAT_MAGIC:
                cpu, sub, off, size, align = struct.unpack('>iiIII', data[8 + i * 20:8 + (i + 1) * 20])
            else:
                cpu, sub, off, size, align, res = struct.unpack('>iiQQII', data[8 + i * 32:8 + (i + 1) * 32])
            out.append((off, size))
        return out
    if struct.unpack('<I', data[:4])[0] in (MH_MAGIC_64, 0xFEEDFACE):
        return [(0, len(data))]
    return []


def parse_thin(data, base=0):
    """Parse one thin Mach-O at data[base:].  Returns a dict."""
    if base + 32 > len(data):
        raise ValueError('truncated Mach-O header')
    magic, cpu, sub, ftype, ncmds, sizeofcmds, flags, res = struct.unpack_from('<IiiIIIII', data, base)
    if magic not in (MH_MAGIC_64, 0xFEEDFACE):
        raise ValueError('not a Mach-O file')
    is64 = magic == MH_MAGIC_64
    hdr = 32 if is64 else 28
    pos = base + hdr
    end = pos + sizeofcmds
    info = {
        'base': base, 'is64': is64, 'cpu': cpu, 'sub': sub, 'filetype': ftype,
        'ncmds': ncmds, 'sizeofcmds': sizeofcmds, 'flags': flags,
        'commands': [], 'sections': [], 'dylibs': [], 'code_signature': None,
        'text_first_section': None, 'text_fileoff': None, 'symbols': {},
    }
    seg_cmd_size = 72 if is64 else 56
    for _ in range(ncmds):
        if pos + 8 > end:
            break
        cmd, cmdsize = struct.unpack_from('<II', data, pos)
        if cmdsize < 8 or pos + cmdsize > end:
            break
        body = data[pos:pos + cmdsize]
        info['commands'].append((cmd, pos, cmdsize, body))
        if cmd == LC_SEGMENT_64:
            segname = body[8:24].rstrip(b'\0')
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from('<QQQQ', body, 24)
            nsects = struct.unpack_from('<I', body, 64)[0]
            if segname == b'__TEXT':
                info['text_fileoff'] = fileoff
            sp = seg_cmd_size
            for _ in range(nsects):
                if sp + 80 > len(body):
                    break
                sectname = body[sp:sp + 16].rstrip(b'\0')
                sseg = body[sp + 16:sp + 32].rstrip(b'\0')
                addr, size = struct.unpack_from('<QQ', body, sp + 32)
                offset, align, reloff, nreloc, sflags, r1, r2, r3 = struct.unpack_from('<IIIIIIII', body, sp + 48)
                info['sections'].append({
                    'sectname': sectname, 'segname': sseg, 'addr': addr, 'size': size,
                    'offset': offset, 'align': align, 'reloff': reloff, 'nreloc': nreloc,
                    'flags': sflags,
                })
                if segname == b'__TEXT' and offset and size and sseg != b'__DWARF':
                    if info['text_first_section'] is None or offset < info['text_first_section']:
                        info['text_first_section'] = offset
                sp += 80
        elif cmd in DYLIB_CMDS:
            name_off = struct.unpack_from('<I', body, 8)[0]
            name = body[name_off:].split(b'\0', 1)[0].decode('utf-8', 'replace')
            compat, current = struct.unpack_from('<II', body, 16) if len(body) >= 24 else (0, 0)
            info['dylibs'].append({'cmd': cmd, 'name': name, 'compat': compat, 'current': current})
        elif cmd == LC_CODE_SIGNATURE:
            dataoff, datasize = struct.unpack_from('<II', body, 8)
            info['code_signature'] = (dataoff, datasize)
        elif cmd == LC_SYMTAB and is64:
            symoff, nsyms, stroff, strsize = struct.unpack_from('<IIII', body, 8)
            for i in range(nsyms):
                o = base + symoff + i * 16
                if o + 16 > len(data):
                    break
                nstr, ntype, nsect, ndesc, nval = struct.unpack_from('<IBBHQ', data, o)
                so = base + stroff + nstr
                se = data.find(b'\0', so, base + stroff + strsize)
                if se < 0:
                    continue
                name = data[so:se].decode('utf-8', 'replace')
                if name:
                    info['symbols'][name] = nval
        pos += cmdsize
    return info


class MachO:
    """Opens a thin or fat Mach-O; the first slice is the primary one."""

    def __init__(self, path):
        self.path = path
        self.data = open(path, 'rb').read()
        sl = slices(self.data)
        if not sl:
            raise ValueError('not a Mach-O file: %s' % path)
        # prefer arm64 slice in fat files, as the phone binaries are arm64
        self.slice_list = sl
        self.off, self.size = sl[0]
        self.thin = parse_thin(self.data, self.off)
        try:
            for off, size in sl:
                if size >= 32:
                    cpu = struct.unpack_from('<i', self.data, off + 4)[0]
                    if cpu == CPU_ARM64:
                        self.off, self.size = off, size
                        self.thin = parse_thin(self.data, off)
                        break
        except Exception:
            pass
        self.sections = self.thin['sections']
        self.commands = self.thin['commands']
        self.dylibs = self.thin['dylibs']

    def slice_bytes(self, start, length):
        return self.data[self.off + start:self.off + start + length]


def find_bundle_executable(path):
    """Main executable of a bundle directory, or path itself if it is a file."""
    import os, plistlib
    if not os.path.isdir(path):
        return path
    candidates = [('Info.plist', ''), ('Contents/Info.plist', 'Contents/MacOS/')]
    for ip, sub in candidates:
        full = os.path.join(path, ip)
        if not os.path.isfile(full):
            continue
        try:
            with open(full, 'rb') as f:
                exe = plistlib.load(f).get('CFBundleExecutable')
        except Exception:
            exe = None
        if exe:
            p = os.path.join(path, sub + exe)
            if os.path.isfile(p):
                return p
    return None
