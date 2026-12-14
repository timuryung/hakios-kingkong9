# Fresh CUBOT KingKong 9 preparation

Port author: **Timurara**. Target: **KINGKONG 9 / KINGKONG_9**, MediaTek **MT6789**, firmware **CUBOT_KINGKONG_9_D071C_V33_20260618**.

The new [preparation script](tools/fresh_phone.py) automates inventory and recovery captures. It is **not an end-to-end iOS installer**. The public release does not include a flashable image, Apple system/SDK inputs, vendor firmware, or a validated fresh-device storage installer. A successful backup does not mean the phone is ready to boot this port. The storage/build stages below now have a developer preview, with fresh-device hardware qualification still outstanding.

The script has host fixture tests; it has **not been run on a second, factory-fresh phone**. Historical hardware results describe the development phone only. Do not use another KingKong model or a different firmware with the reference boot image.

A new [installer development preview](INSTALLER.md) automates subsequent staged storage, Android fallback checks and boot/recovery operations when supplied with a matching validated boot build. The [automated image builder](BUILDER.md) supplies target-specific packaging and fresh emulator tests from qualified private inputs. Neither tool claims fresh-device hardware qualification.

For automatic downloads, component reconstruction and the combined build/install launcher after unlock/root preparation, use [QUICKSTART.md](QUICKSTART.md). The preparation-only tool described here remains available separately.

## 1. Prepare the PC and keep a recovery route

- Use Python 3.10 or newer and official [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools). The script uses only Python's standard library. WSL/Linux build tools are needed later for component reconstruction and loader compilation, not for inventory or backup.
- Keep the exact official firmware package for your phone, its checksums, and its vendor recovery procedure. Obtain this from CUBOT/support; this repository does not supply a firmware download. Do not substitute a similarly named KingKong model or blindly flash V33 over a different build.
- Back up personal data separately before unlocking. The preparation script does not back up apps, accounts, photos, encryption keys, or userdata.
- Charge above 50%, keep a reliable USB connection, and finish Android updates before capturing or modifying partitions. Avoid an OTA during the port experiment; it can change the shared layout and break the fallback.
- Enable Developer options, USB debugging, and OEM unlocking. Unlock Android and accept this computer's USB authorization prompt. On Windows, install the appropriate signed driver if ADB/Fastboot is missing; the two modes may need different drivers.

The examples below are PowerShell, run from the **repository root**. Adjust the platform-tools path and use your own serial. Do not paste `YOUR_ADB_SERIAL` unchanged.

```powershell
$adb = 'C:\Android\platform-tools\adb.exe'
$fastboot = 'C:\Android\platform-tools\fastboot.exe'
& $adb devices -l
$phoneSerial = 'YOUR_ADB_SERIAL'
$captureRoot = Join-Path $HOME 'KingKong9-private'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$inventoryDir = Join-Path $captureRoot "inventory-$stamp"
python .\tools\fresh_phone.py inventory --adb $adb --serial $phoneSerial --out $inventoryDir
```

This command works without root. It checks the exact model, device codename, platform, firmware, completed Android boot, known A/B slot and battery. Exit code **0** means these inventory checks passed, **2** means at least one did not, and **1** means an error. Inspect `inventory.json`; `ready_to_flash` intentionally remains false. It does not certify recovery, root, inactive-slot contents, or free storage. A mismatch is a stop point, not something to bypass with a flag.

Captures contain a serial, unique disk identifiers, firmware and device configuration. Keep them private and outside this repository. The script refuses output inside its repository and refuses to overwrite an existing output directory.

## 2. Unlock and prove hardware Fastboot access

Unlocking normally erases user data. See Android's [bootloader unlock documentation](https://source.android.com/docs/core/architecture/bootloader/locking_unlocking). The script does not send unlock commands.

On the development KingKong 9, holding **Volume Up + Power** through startup reached the boot-mode menu. Use the menu's actual key instructions to select Fastboot. Verify this **without relying on ADB** before experimenting; a hung kernel cannot accept `adb reboot bootloader`.

```powershell
& $fastboot devices
# Use the serial actually listed in Fastboot; it may differ from the ADB serial.
$bootSerial = 'YOUR_FASTBOOT_SERIAL'
& $fastboot -s $bootSerial getvar current-slot
& $fastboot -s $bootSerial getvar unlocked
```

If locked, OEM unlocking is enabled, your data is backed up, and you are ready for the reset:

```powershell
& $fastboot -s $bootSerial flashing unlock
```

Confirm on the phone. Continue only if the command and phone both report success. Then reboot, finish Android setup, re-enable USB debugging and authorize the PC again. Do not relock with modified images installed. Unsupported Fastboot commands are a reason to inspect the device, not to substitute critical-unlock/erase commands. `fastboot boot` and `fastboot fetch` were unavailable on the development phone.

## 3. Establish rooted Android and save the original images

