#!/usr/bin/env bash
# setup-linux.sh: install the Ubuntu 24.04 packages and build the Linux host
# tools that run.tool needs.  Run it once as a normal user (it calls sudo):
#   ./linux/setup-linux.sh
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"

if [ -r /etc/os-release ]; then
    . /etc/os-release
    if [ "${ID:-}" = ubuntu ] && [ "${VERSION_ID:-}" != 24.04 ]; then
        echo "note: written for Ubuntu 24.04; this is ${PRETTY_NAME:-unknown} (may still work)" >&2
    fi
fi

if ! command -v apt-get >/dev/null 2>&1; then
    echo "apt-get not found: this setup script is for Ubuntu/Debian" >&2
    exit 1
fi

SUDO=()
if [ "$(id -u)" -ne 0 ]; then
    if command -v sudo >/dev/null 2>&1; then
        SUDO=(sudo)
    else
        echo "sudo not found: run this script as root or install sudo" >&2
        exit 1
    fi
fi

pkgs=(
    zsh
    curl
    unzip
    xxd
    file
    python3
    openssh-client
    openssl
    xz-utils
    psmisc
    usbutils
    usbmuxd
    pkg-config
    make
    cmake
    g++
    gcc
    clang
    hfsprogs
    libusb-1.0-0-dev
    libssl-dev
    libzstd-dev
    libfuse3-dev
    fuse3
    zlib1g-dev
    libbz2-dev
    ca-certificates
)

echo "installing packages (sudo apt-get)..."
"${SUDO[@]}" apt-get update
"${SUDO[@]}" apt-get install -y --no-install-recommends "${pkgs[@]}"

echo "building the Linux host tools (deps/bin)..."
bash "$here/build-tools.sh"
echo
echo "done. Now run:  ./run.tool"
