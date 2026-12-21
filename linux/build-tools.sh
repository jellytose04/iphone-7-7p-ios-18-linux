#!/usr/bin/env bash
# build-tools.sh: download/build the Linux host tools into deps/bin.
# Idempotent: an existing tool is kept.  Sources and archives are cached in
# deps/linux-build.  Needs the packages from linux/setup-linux.sh.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
bin="$root/deps/bin"
cache="$root/deps/linux-build"
mkdir -p "$bin" "$cache"

ARCH="$(uname -m)"
case "$ARCH" in
    x86_64|amd64) ARCH=x86_64 ;;
    aarch64|arm64) ARCH=arm64 ;;
    *) echo "unsupported CPU architecture: $ARCH" >&2; exit 1 ;;
esac

msg() { echo "build-tools: $*" >&2; }
die() { echo "build-tools: $*" >&2; exit 1; }

need_cmd() {
    command -v "$1" >/dev/null 2>&1 || die "missing command '$1' (run linux/setup-linux.sh)"
}

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

# download_verified <url> <dest-file> <sha256>
download_verified() {
    local url="$1" out="$2" sha="$3"
    if [ -s "$out" ] && [ "$(sha256_of "$out")" = "$sha" ]; then
        return 0
    fi
    if [ -s "$out" ]; then
        msg "cached $out has a wrong checksum, downloading again"
    fi
    rm -f "$out.part"
    curl -Lfs -o "$out.part" "$url" || die "download failed: $url"
    if [ "$(sha256_of "$out.part")" != "$sha" ]; then
        rm -f "$out.part"
        die "sha256 mismatch: $url"
    fi
    mv "$out.part" "$out"
}

install_tool() {
    local src="$1" name="$2"
    install -m 755 "$src" "$bin/$name"
}

need_cmd curl
need_cmd tar
need_cmd unzip
need_cmd python3

# ---------------------------------------------------------------- ipsw
build_ipsw() {
    [ -x "$bin/ipsw" ] && return 0
    local url sha
    if [ "$ARCH" = x86_64 ]; then
        url='https://github.com/blacktop/ipsw/releases/download/v3.1.754/ipsw_3.1.754_linux_x86_64.tar.gz'
        sha='f9054f9f12378d953f7e259b9a5621eba9c92cb62c515332f103dda339f5f25a'
    else
        url='https://github.com/blacktop/ipsw/releases/download/v3.1.754/ipsw_3.1.754_linux_arm64.tar.gz'
        sha='cdbc7c44cef777bc1f0f20719337dac2dcb9bbbbe38011fccb0c7d2bec21da8a'
    fi
    msg "fetching ipsw 3.1.754"
    download_verified "$url" "$cache/ipsw_3.1.754.tar.gz" "$sha"
    rm -rf "$cache/ipsw-x"
    mkdir -p "$cache/ipsw-x"
    tar -xzf "$cache/ipsw_3.1.754.tar.gz" -C "$cache/ipsw-x" ipsw || die "ipsw tarball has no ipsw member"
    install_tool "$cache/ipsw-x/ipsw" ipsw
    rm -rf "$cache/ipsw-x"
}