Follow the [official Magisk installation guide](https://topjohnwu.github.io/Magisk/install.html) using **this phone's exact matching stock image**, patched on this phone. Preserve the untouched stock image and package separately. The tested V33 configuration used Magisk 31.1, Android boot header v4, a separate vendor_boot v4, and 64 MiB boot partitions. Do not copy someone else's patched boot image.

The development setup rooted slot A. On a fresh phone, first determine the running slot and its matching firmware. If stock A already boots, patch its matching `boot.img` and flash only `boot_a` using your verified Fastboot connection. Do not assume A is usable if the phone starts on B: first establish a recoverable, boot-tested stock A with the exact firmware. Rooting/recovering a different starting layout is device-specific and not automated here. Do not write vendor_boot, vbmeta, super or B as an improvised root fix.

After rooted Android starts, grant shell root in Magisk:

```powershell
& $adb -s $phoneSerial shell su -c 'id -u'
```

The result must be `0`. Rooted `boot_a` is a working Android recovery image, **not the original stock boot**. Keep both separately labelled. At least one validated normal Android image must be available before experimental flashing.

## 4. Capture and verify recovery material

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backupDir = Join-Path $captureRoot "backup-$stamp"
python .\tools\fresh_phone.py backup --adb $adb --serial $phoneSerial --out $backupDir
if ($LASTEXITCODE -ne 0) { throw 'Backup incomplete; inspect the error before proceeding.' }
python .\tools\fresh_phone.py verify --backup $backupDir
if ($LASTEXITCODE -ne 0) { throw 'Backup integrity check failed.' }
```

The backup operation requires unlocked/rooted Android, the exact tested firmware, at least 50% battery and an idle `snapshotctl` state. It does not write partitions, reboot, or select slots. Root authorization itself may persist a Magisk permission on the phone.

It captures:

| Material | What is checked |
| --- | --- |
| Both boot, vendor_boot and vbmeta partitions | Required; bounded sizes, boot header versions, exact-length reads, host SHA-256 matched to a second device-side partition hash |
| Both dtbo, vbmeta_system and vbmeta_vendor partitions | Included when present; absent optional partitions recorded |
| Shared super geometry and all metadata slots/copies | Matching geometry copies and checksum, tested geometry, calculated metadata-region length, identical metadata at end of capture |
| Primary and backup GPT on the disk containing super, plus protective MBR | Disk discovered from the actual super mapping; GPT header/table CRCs, bounded locations and agreement between tables |
| Live DT and memory resource listing | FDT magic/length checked; resources saved for later layout review |
| Android Wi-Fi interface address | Saved privately for generated device-tree identity; does not enable Wi-Fi or change its port status |
| Phone properties and snapshot state | Checked before/after; files recorded in the manifest |

This is **not a full-phone backup**: it excludes full super contents, userdata, radio/NVRAM/calibration partitions and other firmware. The script captures raw LP metadata but does not validate its logical partition mappings; that needs the next stage. It neither proves B can boot nor repairs B. Keep the full matching stock package and personal-data backup as well.

The `verify` command works offline. It checks every manifest file's length and SHA-256 and refuses unsafe file paths. It detects accidental loss/corruption; it is not a signed authenticity check. Copy the completed directory to another drive and run `verify` there too. If a capture is interrupted, keep the partial directory for diagnosis and rerun to a **new** directory. No completed backup manifest means no usable completed capture.

## 5. Establish both Android slots before adding iOS storage

Boot-test A and B separately using hardware Fastboot. Record the selected slot, successful Android boot and exact boot hashes. Keep a known working slot and the original images available during the test. Do not assume selecting a slot repairs it.

```powershell
# Only after saving matching images and proving hardware Fastboot recovery:
& $fastboot -s $bootSerial set_active b
if ($LASTEXITCODE -ne 0) { throw 'Slot selection failed; do not reboot yet.' }
& $fastboot -s $bootSerial reboot
# Once Android finishes booting and ADB reconnects:
& $adb -s $phoneSerial shell getprop ro.boot.slot_suffix
& $adb -s $phoneSerial shell getprop sys.boot_completed
```

The expected values are `_b` and `1`; observe that Android actually works. Return to Fastboot using the buttons, select A with the same success check, and confirm `_a` / `1` in Android. If either fails, repair stock Android before continuing. The development phone needed **logical-partition metadata repair**; copying a boot image did not fix it. Its raw GPT, super metadata and offsets must not be reused on a fresh phone.

## 6. Plan, build and install with the preview

Continue with [INSTALLER.md](INSTALLER.md) for the private storage plan, then [BUILDER.md](BUILDER.md) for the `build-image` command. It recompiles the loader, uses your saved Android return kernel/ramdisk, computes this phone's GPT/storage bindings, generates its device tree, and runs fresh tests before attachment. Kernel, helper and system inputs must match the qualified hashes; [the setup launcher](QUICKSTART.md) now obtains/reconstructs them automatically.

The staged installer checks physical Fastboot recovery, prepares a B fallback map only for the supported factory pattern, and requires actual Android B/A boot tests. It installs the bundle into verified unused space without moving Android extents, verifies readback, boot-tests both slots again, then runs a timed A trial and restores normal A. Preserve its plan and journal for interrupted-install recovery. Do not manually repair an incomplete B map by copying another phone's metadata.

The historical `kingkong9-assessment` build/flash scripts still contain development-specific defaults and placeholder paths. Use the new `tools/fresh_phone.py`, `tools/install_port.py` and `tools/build_device.py` workflows instead. The shared ARM64 test scripts now accept private builder contexts when launched by `build-image`.

The corrected flow has host/image tests and a [14 December 2026 native test on the stock-restored development phone](evidence/installer-20261214/README.md). It has not been installed on a second stock phone. Independent fresh-device installation and recovery qualification remain outstanding. Keep a supervised recovery path ready and do not bypass a failed check.

## Recovery principles

For a boot A experiment that hangs, use the proven hardware Fastboot menu and select the **previously boot-tested** Android B. Restore A from **that phone's own saved matching normal Android boot image**, with the success checks in [START.md](START.md). A failure in shared super/storage is a different recovery problem; changing slots alone may not help. Do not blindly write the raw GPT/LP captures back while Android is mounted or substitute the original developer's metadata.

Wi-Fi remains paused and nonfunctional in the port. The preparation script does not change its status or touch the currently connected phone unless explicitly run in inventory/backup mode.

## Script tests

From the repository root, no phone needed:

```powershell
python -m unittest discover -s tests -p test_fresh_phone.py -v
```

These are synthetic transport/storage fixtures, not a fresh-device installation certification.
