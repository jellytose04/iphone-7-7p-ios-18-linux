#!/usr/bin/env python3
"""Patch apfs-fuse so the FUSE mount root is the APFS volume root (inode 2).

apfs-fuse exposes APFS inode 1 as the FUSE mount root.  Inode 1 is only the
volume's root-parent directory, which holds two entries: "root" (inode 2) and
"private-dir" (inode 3).  A macOS mount shows the contents of inode 2 at the
mountpoint (/usr, /System, /private, ...).  Without this patch run.tool's paths
like "$mnt/usr/share/firmware" do not exist on Linux.

Usage: apfs-fuse-rootfix.py <path to apfsfuse/ApfsFuse.cpp>
"""
import sys

MARK = 'APFS_FUSE_ROOTFIX'


def main():
    if len(sys.argv) != 2:
        sys.stderr.write('usage: %s <ApfsFuse.cpp>\n' % sys.argv[0])
        return 1
    path = sys.argv[1]
    with open(path, encoding='utf-8') as f:
        src = f.read()
    if MARK in src:
        return 0
    root = 'ino == ROOT_DIR_PARENT ? ROOT_DIR_INO_NUM : ino'
    replacements = [
        ('rc = dir.LookupName(res, ino, name);',
         'rc = dir.LookupName(res, %s, name); /* %s */' % (root, MARK)),
        ('rc = dir.ListDirectory(dir_list, ino);',
         'rc = dir.ListDirectory(dir_list, %s); /* %s */' % (root, MARK)),
        ('rc = dir.GetAttribute(data, ino, name);',
         'rc = dir.GetAttribute(data, %s, name); /* %s */' % (root, MARK)),
        ('rc = dir.ListAttributes(names, ino);',
         'rc = dir.ListAttributes(names, %s); /* %s */' % (root, MARK)),
    ]
    for old, new in replacements:
        if old not in src:
            sys.stderr.write('apfs-fuse-rootfix: pattern not found: %s\n' % old)
            return 1
        src = src.replace(old, new)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(src)
    return 0


if __name__ == '__main__':
    sys.exit(main())
