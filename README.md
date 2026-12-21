# iOS 18.7.12 on iPhone 7 / 7 Plus

A port of iOS 18 to the iPhone 7 and iPhone 7 Plus (A10, T8010). Apple stopped updating these phones at iOS 15. This repo runs the iPad 7's iPadOS 18.7.12 userland and kernel on them. It adds the iPhone 7's own kernel drivers and device tree, iPhone apps and files from the iPhone SE 2, and a set of small patches so the iPhone hardware works.

Tethered, needs the Mac (or an Ubuntu 24.04 Linux PC) and a saved copy of this repo to boot every time.

![iPhone 7 and 7 Plus with iOS 18 home screen](.photos/IMG_5138.jpg) ![iPhone 7 and 7 Plus with iOS 18 "about" page](.photos/IMG_5137.jpg)

## Supported devices

| Model     | Board | Name                         | Tested                     |
|-----------|-------|------------------------------|----------------------------|
| iPhone9,3 | D101  | iPhone 7 (Intel modem)       | yes: main test device      |
| iPhone9,2 | D11   | iPhone 7 Plus (Qualcomm)     | yes                        |
| iPhone9,1 | D10   | iPhone 7 (Qualcomm)          | not yet                    |
| iPhone9,4 | D111  | iPhone 7 Plus (Intel modem)  | yes                        |

The script picks the right kernel, device tree and modem setup for each board.

## What you need

- An iPhone 7 / 7 Plus on **iOS 15.8.8** (build `19H422`), set up and activated, with **no passcode and no Touch ID**. Your data on 15 is kept: 18 goes on a new system volume next to it.
- A Mac with the Xcode Command Line Tools (clang, python3). Apple silicon Macs also need Rosetta.
  Or a Linux PC with **Ubuntu 24.04** (x86_64; arm64 is also supported). On Linux, run `./linux/setup-linux.sh` once: it installs the packages and builds the host tools into `deps/bin`. The APFS disk images are mounted with FUSE (`apfs-fuse`), so your user must be able to open `/dev/fuse` (standard on Ubuntu 24.04).
- A Lightning cable.
- About 20 GB of free disk space for the first run's downloads.

On the first run the script downloads what it needs into `deps/`, where it stays cached between runs:
- iOS 15.8.8, iPadOS 17.7 and 18.7.12 firmware;
- iPhone SE 2 18.7.8 / 18.6.2 files;
- the SSH ramdisk tools and palera1n.

## Usage

On macOS (with the Xcode Command Line Tools):

```bash
git clone https://github.com/amy-and-nicole/iphone-7-7p-ios-18
cd iphone-7-7p-ios-18
./run.tool
```

On Ubuntu 24.04 Linux:

```bash
git clone https://github.com/amy-and-nicole/iphone-7-7p-ios-18
cd iphone-7-7p-ios-18
./linux/setup-linux.sh     # once: apt packages (asks for sudo) + Linux host tools in deps/bin
./run.tool
```

The first run:
1. walks you through DFU mode;
2. boots an SSH ramdisk;
3. installs iOS 18;
4. offers the one-time Data volume split, if the phone needs it (`RD17=1 ./run.tool`);
5. boots iOS 18.

Later runs reuse the per-phone boot files in `boot_<ECID>/` and just boot it.

Useful options (all listed in the header of `run.tool`):

| Option          | What it does                                               |
|-----------------|------------------------------------------------------------|
| `NO_WATCH=1`    | leave out the Watch app                                    |
| `NO_JOURNAL=1`  | leave out Journal                                          |
| `CELL_ONLY=1`   | reinstall just the cellular setup on an installed system   |
| `KC_ONLY=1`     | replace just the kernelcache                               |
| `SSH_INSTALL=1` | (re)install Wi-Fi SSH (port 2222)                          |

## Linux (Ubuntu 24.04) notes

`run.tool` picks the Linux paths automatically (`uname -s` is `Linux`). The macOS flow is unchanged.