# ---------------------------------------------------------------- rcodesign
build_rcodesign() {
    [ -x "$bin/rcodesign" ] && return 0
    local url sha
    if [ "$ARCH" = x86_64 ]; then
        url='https://github.com/indygreg/apple-platform-rs/releases/download/apple-codesign/0.29.0/apple-codesign-0.29.0-x86_64-unknown-linux-musl.tar.gz'
        sha='dbe85cedd8ee4217b64e9a0e4c2aef92ab8bcaaa41f20bde99781ff02e600002'
    else
        url='https://github.com/indygreg/apple-platform-rs/releases/download/apple-codesign/0.29.0/apple-codesign-0.29.0-aarch64-unknown-linux-musl.tar.gz'
        sha='4af92c87ddf52f5f2d1258a3b4e56c7dcb8f1b2468df744976c5f139e031961f'
    fi
    msg "fetching rcodesign 0.29.0"
    download_verified "$url" "$cache/apple-codesign-0.29.0.tar.gz" "$sha"
    rm -rf "$cache/rcodesign-x"
    mkdir -p "$cache/rcodesign-x"
    tar -xzf "$cache/apple-codesign-0.29.0.tar.gz" -C "$cache/rcodesign-x" || die "rcodesign tarball bad"
    local exe
    exe="$(find "$cache/rcodesign-x" -type f -name rcodesign | head -1)"
    [ -n "$exe" ] || die "rcodesign not found in its tarball"
    install_tool "$exe" rcodesign
    rm -rf "$cache/rcodesign-x"
}

# ---------------------------------------------------------------- ldid (Procursus)
build_ldid() {
    [ -x "$bin/ldid" ] && return 0
    local url sha
    if [ "$ARCH" = x86_64 ]; then
        url='https://github.com/ProcursusTeam/ldid/releases/download/v2.1.5-procursus7/ldid_linux_x86_64'
        sha='4b8862b2fefa2cd7fa8f88cb0310779619aeaa8c72d6aff22f019b470f2fa99a'
    else
        url='https://github.com/ProcursusTeam/ldid/releases/download/v2.1.5-procursus7/ldid_linux_aarch64'
        sha='bddd525902f242d4cdf7aa40a7f0c2c85c42ab9440d58664251e8738ef0c565d'
    fi
    msg "fetching ldid v2.1.5-procursus7"
    download_verified "$url" "$cache/ldid" "$sha"
    install_tool "$cache/ldid" ldid
}

# ---------------------------------------------------------------- hfsplus + dmg (Legacy-iOS-Kit)
build_legacy_hfs() {
    local base='https://raw.githubusercontent.com/LukeZGD/Legacy-iOS-Kit/145fe0b9be1a3de979d3cc396fca478ea58b8e67/bin/linux'
    if [ ! -x "$bin/hfsplus" ]; then
        local url sha
        if [ "$ARCH" = x86_64 ]; then
            url="$base/x86_64/hfsplus"
            sha='9ae03743223c443c9ff0cebfad9f0c85fe1c6aec7ad1b2b7d1d935d554974602'
        else
            url="$base/arm64/hfsplus"
            sha='a19fe9ecb842cbe4f35ef1d3630a82ae6fd6cf6684aa4e862f72d978e2515c19'
        fi
        msg "fetching hfsplus (Legacy-iOS-Kit)"
        download_verified "$url" "$cache/hfsplus" "$sha"
        install_tool "$cache/hfsplus" hfsplus
    fi
    if [ ! -x "$bin/dmg" ]; then
        local url sha
        if [ "$ARCH" = x86_64 ]; then
            url="$base/x86_64/dmg"
            sha='3d92dbd1de102ce09e13328b369dae46371168db34421c92675765c848a0c759'
        else
            url="$base/arm64/dmg"
            sha='66887964a71716eb7f90670f999c6dd0d66268085e2997b4a114e99ebc37e73e'
        fi
        msg "fetching dmg (Legacy-iOS-Kit)"
        download_verified "$url" "$cache/dmg" "$sha"
        install_tool "$cache/dmg" dmg
    fi
}

