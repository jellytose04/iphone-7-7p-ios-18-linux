#!/usr/bin/env python3
# aa.py: minimal Linux replacement for Apple's `aa` tool, for the one call ipsw makes on Linux:
#   ipsw ota extract --pattern ...  ->  aa extract -d <dir> -include-regex <pattern> -exclude-type d < payload.NNN
#
# payloadv2 members are "pbzx" streams: a 12-byte header ("pbzx" + 8 bytes), then chunks until EOF:
#   u64 big-endian uncompressed size, u64 big-endian stored size, stored bytes.
# A chunk whose stored size differs from the uncompressed size is an xz stream; equal means stored.
# The decoded stream is a raw Apple Archive (YAA1): entries of 6-byte prefix (magic + u16 header size),
# encoded header fields, then data ("DAT" bytes) and extended attributes ("XAT" bytes).
# Files are stored uncompressed in the archive (only the pbzx chunks are xz), so this tool streams
# entry by entry: matched files/symlinks are written under DIR, everything else is skipped.

import lzma
import os
import re
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

READ_CHUNK = 1 << 20
YAA_MAGICS = (b'YAA1', b'AA01')
PBZX_MAGIC = b'pbzx'
PBZX_MAX_CHUNK = 1 << 34

# Apple Archive header field subtypes: type byte -> value size (0 = flag).
FIELD_SIZES = {
    b'*': 0,
    b'1': 1, b'2': 2, b'4': 4, b'8': 8,
    b'A': 2, b'B': 4, b'C': 8,
    b'F': 4, b'G': 20, b'H': 32, b'I': 48, b'J': 64,
    b'S': 8, b'T': 12,
}
UINT_SUBTYPES = (b'1', b'2', b'4', b'8', b'A', b'B', b'C')  # A/B/C are also read as integers (DAT/XAT sizes)


class AAError(Exception):
    pass


def warn(msg):
    sys.stderr.write('aa: %s\n' % msg)


def decode_pbzx_chunk(usize, csize, data):
    if csize == usize:
        return data
    try:
        out = lzma.decompress(data)
    except lzma.LZMAError as exc:
        raise AAError('pbzx chunk xz decode failed: %s' % exc)
    if len(out) != usize:
        raise AAError('pbzx chunk size mismatch: got %d bytes, expected %d' % (len(out), usize))
    return out


def pbzx_stream(inp):
    """Yield decompressed pbzx chunks in order (magic already read); xz chunks decode in worker threads."""
    if len(inp.read(8)) != 8:
        raise AAError('truncated pbzx header')
    workers = max(1, min(6, os.cpu_count() or 2))
    pending = []
    eof = False
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            while not eof and len(pending) < workers + 2:
                head = inp.read(16)
                if not head:
                    eof = True
                    break
                if len(head) != 16:
                    raise AAError('truncated pbzx chunk header')
                usize, csize = struct.unpack('>QQ', head)
                if csize > PBZX_MAX_CHUNK or usize > PBZX_MAX_CHUNK:
                    raise AAError('bad pbzx chunk size: %d/%d' % (usize, csize))
                data = inp.read(csize)
                if len(data) != csize:
                    raise AAError('truncated pbzx chunk')
                pending.append(pool.submit(decode_pbzx_chunk, usize, csize, data))
            if not pending:
                return
            yield pending.pop(0).result()


def raw_stream(inp, first):
    yield first
    while True:
        data = inp.read(READ_CHUNK)
        if not data:
            return
        yield data


class Reader:
    """Buffered sequential reader over a chunk generator."""

    def __init__(self, gen):
        self.gen = gen
        self.buf = b''
        self.pos = 0
        self.eof = False

    def _fill(self):
        if self.eof:
            return False
        try:
            data = next(self.gen)
        except StopIteration:
            self.eof = True
            return False
        self.buf = data
        self.pos = 0
        return True

    def read_some(self, n):
        """Return up to n bytes, or b'' at end of stream."""
        if self.pos >= len(self.buf) and not self._fill():
            return b''
        end = min(len(self.buf), self.pos + n)
        data = self.buf[self.pos:end]
        self.pos = end
        return data

    def read_exact(self, n):
        parts = []
        while n > 0:
            data = self.read_some(n)
            if not data:
                raise AAError('truncated archive')
            parts.append(data)
            n -= len(data)
        return b''.join(parts)

    def read_prefix(self):
        """Read 6 bytes, or b'' at clean end of stream."""
        parts = []
        n = 6
        while n > 0:
            data = self.read_some(n)
            if not data:
                break
            parts.append(data)
            n -= len(data)
        return b''.join(parts)

    def copy_to(self, n, out=None):
        """Copy n bytes to out (or discard them)."""
        while n > 0:
            data = self.read_some(n)
            if not data:
                raise AAError('truncated archive')
            if out is not None:
                out.write(data)
            n -= len(data)


def parse_header(header):
    """Return {key: value} for the encoded Apple Archive header (key = 3 characters).

    String fields (PAT, LNK) are bytes; integer/blob fields (TYP, MOD, DAT, XAT, ...) are ints.
    """
    size = len(header)
    pos = 6
    fields = {}
    while pos < size:
        if size - pos < 4:
            raise AAError('incomplete header field key')
        key = header[pos:pos + 3].decode('latin1')
        sub = header[pos + 3:pos + 4]
        pos += 4
        if sub == b'P':
            if size - pos < 2:
                raise AAError('truncated header string length')
            slen = struct.unpack_from('<H', header, pos)[0]
            pos += 2
            if size - pos < slen:
                raise AAError('header string past end')
            fields[key] = header[pos:pos + slen]
            pos += slen
            continue
        fsize = FIELD_SIZES.get(sub)
        if fsize is None:
            raise AAError('unknown header field type %r' % sub)
        if size - pos < fsize:
            raise AAError('header field value past end')
        if fsize == 0:
            fields[key] = True
            continue
        raw = header[pos:pos + fsize]
        pos += fsize
        if sub in UINT_SUBTYPES:
            fields[key] = int.from_bytes(raw, 'little')
    return fields


