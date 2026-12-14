# KingKong 9 installer preview

**Hardware-tested development preview.** On 14 December 2026 the corrected installer built and installed the port on the development KingKong 9 after official V33 restoration and new unlock/root preparation. Both Android slots passed the installer's boot checks, and the owner confirmed the HakiOS home screen and controls worked. See the [native test record](evidence/installer-20261214/README.md), including the staged recovery used during development. It has **not been installed on a second, fresh phone**.

There is still an essential prerequisite: a **validated boot build for the target phone's captured GPT/storage layout and its own rooted Android A image**, plus the exact reference APFS inputs. The [setup launcher](QUICKSTART.md) now obtains/reconstructs these components and drives planning, building and staged installation. The [device-specific image builder](BUILDER.md) now generates and tests that build from a private plan, the target backup and separately supplied qualified kernel/helper inputs. It does not supply Apple system files, unlock/root a phone, or make the existing development-phone boot image portable. Without those inputs it stops before installing storage. Unlock/root preparation and physical recovery access still require the owner.

Author: **Timurara**. Target profile: CUBOT KINGKONG 9, MT6789, firmware `CUBOT_KINGKONG_9_D071C_V33_20260618`. Unknown firmware, missing space, different geometry and ambiguous slot maps are rejected. Do not bypass a failed check.

## What preserves Android B

The installer never flashes `boot_b`, vendor_boot, vbmeta, GPT or userdata. It verifies B's captured full partition hashes and the expected stock V33 image prefixes. It keeps existing Android data extents in place and adds the bundle only after the last extent used by **any** of the six LP metadata copies.

The known factory layout has an incomplete B map. For that exact structural pattern, the planner generates B metadata that maps the existing read-only Android A system bytes under B's partition names. Only B's primary/backup metadata copies change in this stage. If B already has complete maps, they are retained. Both cases require actual Android B boot and return to rooted A before installation can continue.

After adding the `darwin` allocation, both slots must boot again before iOS is flashed to A. The timed trial then restores the target phone's saved normal Android A image. These checks reduce risk; they do not guarantee recovery from hardware failure or simultaneous OTA activity. A and B share Android system storage and are **not independent full-system backups**. Never run an Android OTA or another flashing tool during this workflow.

## Prerequisites

1. Finish the unlock/root, personal-data backup and physical Fastboot preparation in [FRESH-PHONE.md](FRESH-PHONE.md). Start from working rooted normal Android **A**, at least 50% battery, with USB debugging authorized. Keep the exact stock firmware and its recovery procedure.
2. Use Python **3.10+**, official ADB/Fastboot, and this complete repository. The installer additionally includes AOSP `avbtool.py` with its original license. Do not run Python with `-O`.
3. Capture with the updated `fresh_phone.py backup`. Older captures without `super-prefix.bin` and `gpt-prefix.bin` need to be recaptured. Store the backup and installer work directory outside the repository, and copy the backup to another drive.
4. Obtain matching `root.apfs` and `system.apfs` using [automatic component setup](QUICKSTART.md), or supply exact private copies. This preview accepts only the two exact reference hashes defined in `tools/install_port.py`; their sizes are 4 MiB and 2,476,732,416 bytes. Files are not distributed here. A different iOS image requires new build/driver qualification.
5. Generate and test a device-specific image using [BUILDER.md](BUILDER.md), including its Windows/WSL, Python, Unicorn and Pillow prerequisites. **Downloading the original phone's boot image does not satisfy this prerequisite.**
6. Have several GiB free on the PC and more than the 2.48 GB bundle plus 256 MiB free in the phone's staging filesystem. Keep the cable connected throughout the operation. On this profile ADB and Fastboot serials must match; an unexplained difference is rejected.

## Prepare a private installation plan

All commands below run from the repository root in PowerShell. Replace the example paths/serial. The initial commands access only local files.