# ---------------------------------------------------------------- apfs-fuse
# apfs-fuse exposes APFS inode 1 (a wrapper holding only 'root' and 'private-dir') as the FUSE mount root, but macOS
# mounts show the volume root (inode 2) directly.  linux/apfs-fuse-rootfix.py patches its lookup/readdir/xattr calls.
# Bump APFS_FUSE_FIX when the patch changes: an installed binary with an older stamp is rebuilt.
APFS_FUSE_FIX=1
build_apfs_fuse() {
    local fix="$bin/.apfs-fuse-rootfix"
    if [ -x "$bin/apfs-fuse" ] && [ "$(cat "$fix" 2>/dev/null || true)" = "$APFS_FUSE_FIX" ]; then
        return 0
    fi
    need_cmd cmake
    need_cmd gcc
    need_cmd g++
    command -v make >/dev/null 2>&1 || die "missing make (run linux/setup-linux.sh)"
    local src="$cache/apfs-fuse-66b86bd"
    if [ ! -f "$src/CMakeLists.txt" ]; then
        msg "fetching apfs-fuse + lzfse"
        rm -rf "$src"
        curl -Lfs "https://github.com/sgan81/apfs-fuse/archive/66b86bd525e8cb90f9012543be89b1f092b75cf3.tar.gz" \
            | tar xz -C "$cache" || die "apfs-fuse download failed"
        mv "$cache/apfs-fuse-66b86bd525e8cb90f9012543be89b1f092b75cf3" "$src" 2>/dev/null || true
        rm -rf "$src/3rdparty/lzfse"
        mkdir -p "$src/3rdparty/lzfse"
        curl -Lfs "https://github.com/lzfse/lzfse/archive/e634ca58b4821d9f3d560cdc6df5dec02ffc93fd.tar.gz" \
            | tar xz --strip-components=1 -C "$src/3rdparty/lzfse" || die "lzfse download failed"
    fi
    if ! grep -q APFS_FUSE_ROOTFIX "$src/apfsfuse/ApfsFuse.cpp" 2>/dev/null; then
        msg "patching apfs-fuse (mount root = APFS volume root)"
        python3 "$here/apfs-fuse-rootfix.py" "$src/apfsfuse/ApfsFuse.cpp" || die "apfs-fuse patch failed"
        rm -f "$cache/apfs-fuse-build/apfs-fuse"
    fi
    if [ ! -x "$cache/apfs-fuse-build/apfs-fuse" ]; then
        msg "building apfs-fuse (cmake)"
        cmake -S "$src" -B "$cache/apfs-fuse-build" -DCMAKE_BUILD_TYPE=Release \
            -DCMAKE_POLICY_VERSION_MINIMUM=3.5 > "$cache/apfs-fuse.log" 2>&1 \
            || { tail -30 "$cache/apfs-fuse.log" >&2; die "apfs-fuse cmake configure failed"; }
        cmake --build "$cache/apfs-fuse-build" -j"$(nproc 2>/dev/null || echo 2)" >> "$cache/apfs-fuse.log" 2>&1 \
            || { tail -30 "$cache/apfs-fuse.log" >&2; die "apfs-fuse build failed"; }
    fi
    install_tool "$cache/apfs-fuse-build/apfs-fuse" apfs-fuse
    echo "$APFS_FUSE_FIX" > "$fix"
}

# ---------------------------------------------------------------- gaster
build_gaster() {
    [ -x "$bin/gaster" ] && return 0
    need_cmd gcc
    need_cmd xxd
    local src="$cache/gaster-d4b984"
    if [ ! -f "$src/gaster.c" ]; then
        msg "fetching gaster"
        rm -rf "$src" "$cache/gaster-x"
        mkdir -p "$cache/gaster-x"
        curl -Lfs "https://github.com/verygenericname/gaster/archive/d4b98423ee92935ba04646ea41a1ed74a27202a1.tar.gz" \
            | tar xz -C "$cache/gaster-x" || die "gaster download failed"
        mv "$cache/gaster-x/gaster-d4b98423ee92935ba04646ea41a1ed74a27202a1" "$src"
        rm -rf "$cache/gaster-x"
    fi
    if [ ! -x "$src/gaster" ]; then
        msg "building gaster (libusb)"
        (
            cd "$src"
            local p
            for p in payload_A9 payload_A7 payload_notA9 payload_notA9_armv7 \
                     payload_handle_checkm8_request payload_handle_checkm8_request_armv7; do
                xxd -iC "$p.bin" "$p.h"
            done
            gcc -Wall -Wextra -Wpedantic -DHAVE_LIBUSB gaster.c lzfse.c -o gaster \
                -lusb-1.0 -lcrypto -lzstd -pthread -ldl -O2
            rm -f payload_A9.h payload_A7.h payload_notA9.h payload_notA9_armv7.h \
                  payload_handle_checkm8_request.h payload_handle_checkm8_request_armv7.h
        ) || die "gaster build failed"
    fi
    install_tool "$src/gaster" gaster
}

