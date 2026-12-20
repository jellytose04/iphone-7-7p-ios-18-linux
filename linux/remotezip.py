#!/usr/bin/env python3
"""Download one member of a remote zip archive (an IPSW) with HTTP range requests.

Usage: remotezip.py <url> <member path> <output file>

Streams the member to disk with curl.  Stored members (the large dmg.aea
images) are resumable and use little memory.  Deflated members are inflated
on the fly.  ZIP64 archives (larger than 4 GB) are supported.
"""

import os
import re
import struct
import subprocess
import sys
import time
import zlib

CURL = ["curl", "-fsSL", "--connect-timeout", "30"]


class Error(Exception):
    pass


def fetch_range(url, start, end, retries=5):
    """Fetch bytes start..end (inclusive) of url."""
    expect = end - start + 1
    last = ""
    for attempt in range(retries):
        try:
            p = subprocess.run(
                CURL + ["-r", "%d-%d" % (start, end), url],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if p.returncode == 0:
                if len(p.stdout) == expect:
                    return p.stdout
                last = "short range (%d of %d bytes)" % (len(p.stdout), expect)
            else:
                last = p.stderr.decode("utf-8", "replace").strip()
        except Exception as e:  # noqa: BLE001
            last = str(e)
        if attempt + 1 < retries:
            time.sleep(2 * (attempt + 1))
    raise Error("range %d-%d failed: %s" % (start, end, last))


def url_length(url):
    """Total size of the remote file, checking that range requests work."""
    p = subprocess.run(
        CURL + ["-r", "0-0", "-D", "-", "-o", "/dev/null", url],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise Error(p.stderr.decode("utf-8", "replace").strip() or "request failed")
    headers = p.stdout.decode("latin1")
    m = re.findall(r"(?im)^content-range:\s*bytes\s+\d+-\d+/(\d+)\s*$", headers)
    if m:
        return int(m[-1])
    raise Error("server does not support HTTP range requests")


def u16(buf, off):
    return struct.unpack_from("<H", buf, off)[0]


def u32(buf, off):
    return struct.unpack_from("<I", buf, off)[0]


def u64(buf, off):
    return struct.unpack_from("<Q", buf, off)[0]


def zip64_extra(extra, usize, csize, loff):
    p = 0
    while p + 4 <= len(extra):
        tag, size = struct.unpack_from("<HH", extra, p)
        data = extra[p + 4:p + 4 + size]
        p += 4 + size
        if tag != 1:
            continue
        q = 0
        if usize == 0xFFFFFFFF and q + 8 <= len(data):
            usize = u64(data, q)
            q += 8
        if csize == 0xFFFFFFFF and q + 8 <= len(data):
            csize = u64(data, q)
            q += 8
        if loff == 0xFFFFFFFF and q + 8 <= len(data):
            loff = u64(data, q)
            q += 8
    return usize, csize, loff


def find_member(cd, member):
    p = 0
    while p + 46 <= len(cd):
        if cd[p:p + 4] != b"PK\x01\x02":
            raise Error("bad central directory entry")
        flags = u16(cd, p + 8)
        method = u16(cd, p + 10)
        crc = u32(cd, p + 16)
        csize = u32(cd, p + 20)
        usize = u32(cd, p + 24)
        nlen = u16(cd, p + 28)
        elen = u16(cd, p + 30)
        clen = u16(cd, p + 32)
        loff = u32(cd, p + 42)
        name = cd[p + 46:p + 46 + nlen].decode("utf-8", "replace")
        extra = cd[p + 46 + nlen:p + 46 + nlen + elen]
        usize, csize, loff = zip64_extra(extra, usize, csize, loff)
        if name == member:
            return flags, method, crc, csize, usize, loff
        p += 46 + nlen + elen + clen
    raise Error("member not found: %s" % member)


def progress(label, done, total, state):
    if not sys.stderr.isatty():
        return
    now = time.time()
    if done < total and now - state[0] < 0.5:
        return
    state[0] = now
    pct = int(done * 100 / total) if total else 100
    if total >= 1000000000:
        msg = "\r  %s: %d%% (%.2f / %.2f GB)   " % (label, pct, done / 1e9, total / 1e9)
    else:
        msg = "\r  %s: %d%% (%d / %d bytes)   " % (label, pct, done, total)
    sys.stderr.write(msg)
    sys.stderr.flush()


def stream_stored(url, start, size, crc_expect, out, label):
    part = out + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if have > size:
        os.remove(part)
        have = 0
    crc = 0
    if have:
        with open(part, "rb") as f:
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                crc = zlib.crc32(chunk, crc)
    state = [0.0]
    failures = 0
    with open(part, "ab") as f:
        while have < size:
            cmd = CURL + [
                "--speed-time", "60", "--speed-limit", "1024",
                "-r", "%d-%d" % (start + have, start + size - 1), url,
            ]
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            err = ""
            try:
                while True:
                    chunk = p.stdout.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    have += len(chunk)
                    crc = zlib.crc32(chunk, crc)
                    progress(label, have, size, state)
                err = p.stderr.read().decode("utf-8", "replace").strip()
                rc = p.wait()
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
            if rc == 0 and have >= size:
                break
            failures += 1
            if failures >= 8:
                try:
                    os.remove(part)
                except OSError:
                    pass
                raise Error("download stopped at %d of %d bytes: %s" % (have, size, err))
            time.sleep(2 * min(failures, 4))
    if have != size:
        raise Error("size mismatch (%d of %d bytes)" % (have, size))
    if (crc & 0xFFFFFFFF) != (crc_expect & 0xFFFFFFFF):
        try:
            os.remove(part)
        except OSError:
            pass
        raise Error("CRC32 mismatch")
    if sys.stderr.isatty():
        sys.stderr.write("\n")
    os.replace(part, out)


def stream_deflate(url, start, csize, usize, crc_expect, out, label):
    part = out + ".part"
    last = ""
    for attempt in range(5):
        cmd = CURL + ["-r", "%d-%d" % (start, start + csize - 1), url]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        ok = False
        total = 0
        crc = 0
        try:
            dec = zlib.decompressobj(-zlib.MAX_WBITS)
            with open(part, "wb") as f:
                while True:
                    chunk = p.stdout.read(1 << 20)
                    if not chunk:
                        break
                    data = dec.decompress(chunk)
                    if data:
                        f.write(data)
                        total += len(data)
                        crc = zlib.crc32(data, crc)
                data = dec.flush()
                if data:
                    f.write(data)
                    total += len(data)
                    crc = zlib.crc32(data, crc)
            last = p.stderr.read().decode("utf-8", "replace").strip()
            rc = p.wait()
            if rc == 0 and total == usize and (crc & 0xFFFFFFFF) == (crc_expect & 0xFFFFFFFF):
                ok = True
            elif rc == 0:
                last = "size/CRC mismatch (%d of %d bytes)" % (total, usize)
        except zlib.error as e:
            last = "deflate error: %s" % e
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        if ok:
            os.replace(part, out)
            return
        time.sleep(2 * (attempt + 1))
    try:
        os.remove(part)
    except OSError:
        pass
    raise Error("deflate download failed: %s" % last)


def main(argv):
    if len(argv) != 4:
        sys.stderr.write("usage: remotezip.py <url> <member path> <output file>\n")
        return 2
    url, member, out = argv[1], argv[2], argv[3]
    total = url_length(url)
    tail_start = max(0, total - 131072)
    tail = fetch_range(url, tail_start, total - 1)
    i = tail.rfind(b"PK\x05\x06")
    if i < 0 or i + 22 > len(tail):
        raise Error("end of central directory not found")
    _, _, _, _, _, cd_size, cd_off, _ = struct.unpack_from("<4sHHHHIIH", tail, i)
    if i >= 20 and tail[i - 20:i - 16] == b"PK\x06\x07":
        _, _, eocd64_off, _ = struct.unpack_from("<4sIQI", tail, i - 20)
        e64 = fetch_range(url, eocd64_off, eocd64_off + 55)
        if e64[:4] != b"PK\x06\x06":
            raise Error("bad ZIP64 end of central directory")
        cd_size = u64(e64, 40)
        cd_off = u64(e64, 48)
    if cd_size == 0xFFFFFFFF or cd_off == 0xFFFFFFFF or cd_size > 64 * 1024 * 1024:
        raise Error("unsupported central directory")
    cd = fetch_range(url, cd_off, cd_off + cd_size - 1)
    flags, method, crc, csize, usize, loff = find_member(cd, member)
    if flags & 1:
        raise Error("encrypted member")
    lh = fetch_range(url, loff, loff + 29)
    if lh[:4] != b"PK\x03\x04":
        raise Error("bad local file header")
    nlen = u16(lh, 26)
    elen = u16(lh, 28)
    data_start = loff + 30 + nlen + elen
    if data_start + csize > total:
        raise Error("member outside archive")
    label = os.path.basename(member)
    if method == 0:
        stream_stored(url, data_start, csize, crc, out, label)
    elif method == 8:
        if csize != usize:
            pass
        stream_deflate(url, data_start, csize, usize, crc, out, label)
    else:
        raise Error("unsupported compression method %d" % method)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Error as e:
        sys.stderr.write("remotezip: %s\n" % e)
        sys.exit(1)