```powershell
$work = 'D:\KingKong9-private\install-01'
python -E .\tools\install_port.py plan --backup 'D:\KingKong9-private\backup-01' --root-apfs 'D:\OwnInputs\root.apfs' --system-apfs 'D:\OwnInputs\system.apfs' --out $work
if ($LASTEXITCODE -ne 0) { throw 'Planning failed; do not continue.' }
python -E .\tools\install_port.py inspect --work $work
```

Planning verifies the backup, reference inputs and stock B files, calculates the allocation, reconstructs all metadata copies, and writes a new system bundle and recovery image into `$work`. It refuses to overwrite an existing directory. `inspect` prints the exact **plan SHA-256**, allocation size/offset and current state. It does not certify hardware installation or an iOS boot.

The plan includes the device identity, captured metadata and private paths. Keep the entire work directory private. Do not upload it or copy it to another phone. Hashes detect accidental mismatches; they are not signatures or an authenticity guarantee for downloaded files.

## Build and attach a target-specific image

Follow [BUILDER.md](BUILDER.md) and run `tools/install_port.py build-image` to compile, package, test and attach the target image in one host-only command. If a build was generated separately with `tools/build_device.py`, use `attach-build` below.

The build directory must contain these exact files:

| File | Required evidence |
| --- | --- |
| `boot-a-checkpoint.img` | Full 64 MiB boot A image with valid AVB hash metadata, the target's normal Android kernel/ramdisk, and 300- or 900-second XNU return |
| `build-verification.json` | Checkpoint 54, identified GPU/input kernel and helper, target GPT hash, installed metadata hash, calculated system/helper LBAs and supported runtime |
| `identity-provenance.json` | The builder's private target-device identity record; its serial must match the private plan |
| `emulator-tests.json` | Fresh full-image suite identifying the image hash, timed return, GPU/DMA cleanup and failure cases |
| `full-system-boundary-tests.json` | Fresh first/middle/final/overrun tests for the actual allocation |
| `ufs-tests.json` | Fresh UFS suite with matching image/driver hashes and zero storage-write commands; copy the build's UFS `results.json` under this name |

The checks compare the image's real Android return payload and boot arguments with the private backup, and independently verify AVB using the bundled AOSP tool. A report for the old phone cannot certify a new image. Wi-Fi diagnostic builds are excluded.

```powershell
python -E .\tools\install_port.py attach-build --work $work --build 'D:\KingKong9-private\validated-build'
if ($LASTEXITCODE -ne 0) { throw 'Build does not match this device plan.' }
```

Attachment is local only. It does not claim native success. If attachment fails, keep the directory for diagnosis; do not create a fake `attachment.json` or relabel test results. A failed attachment may leave a partial `candidate` directory; preserve it and investigate before preparing a replacement work directory.

## Run the staged installation

Only for a qualified developer test with the inputs above: enter Fastboot with the **physical button/menu sequence**, not an ADB command. This lets the initial stage check the recovery connection and return to Android A before writing partitions.

```powershell
$phoneSerial = 'YOUR_SERIAL'
$planHash = 'EXACT_SHA256_FROM_INSPECT'
$common = @('--work', $work, '--adb', 'C:\Android\platform-tools\adb.exe', '--serial', $phoneSerial, '--fastboot', 'C:\Android\platform-tools\fastboot.exe', '--fastboot-serial', $phoneSerial, '--apply-plan', $planHash)
python -E .\tools\install_port.py install @common
if ($LASTEXITCODE -ne 0) { throw 'Installation stopped. Preserve the journal and follow recovery below.' }
```

The command performs these stages in order:

