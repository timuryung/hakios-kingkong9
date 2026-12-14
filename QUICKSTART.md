# Automatic component setup and installation preview

Author: **Timurara**. Supported target: **CUBOT KINGKONG 9, MT6789, firmware `CUBOT_KINGKONG_9_D071C_V33_20260618`**. The corrected installer was [tested on the stock-restored development phone on 14 December 2026](evidence/installer-20261214/README.md). This remains a developer preview; installation on a second, fresh phone has not been qualified.

The launcher downloads a pinned port component kit, obtains the selected iOS 16.5 build 20F66 files directly from Apple's CDN, reconstructs the APFS components locally, captures this phone, builds and tests its own boot A image, and runs the existing staged installer. It checks SHA-256 and size before using every downloaded or reconstructed component. There is no shared, prebuilt boot image to flash across phones.

## What an owner still needs to prepare

1. Back up personal data, keep the exact official stock firmware and recovery procedure, and finish [fresh-phone preparation](FRESH-PHONE.md#2-unlock-and-prove-hardware-fastboot-access). Unlocking erases data. Start from **working rooted Android A** on the exact V33 firmware; grant ADB shell root. Unlocking, rooting and installing Windows drivers remain manual. The launcher does not convert a locked stock phone automatically.
2. Prove **physical Fastboot** access using the phone buttons and menu. Charge above 50%, authorize USB debugging, and keep the cable attached throughout installation and Android return. Do not run an OTA or another flashing tool during this process.
3. Install Windows Python **3.10+**, official [Android Platform-Tools](https://developer.android.com/tools/releases/platform-tools), and **WSL Ubuntu**. In Ubuntu install `python3`, `build-essential`, `clang`, `lld`, `binutils`, and **7-Zip 23 or newer** (`7z` or `7zz`, with APFS support). An older `p7zip` is insufficient. The build also uses the Windows Consolas font. The launcher creates its own Python environment and installs Pillow and Unicorn 2.1.4 through pip.
4. Allow **at least 8 GiB free on Windows and 24 GiB in WSL**. Downloads transfer about **5.83 GB**, then occupy about **7.47 GB** before extraction. If WSL's virtual disk is on the same Windows drive, budget for both together. Allow several GB of available RAM and Windows commit capacity for a 2.48 GB copy-on-write mapping; close memory-heavy tasks before the emulator phase. Builds may take an hour or more on a busy machine; this is not an instant installer.
5. Download and extract the complete source for the [tested installer preview](https://github.com/timuryung/hakios-kingkong9/releases/tag/v0.2.1-tested-installer-preview). Open PowerShell in its repository directory. This version fixes binary capture and reboot identity checks; the older v0.2.0 source lacks those fixes. The pinned v0.2.0 component kit is intentionally unchanged and is obtained automatically.

Apple system files are downloaded on the owner's machine and remain subject to Apple's terms. This project distributes its open-source kernel/helper components, not Apple's system image or SDK. No Apple SDK is required for this prebuilt-component workflow.

## One launcher

Get your own serial with `adb devices -l`, then run:

```powershell
.\Install-KingKong9.ps1 -Serial 'YOUR_SERIAL' -Adb 'C:\Android\platform-tools\adb.exe' -Fastboot 'C:\Android\platform-tools\fastboot.exe' -Install
```

The default private workspace is `%USERPROFILE%\HakiOS-KingKong9-private`; use `-Work 'D:\KingKong9-private'` for another new directory outside the repository. Replace the serial and tool paths. PowerShell may require unblocking the reviewed downloaded script under your local execution policy; the launcher does not change that policy.

The first phase downloads, reconstructs and verifies all four components. Next it saves recovery material, plans storage, compiles the target-specific loader and runs its image tests. Only after these pass does it ask you to enter **Fastboot using the physical buttons**, then press Enter. The staged flow checks recovery, prepares supported B maps if necessary, boot-tests Android B/A, installs verified system storage, boot-tests B/A again, and runs a **five-minute slot A trial**. It restores the saved normal Android A after return. Android setup/USB authorization or a recovery interruption may require your attention; this is a supervised workflow.

Use `-Seconds 900` for 15 minutes. The timer starts after loading; downloading and booting add time. Keep USB connected until normal A restoration finishes. The return timer is not a guarantee against a kernel hang; physical Fastboot remains necessary.

For host-only component preparation, with no phone required:

```powershell
.\Install-KingKong9.ps1 -ComponentsOnly
```

Omit `-Install` with a serial to capture/build/test without partition writes. Rerun the same command with `-Install` only while its journal is still `planned`. `-Offline` requires previously cached downloads and Python dependencies; it still rechecks their hashes.

## How Android B is protected

The launcher uses the [existing staged installer](INSTALLER.md) without bypassing its gates. It never flashes `boot_b`, GPT, vendor_boot, vbmeta or userdata. It retains Android data extents and checks the captured B partitions. Both Android slots must actually boot before and after adding the system bundle. The experimental boot image is written only to A; normal A is saved for restoration.

Both slots share Android system storage. B is therefore not an independent full-device backup, and a successful host build cannot prove recovery on fresh hardware. Unknown firmware/layouts, insufficient free space, pending snapshots, corrupt inputs or failed boot checks stop installation.

## Interrupted setup or recovery

- Download failure: rerun the same command. Verified files are reused; the large stored rootfs member resumes its partial transfer. Compressed members restart. A size/hash mismatch stops instead of accepting the file.
- Extraction/component assembly failure: keep the workspace and error. An interrupted assembly is deliberately not reused. Use a new `-Work` directory after resolving the cause; keep old downloads for diagnosis rather than deleting recovery material.
- Partial backup, boot build or attachment: preserve the directory and investigate. The launcher does not overwrite partial recovery/build outputs.
- **Once any device installation stage has started**, do not rerun setup or create a replacement plan. Use the original `plan` subdirectory and [journaled recovery commands](INSTALLER.md#recovery-and-interrupted-installation). If A hangs, enter physical Fastboot and select previously tested B or restore this phone's saved normal A as directed there.

Keep the entire private workspace and another copy of its backup. It contains personal device identifiers and recovery images; do not upload it.

## Component provenance and limits

[`components.json`](tools/profiles/kingkong9-v33/components.json) pins the release kit, Apple archive members and all reconstructed images. [`component_release.py`](tools/component_release.py) packages the open-source helpers and kernel; Apple launch-job files are regenerated from the owner's download. [`component_linux.py`](tools/component_linux.py) reconstructs the helper/system containers and rejects any differing output hash.

The public kernel has fixed-length version, builder-name and diagnostic source-path strings replaced to remove the development username and add author/source attribution. All other bytes, including code, are unchanged. Its distinct SHA-256 is recorded in the profile. The [14 December native test](evidence/installer-20261214/README.md) used this public variant; older evidence in `evidence/installer-preview/` remains a historical record of host/emulator validation and reconstruction checks.

Wi-Fi remains unavailable, and the other limits in the [feature table](README.md#tested-status) still apply. No second fresh-phone installation or physical recovery qualification is claimed.