- `./linux/setup-linux.sh` installs the needed Ubuntu packages and calls `linux/build-tools.sh`. That script downloads or builds the Linux host tools into `deps/bin`: `ipsw`, `rcodesign`, `ldid`, `hfsplus`, `dmg`, `apfs-fuse`, `gaster`, `openra1n`, `iBootpatch2`, `pongoterm`, `lzvn`. `run.tool` also calls `build-tools.sh` (a no-op when the tools exist), so tools added later are fetched on the next run.
- `usbmuxd` (installed by `setup-linux.sh`) is needed for the SSH ramdisk: `iproxy` reaches the iPhone through its daemon (as on macOS). If it is missing, `run.tool` stops and prints the `apt-get` command to install it. For the SSH ramdisk, upstream SSHRD_Script says `usbmuxd` must run with `-p` (no lockdownd preflight): `run.tool` stops the systemd service and starts `sudo usbmuxd -p -f` itself (it asks for your sudo password once on the first ramdisk boot).
- `run.tool` sets `TMPDIR` inside `deps/se2_18` for `ipsw ota extract`, so files can be moved from the temp folder to the output folder when `/tmp` is a separate filesystem.
- `aa` (Apple's Apple Archive tool, used by `ipsw ota extract --pattern`) is not on Linux; `linux/build-tools.sh` installs `linux/aa.py` as `deps/bin/aa`. It reads the OTA payloadv2 `pbzx`/xz streams and extracts the matching files. A complete SE 2 18.7.8 OTA left in `deps/se2_18` by a failed run is reused instead of downloading it again.
- The macOS-only commands in `run.tool` and the `tools/` scripts are replaced by small scripts in `linux/bin`: `PlistBuddy`, `plutil`, `lsbom`, `otool`, `codesign`, `hdiutil`, `shasum`, `xattr`, `devicetree-parse`, `devicetree-repack` and a BSD-to-GNU `tar` wrapper.
- `hdiutil` mounts APFS images (raw or `.dmg`) with `apfs-fuse`. HFS+ `.dmg` images (for example `binpack.dmg`) are unpacked into the mountpoint with `dmg` and `hfsplus`; `hdiutil detach` empties it again.
- The `rd17` Data-split ramdisk is built as a raw HFSX image with `mkfs.hfsplus` (hfsprogs) and `hfsplus`. Because PongoOS limits image uploads, `run.tool` sends it LZMA-compressed (`xz --format=lzma`) and passes the uncompressed size to `ramdisk`. The release `Pongo.bin` (2025.11.17) has an older `ramdisk` command that ignores that argument and copies the compressed bytes as a raw ramdisk; XNU then fails to mount `md0` (`unknown Volume Signature`). For `RD17=1`, Linux therefore boots `linux/Pongo-compressed.bin`, built from `turdus-m3rula/PongoOS` (`dev/sephaxx`, commit `e61c3f60`) with clang/lld 18; its `ramdisk` command decompresses LZMA directly into the XNU static region (so the 246 MiB image is not allocated twice), and panic messages use stderr so a panic on the scheduler task cannot recurse in stdout buffer allocation. `ld64.lld` 18 ignores `-image_base`, so the build placed all static pointers 0x4000 above the runtime base 0x100000000; `linux/Pongo-compressed.bin` relocates every absolute pointer in the image by -0x4000 so malloc, LZMA and export tables use the runtime addresses. Normal boots keep the release `Pongo.bin`.
- `openra1n` is rebuilt from source; `linux/build-tools.sh` uses `clang` for the Mach-O payload objects and falls back to `zig` when `clang` cannot target `aarch64-apple-darwin`. On Linux, `linux/build-tools.sh` also patches `openra1n` so `libusb_set_configuration` may fail in the yoloDFU state and `openra1n Pongo.bin boot` sets the libusb timeout (5 s, with a 30 s alarm instead of 1 s); if PongoOS upload keeps timing out, it reopens the USB device and retries.
- On Linux, the one-time `RD17=1 ./run.tool` split step waits for the phone to return to Recovery mode and asks you to confirm the RD17 SUMMARY showed SUCCESS and a `User` volume. Until you confirm, `boot_<ECID>/needs_rd17` stays, so a normal boot offers the split again instead of booting iOS 18 on unsplit Data (which only reboots back to Recovery mode).
- On Linux, `run.tool` boots PongoOS with `openra1n boot` from the yoloDFU state, not with `palera1n`. `palera1n`'s embedded checkra1n re-runs checkm8 on the already-pwned device and fails on Linux with `Sanity check transfer failed ... -status_exploit_sanity_check_transfer_error`; its bundled libirecovery also drops the device when the yoloDFU USB serial string request times out (`LIBUSB_ERROR_TIMEOUT`). `openra1n boot` sends PongoOS directly and needs no serial string. macOS keeps `palera1n`. `linux/patch_palera1n.py` still patches `deps/palera1n-linux` (x86_64 and arm64) for the serial timeout; `run.tool` and `linux/build-tools.sh` apply it to the downloaded copy.

## What works / what doesn't

Works:

- Boot to the home screen; display, touch, home button, haptics, Touch ID.
- Bluetooth.
- Audio: speaker, microphones, EarPods.
- Proximity sensor (screen turns off in calls), charging, Battery Health.
- Camera (Portrait, 4K60 and 240 fps slo-mo are hidden).
- Cellular: calls, SMS, mobile data, 4G/LTE on both the Intel and the Qualcomm modem.
- App Store apps.
- Phone and Wallet (from the iPhone SE 2), Journal, the Watch app (watch faces work).
- 7 Plus: Control Center layout.

Doesn't work / not tested:

- VoLTE on the Intel modem (calls fall back to 3G).
- Pairing an Apple Watch has not been tried.
- GPS has not been tested.
- Activation has to be done on iOS 15 before the install.

## How it works

`run.tool` is one zsh script. Its main stages:

1. **Dependencies**: fetches only the firmware parts it needs from Apple's servers and decrypts the 18 images.
2. **Boot files**: builds them for your phone and signs them with its own ticket:
   - a patched LLB;
   - the iPhone's own 15.8.8 device tree, plus the properties that 17 and 18 added;
   - a custom sepOS (the iPad Pro 2's, patched for T8010) for the home button and Touch ID.
3. **Install** (from the SSH ramdisk):
   - puts the 18 system on a new APFS volume and the cryptexes in Preboot;
   - lays the iPhone files over it:
     - the SE 2 apps and resources;
     - the iPhone 7 camera, audio, thermal and Wi-Fi files from 15.8.8;
     - the carrier bundles;
   - installs the userland fixes, each a small dylib or binary patch in `tools/`:
     - `bbspoof`: cellular, including the Intel 4G fix;
     - `camfix`: camera;
     - `ccfix`: 7 Plus Control Center;
     - `dmfix` and `locspoof`: motion and compass;
     - the powerd and Battery UI patches: Battery Health;
     - the thermalmonitord patch: thermal.
4. **Boot**: checkm8 and pongoOS, the sepOS sent with sep_racer, then the patched 18 kernelcache. That kernelcache is the iPad 7's, with the iPhone 7 drivers moved in by `kc_tool`.

## Repo layout

```
run.tool               # the whole install/boot script
artifacts/             # kernelcaches (Intel, Qualcomm), prebuilt dylibs, archives, host tools
  tools/                 # precompiled host tools (device tree, openra1n, pongoterm, ...)
tools/                 # sources and build scripts for every artifact, and the install helpers
linux/                 # Ubuntu 24.04 host layer: setup/build scripts and command shims
deps/                  # downloads (created at runtime; deps/bin holds the Linux host tools)
boot_<ECID>/           # per-phone boot files (created on first install)
```

## Credits

- [asdfugil (Nick Chan)](https://github.com/asdfugil): original iPad 6 iPadOS 18 install guide and tooling (`openra1n`, `iBootpatch2`, etc.)
- [verygenericname (Nathan)](https://github.com/verygenericname): [`SSHRD_Script`](https://github.com/verygenericname/SSHRD_Script)
- [khanhduytran0 (Duy Tran)](https://github.com/khanhduytran0): [devicetree_parse](https://github.com/khanhduytran0/devicetree-parse)
- [palera1n Team](https://palera.in), [checkra1n Team](https://checkra.in): palera1n, pongoOS, pongoterm, KPF, etc.
- [turdus merula Team](https://sep.lol): `sep_racer`
- [crystall1nedev (Aeva Isabella Luna)](https://github.com/crystall1nedev): [SSV fork of iBootpatch2](https://github.com/crystall1nedev/ipad6-ipados18/tree/ssv-patch), SEP tips
- [xerub](https://github.com/xerub): [LZVN](https://github.com/xerub/LZVN)
- [0x7ff](https://github.com/0x7ff): [gaster](https://github.com/0x7ff/gaster), built from verygenericname's fork.
- [LukeZGD (LukeeGD)](https://github.com/LukeZGD): [Legacy-iOS-Kit](https://github.com/LukeZGD/Legacy-iOS-Kit), for `hfsplus`.
- [blacktop](https://github.com/blacktop): [ipsw](https://github.com/blacktop/ipsw), for decrypting the 18 images.