# ---------------------------------------------------------------- openra1n
OPENRA1N_PATCH=pongo-boot-cfg-timeout-3
build_openra1n() {
    need_cmd gcc
    need_cmd xxd
    local src="$cache/openra1n-fc33c77"
    if [ ! -f "$src/openra1n.c" ]; then
        msg "fetching openra1n"
        rm -rf "$src" "$cache/openra1n-x"
        mkdir -p "$cache/openra1n-x"
        curl -Lfs "https://github.com/asdfugil/openra1n/archive/fc33c77f06008673beade8e8e254057095790654.tar.gz" \
            | tar xz -C "$cache/openra1n-x" || die "openra1n download failed"
        mv "$cache/openra1n-x/openra1n-fc33c77f06008673beade8e8e254057095790654" "$src"
        rm -rf "$cache/openra1n-x"
    fi
    if [ "$(cat "$bin/.openra1n-patch" 2>/dev/null || true)" = "$OPENRA1N_PATCH" ] && [ -x "$bin/openra1n" ]; then
        return 0
    fi
    # Linux fixes:
    #  - in the yoloDFU state the iPhone does not answer the USB serial string request and
    #    libusb_set_configuration(1) may fail; "openra1n boot" (send PongoOS) only needs the open handle.
    #  - "openra1n boot" must set the libusb timeout like the normal path does; on Linux the old
    #    alarm(1) signal interrupts the libusb control ioctl, so use a longer alarm.
    #  - a stale USB handle after the yoloDFU device resets times out on every transfer; reopen it.
    msg "patching openra1n for Linux DFU boot"
    python3 - "$src/openra1n.c" <<'PY' || die "openra1n patch failed"
import sys
p = sys.argv[1]
s = open(p).read()
if 'pongo-boot-cfg-patch' not in s:
    old = '''            if((handle->device = libusb_open_device_with_vid_pid(NULL, handle->vid, handle->pid)) != NULL)
            {
                if(libusb_set_configuration(handle->device, 1) == LIBUSB_SUCCESS && (usb_check_cb == NULL || usb_check_cb(handle, arg)))
                {
                    return true;
                }
                libusb_close(handle->device);
            }
            sleep_ms(usb_timeout);'''
    new = '''            if((handle->device = libusb_open_device_with_vid_pid(NULL, handle->vid, handle->pid)) != NULL)
            {
                /* pongo-boot-cfg-patch: yoloDFU on Linux may reject set_configuration */
                int cfg = libusb_set_configuration(handle->device, 1);
                if (cfg != LIBUSB_SUCCESS) LOG_DEBUG("libusb_set_configuration: %s", libusb_error_name(cfg));
                if ((cfg == LIBUSB_SUCCESS || usb_check_cb == NULL) && (usb_check_cb == NULL || usb_check_cb(handle, arg)))
                {
                    return true;
                }
                libusb_close(handle->device);
            }
            else LOG_DEBUG("waiting for device %04x:%04x", handle->vid, handle->pid);
            sleep_ms(usb_timeout);'''
    assert old in s, "openra1n wait_usb_handle pattern not found"
    s = s.replace(old, new, 1)
if 'pongo-boot-timeout-patch' not in s:
    old_boot = '''        if (strcmp(argv[2], "boot") == 0)
        {
            LOG_INFO("Booting pongoOS from yoloDFU mode");
            usb_handle_t handle;'''
    new_boot = '''        if (strcmp(argv[2], "boot") == 0)
        {
            LOG_INFO("Booting pongoOS from yoloDFU mode");
            /* pongo-boot-timeout-patch: the boot branch must set the libusb timeout too */
            usb_timeout = 5;
            usb_abort_timeout_min = 0;
            usb_handle_t handle;'''
    assert old_boot in s, "openra1n boot branch pattern not found"
    s = s.replace(old_boot, new_boot, 1)
    old_alarm = '''        signal(SIGALRM, sig_handler);
        alarm(1);'''
    new_alarm = '''        signal(SIGALRM, sig_handler);
        alarm(30); /* pongo-boot-timeout-patch: Linux SIGALRM interrupts libusb ioctls */'''
    assert old_alarm in s, "openra1n alarm(1) pattern not found"
    s = s.replace(old_alarm, new_alarm, 1)
if 'pongo-boot-retry-patch' not in s:
    old_retry = '''                if(transfer_ret.ret == USB_TRANSFER_TIMEOUT)
                {
                    LOG_DEBUG("retrying at len = %zu", len);
                    sleep_ms(100);
                    goto retry;
                }'''
    new_retry = '''                if(transfer_ret.ret == USB_TRANSFER_TIMEOUT)
                {
                    /* pongo-boot-retry-patch: reopen a stale USB handle instead of timing out forever */
                    static unsigned boot_timeout_count;
                    LOG_DEBUG("retrying at len = %zu", len);
                    sleep_ms(100);
                    if (++boot_timeout_count % 3 == 0)
                    {
                        LOG_DEBUG("reopening USB device at len = %zu", len);
                        if (handle->device != NULL)
                        {
                            libusb_close(handle->device);
                            handle->device = NULL;
                        }
                        libusb_exit(NULL);
                        init_usb_handle(handle, APPLE_VID, DFU_MODE_PID);
                        wait_usb_handle(handle, NULL, NULL);
                    }
                    goto retry;
                }'''
    assert old_retry in s, "openra1n retry pattern not found"
    s = s.replace(old_retry, new_retry, 1)
open(p, "w").write(s)
PY
    rm -f "$src/openra1n" "$bin/openra1n"
    # assembler for the aarch64 Mach-O payload objects: clang if it can target
    # Apple Mach-O, else zig (pip install ziglang) as a fallback
    local asm_kind='' asm_cmd='' z
    if command -v clang >/dev/null 2>&1; then
        local t="$cache/asmtest.S"
        printf '.text\n.global _main\n_main:\nret\n' > "$t"
        if clang -target aarch64-apple-darwin -c "$t" -o "$cache/asmtest.o" >/dev/null 2>&1; then
            asm_kind=clang
            asm_cmd="$(command -v clang)"
        fi
    fi
    if [ -z "$asm_kind" ]; then
        z="$(command -v zig 2>/dev/null || true)"
        if [ -z "$z" ] && [ -x "$HOME/.local/bin/zig" ]; then z="$HOME/.local/bin/zig"; fi
        if [ -z "$z" ]; then
            z="$(python3 -c 'import os, ziglang; print(os.path.join(os.path.dirname(ziglang.__file__), "zig"))' 2>/dev/null || true)"
        fi
        if [ -n "$z" ] && [ ! -x "$z" ]; then z=""; fi
        if [ -n "$z" ]; then
            local t="$cache/asmtest.S"
            printf '.text\n.global _main\n_main:\nret\n' > "$t"
            if "$z" cc -target aarch64-macos-none -c "$t" -o "$cache/asmtest.o" >/dev/null 2>&1; then
                asm_kind=zig
                asm_cmd="$z"
            fi
        fi
    fi
    [ -n "$asm_kind" ] || die "openra1n payloads need clang with Mach-O support (run linux/setup-linux.sh)"
    if [ ! -x "$src/openra1n" ]; then
        msg "building openra1n ($asm_kind payload assembler)"
        local tmp="$cache/openra1n-asm"
        rm -rf "$tmp"
        mkdir -p "$tmp"
        (
            cd "$src"
            local S name
            for S in payloadssrc/*.S; do
                name="$(basename "$S" .S)"
                if [ "$asm_kind" = clang ]; then
                    clang -target aarch64-apple-darwin -c "$S" -o "$tmp/$name.o" >&2 \
                        || { echo "openra1n: assembly of $S failed" >&2; exit 1; }
                else
                    "$asm_cmd" cc -target aarch64-macos-none -c "$S" -o "$tmp/$name.o" >&2 \
                        || { echo "openra1n: assembly of $S failed" >&2; exit 1; }
                fi
                python3 "$here/extract_text.py" "$tmp/$name.o" "payloads/$name.bin" \
                    || { echo "openra1n: payload extraction failed for $S" >&2; exit 1; }
            done
            mkdir -p include/payloads
            local file
            for file in payloads/*.bin; do
                echo "#include <stddef.h>" > "include/$file.h"
                xxd -i "$file" | sed 's/unsigned int/size_t/' >> "include/$file.h"
            done
            gcc -I./include -Wall -Wno-pointer-sign -Wno-unused-result -Os -DHAVE_LIBUSB \
                openra1n.c lz4/lz4.c lz4/lz4hc.c -lusb-1.0 -o openra1n
        ) || die "openra1n build failed"
    fi
    install_tool "$src/openra1n" openra1n
    echo "$OPENRA1N_PATCH" > "$bin/.openra1n-patch"
}

# ---------------------------------------------------------------- iBootpatch2 (SSV fork)
build_ibootpatch2() {
    [ -x "$bin/iBootpatch2" ] && return 0
    need_cmd gcc
    local src="$cache/ipad6-ipados18-fcddac9"
    if [ ! -f "$src/patch.c" ]; then
        msg "fetching iBootpatch2 (ssv-patch)"
        rm -rf "$src" "$cache/ibp2-x"
        mkdir -p "$cache/ibp2-x"
        curl -Lfs "https://github.com/crystall1nedev/ipad6-ipados18/archive/fcddac961c6cd4ede317627a5c77efdc3fb3438c.tar.gz" \
            | tar xz -C "$cache/ibp2-x" || die "iBootpatch2 download failed"
        mv "$cache/ibp2-x/ipad6-ipados18-fcddac961c6cd4ede317627a5c77efdc3fb3438c" "$src"
        rm -rf "$cache/ibp2-x"
    fi
    if [ ! -x "$src/iBootpatch2" ]; then
        msg "building iBootpatch2"
        (
            cd "$src"
            gcc patch.c offsetfinder.c -fcommon \
                -DVERSION='"fcddac961c6cd4ede317627a5c77efdc3fb3438c"' -o iBootpatch2
        ) || die "iBootpatch2 build failed"
    fi
    install_tool "$src/iBootpatch2" iBootpatch2
}

# ---------------------------------------------------------------- pongoterm
build_pongoterm() {
    [ -x "$bin/pongoterm" ] && return 0
    need_cmd gcc
    local src="$cache/pongoterm.c"
    if [ ! -s "$src" ]; then
        msg "fetching pongoterm"
        curl -Lfs -o "$src" \
            'https://raw.githubusercontent.com/palera1n/PongoOS/e98323f8a09abd80fc4cbcd74dee023b91a1ec22/scripts/pongoterm.c' \
            || die "pongoterm download failed"
    fi
    msg "building pongoterm"
    gcc -Os "$src" -DUSE_LIBUSB -lusb-1.0 -lpthread -o "$bin/pongoterm" || die "pongoterm build failed"
}

# ---------------------------------------------------------------- lzvn
build_lzvn() {
    [ -x "$bin/lzvn" ] && return 0
    need_cmd gcc
    local src="$cache/lzfse-lzfse-1.0"
    if [ ! -f "$src/src/lzvn_decode_base.c" ]; then
        msg "fetching lzfse 1.0"
        rm -rf "$src" "$cache/lzfse-x"
        mkdir -p "$cache/lzfse-x"
        curl -Lfs 'https://github.com/lzfse/lzfse/archive/refs/tags/lzfse-1.0.tar.gz' \
            | tar xz -C "$cache/lzfse-x" || die "lzfse download failed"
        mv "$cache/lzfse-x/lzfse-lzfse-1.0" "$src"
        rm -rf "$cache/lzfse-x"
    fi
    msg "building lzvn"
    gcc -O2 -I "$src/src" -o "$bin/lzvn" \
        "$root/tools/lzvn.c" "$src/src/lzvn_decode_base.c" "$src/src/lzvn_encode_base.c" \
        || die "lzvn build failed"
    "$bin/lzvn" -e "$root/tools/lzvn.c" "$cache/lzvn.tz" \
        && "$bin/lzvn" -d "$cache/lzvn.tz" "$cache/lzvn.to" \
        && cmp -s "$root/tools/lzvn.c" "$cache/lzvn.to" \
        || die "lzvn self-test failed"
    rm -f "$cache/lzvn.tz" "$cache/lzvn.to"
}

# ---------------------------------------------------------------- aa
# Apple's `aa` (Apple Archive CLI) is not on Linux.  ipsw ota extract --pattern runs
# `aa extract -d DIR -include-regex PATTERN` on the payloadv2 members; linux/aa.py is a small
# streaming replacement (pbzx/xz + raw Apple Archive entries, Python stdlib only).
build_aa() {
    [ -x "$bin/aa" ] && cmp -s "$here/aa.py" "$bin/aa" && return 0
    msg "installing aa (Apple Archive extractor for ipsw)"
    install_tool "$here/aa.py" aa
}

# ---------------------------------------------------------------- run all
ANY=0
for fn in build_ipsw build_rcodesign build_ldid build_legacy_hfs build_apfs_fuse \
          build_gaster build_openra1n build_ibootpatch2 build_pongoterm build_lzvn build_aa; do
    case "$fn" in
        build_ipsw) [ -x "$bin/ipsw" ] && continue ;;
        build_rcodesign) [ -x "$bin/rcodesign" ] && continue ;;
        build_ldid) [ -x "$bin/ldid" ] && continue ;;
        build_legacy_hfs) [ -x "$bin/hfsplus" ] && [ -x "$bin/dmg" ] && continue ;;
        build_apfs_fuse) [ -x "$bin/apfs-fuse" ] && [ "$(cat "$bin/.apfs-fuse-rootfix" 2>/dev/null || true)" = "$APFS_FUSE_FIX" ] && continue ;;
        build_gaster) [ -x "$bin/gaster" ] && continue ;;
        build_openra1n) [ -x "$bin/openra1n" ] && [ "$(cat "$bin/.openra1n-patch" 2>/dev/null || true)" = "$OPENRA1N_PATCH" ] && continue ;;
        build_ibootpatch2) [ -x "$bin/iBootpatch2" ] && continue ;;
        build_pongoterm) [ -x "$bin/pongoterm" ] && continue ;;
        build_lzvn) [ -x "$bin/lzvn" ] && continue ;;
        build_aa) [ -x "$bin/aa" ] && cmp -s "$here/aa.py" "$bin/aa" && continue ;;
    esac
    ANY=1
    "$fn"
done
# palera1n is downloaded by run.tool into deps/; patch an existing copy for the Linux yoloDFU serial timeout.
if [ -x "$root/deps/palera1n-linux" ]; then
    python3 "$here/patch_palera1n.py" "$root/deps/palera1n-linux" || die "palera1n patch failed"
fi
if [ "$ANY" = 0 ]; then
    msg "all Linux host tools are already in deps/bin"
fi
msg "done: $bin"