1. Observe Fastboot, reboot to normal rooted A, and recheck captured identity/storage.
2. Validate the generated fallback maps using Android's own `lpdump` parser, including a corrupt negative control; publish B maps only when required.
3. Boot Android B and then A; verify firmware, verity, boot completion and unchanged protected partition hashes.
4. Validate candidate `darwin` maps with Android `lpdump`; stage and hash-check the bundle, write only its unused-space range, and verify the entire readback **before publishing metadata**.
5. Publish complete metadata copies with durable intent records, backup copies first, and verify each readback. Boot-test B and A again.
6. Verify the bound boot image and installed bundle, flash only boot A, wait for the timed Android return, and restore saved normal A.

Keep USB and the terminal connected until completion. If B's USB authorization/debugging needs attention, handle it on the phone; the installer stops after a bounded timeout instead of recording an unobserved successful boot. A screen appearing in a simulator is not a fresh-phone qualification result.

## Recovery and interrupted installation

Do **not** start a new plan over an interrupted installation. Preserve `plan.json`, all prefix images, `android-a.img`, `journal.json`, the private backup and transcript. The journal records which complete metadata copy was being written. There is no unattended retry that overwrites an unknown state.

If Android does not return, enter physical Fastboot and run:

```powershell
python -E .\tools\install_port.py recover-a @common
```

This flashes only the plan's saved Android A image, selects A, reboots, and checks normal A plus the protected B/GPT hashes. It does not repair unknown shared metadata. If hardware Fastboot is unavailable, use the exact vendor firmware recovery route; this preview cannot replace it.

Once rooted normal A is running, a failed metadata/bundle operation can be reversed with:

```powershell
python -E .\tools\install_port.py rollback @common
```

Rollback restores only the recorded transition's metadata, verifies it, and leaves unreferenced bundle bytes alone. Storage rollback returns to the prepared Android fallback maps, **preserving B**. A verified B fallback cannot be removed by the fallback rollback command. A torn copy is accepted only at the journal's recorded in-flight index and only while its paired copy is still known-good. Unknown changes, missing journals or damage to both copies stop automatic recovery.

After successful recovery, use `inspect` and continue only the stage indicated by the state:

| State | Next command |
| --- | --- |
| `planned` | `verify-recovery`, then `prepare-fallback` (or a fresh full `install` with a valid build attached) |
| `fallback-awaiting-boot-tests` | `test-android` |
| `fallback-verified` | `install-storage` |
| `storage-awaiting-boot-tests` | `test-android` |
| `installed-verified` | `boot-ios` for another bounded run, or `rollback` to unpublish the Darwin mapping |
| `publishing`, `rolling-back`, `bundle-write`, `needs-metadata-recovery` | Investigate the journal; recover normal A if needed, then journaled `rollback` |
| `testing-b`, `returning-a`, `ios-flashing`, `ios-running`, `restoring-a` | Use physical Fastboot and `recover-a`, then inspect/retest |

Use the same `$common` arguments for the stage commands. Never select B as a recovery fallback until it has actually passed a boot test on this device. An Android OTA can invalidate the captured plan; automatic recovery then refuses to overwrite the changed layout.

## Validation and remaining release gates

Run host tests without a phone:

```powershell
python -E -m unittest discover -s tests -p 'test_*.py' -v
```

The tests cover metadata parsing, preserving all Android mappings, insufficient space, precondition gates, write order, loss of connection before/during/after each metadata copy, exact rollback and refusal of foreign changes. Saved development-phone metadata also reproduces its historical fallback repair and system allocation byte for byte. These tests do not establish fresh-device reliability.

Before this can be advertised as an easy installer for other owners, the project still needs a complete install of the generated image on a separate stock KingKong 9, and physical recovery/rollback tests there. The automated image builder covers packaging and fresh emulator tests; it does not yet establish those hardware results. Only the already-prepared development phone is available at present. **Do not reset that working phone merely to claim a fresh installation test.**

Format references: [AOSP LP metadata structures](https://android.googlesource.com/platform/system/core/+/refs/heads/main/fs_mgr/liblp/include/liblp/metadata_format.h) and [Android dynamic partitions](https://source.android.com/docs/core/ota/dynamic_partitions/implement).