def clean_relpath(path):
    """Reject absolute and parent-traversal entry paths."""
    if not path or path.startswith('/'):
        return None
    parts = []
    for comp in path.split('/'):
        if comp in ('', '.'):
            continue
        if comp == '..':
            return None
        parts.append(comp)
    if not parts:
        return None
    return '/'.join(parts)


def make_parents(full):
    parent = os.path.dirname(full)
    if parent:
        os.makedirs(parent, mode=0o755, exist_ok=True)


def do_extract(opts, inp):
    outdir = opts.get('dir')
    if not outdir:
        raise AAError('extract: missing -d <directory>')
    pattern = opts.get('pattern')
    if pattern is None:
        pattern = '.*'
    try:
        rx = re.compile(pattern)
    except re.error as exc:
        raise AAError('bad -include-regex: %s' % exc)
    excludes = set(opts.get('exclude', '').lower())

    head = inp.read(4)
    if head == PBZX_MAGIC:
        gen = pbzx_stream(inp)
    elif head in YAA_MAGICS:
        gen = raw_stream(inp, head)
    else:
        raise AAError('unsupported input format (expected pbzx or a raw Apple Archive)')

    os.makedirs(outdir, mode=0o755, exist_ok=True)
    out_prefix = os.path.abspath(outdir)
    reader = Reader(gen)
    written = 0
    unknown = 0

    while True:
        prefix = reader.read_prefix()
        if not prefix:
            break
        if len(prefix) != 6:
            raise AAError('truncated archive entry header')
        if prefix[:4] not in YAA_MAGICS:
            raise AAError('bad archive entry magic %r' % prefix[:4])
        hsize = struct.unpack_from('<H', prefix, 4)[0]
        if hsize < 6:
            raise AAError('bad archive entry header size')
        fields = parse_header(prefix + reader.read_exact(hsize - 6))

        typ = fields.get('TYP')
        typc = chr(typ) if isinstance(typ, int) and 0 < typ < 256 else ''
        pat_b = fields.get('PAT')
        path = pat_b.decode('utf-8', 'surrogateescape') if isinstance(pat_b, bytes) else ''
        dat = fields.get('DAT', 0)
        xat = fields.get('XAT', 0)
        if not isinstance(dat, int):
            dat = 0
        if not isinstance(xat, int):
            xat = 0

        matched = bool(path) and rx.search(path) is not None
        rel = clean_relpath(path) if matched else None
        if matched and rel is None:
            warn('skipping unsafe entry path %r' % path)
            matched = False

        if typc == 'F' and matched and 'f' not in excludes:
            full = os.path.join(out_prefix, rel)
            make_parents(full)
            with open(full, 'wb') as out:
                reader.copy_to(dat, out)
            mode = fields.get('MOD')
            if isinstance(mode, int) and mode:
                try:
                    os.chmod(full, mode & 0o7777)
                except OSError:
                    pass
            written += 1
        else:
            reader.copy_to(dat)
            if typc == 'D':
                if matched and 'd' not in excludes:
                    os.makedirs(os.path.join(out_prefix, rel), mode=0o755, exist_ok=True)
            elif typc == 'L':
                if matched and 'l' not in excludes:
                    lnk = fields.get('LNK')
                    if isinstance(lnk, bytes) and lnk:
                        target = lnk.decode('utf-8', 'surrogateescape')
                        full = os.path.join(out_prefix, rel)
                        make_parents(full)
                        try:
                            os.symlink(target, full)
                        except FileExistsError:
                            os.unlink(full)
                            os.symlink(target, full)
                        written += 1
            elif typc not in ('F', 'D', 'L'):
                unknown += 1

        reader.copy_to(xat)

    if unknown:
        warn('skipped %d entries of unsupported type' % unknown)


def main(argv):
    if len(argv) < 2 or argv[1] != 'extract':
        raise AAError('usage: aa extract -d <dir> [-include-regex <regex>] [-exclude-type <types>]')
    opts = {}
    i = 2
    while i < len(argv):
        arg = argv[i]
        if arg in ('-d', '-include-regex', '-exclude-type'):
            if i + 1 >= len(argv):
                raise AAError('missing value for %s' % arg)
            value = argv[i + 1]
            i += 2
            if arg == '-d':
                opts['dir'] = value
            elif arg == '-include-regex':
                opts['pattern'] = value
            else:
                opts['exclude'] = value
        elif arg in ('-i', '-input'):
            raise AAError('%s is not supported (ipsw sends the archive on stdin)' % arg)
        elif arg in ('-ignore-eperm', '-no-ignore-eperm', '-v', '-verbose'):
            i += 1
        else:
            raise AAError('unsupported option %s' % arg)
    do_extract(opts, sys.stdin.buffer)


if __name__ == '__main__':
    try:
        main(sys.argv)
    except AAError as exc:
        warn(str(exc))
        sys.exit(1)
    except BrokenPipeError:
        sys.exit(1)
    except OSError as exc:
        warn(str(exc))
        sys.exit(1)
