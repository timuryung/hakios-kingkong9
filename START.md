# Starting the KingKong 9 port and returning to Android

## Choose the right starting point

These startup commands are for the **already-provisioned, verified V33 development phone/workspace**. A source download alone does not contain a boot image or an installed APFS system. A fresh phone must complete the preparation described below first.

Use the KingKong 9 checkpoint route. The upstream examples for an Infinix phone, its eMMC driver, `xnusys` partition and `tools/xnu-cycle.sh` are not KingKong 9 startup instructions.

## Already-prepared phone

1. Charge above 50%, boot normal rooted Android on A, enable USB debugging and authorize the computer. Connect only the intended test phone.
2. Keep the matching normal rooted A image and official firmware available locally. Confirm physical Power + Volume Up can reach the boot-mode menu and select Fastboot using its on-screen controls. A USB cable alone is not a recovery method.
3. Work from the original, complete development workspace containing the private artifacts and successful storage-install journal. Install dependencies in that workspace as previously used; use its Python with Unicorn and its Android platform-tools.
4. Set the serial from `adb devices -l` in PowerShell. The published runner reads it from the environment; never publish it:

```powershell
$env:HAKIOS_SERIAL = 'YOUR_ADB_SERIAL'
.\.tools\platform-tools\adb.exe devices -l
.\.tools\platform-tools\adb.exe -s $env:HAKIOS_SERIAL shell getprop ro.boot.slot_suffix
```

The last command should report `_a`. Do not start during an Android OTA/update or pending snapshot merge.

5. Check the local image against the recorded reference. This file is **not included** in the public source release:

```powershell
Get-FileHash -Algorithm SHA256 'kingkong9-assessment/xnu-bringup/checkpoint-54-avb-ufs-system-gpu-v9/boot-a-checkpoint.img'
```

Expected SHA-256:

```text
af7626440b045e28eda46db1e41cee86617d8587297486fff47dc409c4d74515
```

6. Start a new recorded trial using an unused trial name:

```powershell
python kingkong9-assessment/run_xnu_checkpoint.py --checkpoint 54 --variant avb --revision ufs-system-gpu-v9 --trial interactive-01
```

The runner checks the exact image and test evidence, rooted A, B's boot hash, the expected shared metadata prefix, battery level and update state. It flashes **boot_a**, starts the experiment, waits for Android, collects the log, restores normal rooted A and checks recovery. It does not install the required system bundle or write boot B. If a prerequisite is missing or mismatches, stop and diagnose it; do not remove the check.

The reference image requests 300 seconds in XNU. That includes startup, so it is not five full minutes measured from the first visible home screen. Leave USB connected until the runner finishes restoring Android. A kernel hang can prevent the timed return.

7. After Android returns, unlock it. If ADB stays offline, reconnect the cable and toggle USB debugging, accepting the authorization prompt. For a trial that stopped while waiting for the return:

```powershell
python kingkong9-assessment/run_xnu_checkpoint.py --checkpoint 54 --variant avb --revision ufs-system-gpu-v9 --trial interactive-01 --collect-return
```

Use the same trial name. Read its `device-test-state.json`; successful recovery requires `normal_rooted_a_restored`, `boot_b_stock_hash_verified` and `shared_super_unchanged` to be true. The last check covers the metadata prefix, not the entire super partition.

## If the experiment hangs

Use the tested hardware button sequence to reach Fastboot. From the same complete workspace, restore A using the runner and the same trial:

```powershell
python kingkong9-assessment/run_xnu_checkpoint.py --checkpoint 54 --variant avb --revision ufs-system-gpu-v9 --trial interactive-01 --restore-only
```

To select the **previously boot-tested** Android B fallback from Fastboot:

```powershell
.\.tools\platform-tools\fastboot.exe -s $env:HAKIOS_SERIAL set_active b
# Continue only after Fastboot reports success.
.\.tools\platform-tools\fastboot.exe -s $env:HAKIOS_SERIAL reboot
```

If manual restoration of A is needed, use **that phone's matching saved rooted boot image**, not an APFS image or Mach-O kernel:

```powershell
.\.tools\platform-tools\fastboot.exe -s $env:HAKIOS_SERIAL flash boot_a 'kingkong9-assessment/root-preparation/kingkong9-v33-magisk-boot.img'
# Continue only after the flash reports success.
.\.tools\platform-tools\fastboot.exe -s $env:HAKIOS_SERIAL set_active a
# Continue only after slot selection reports success.
.\.tools\platform-tools\fastboot.exe -s $env:HAKIOS_SERIAL reboot
```

The reference normal rooted A image hash is `457d49733df628a5282e2b5c33d67f229972469fb2eb8c7b50b56f0dac6dea6d`; reference stock boot B is `a0ec206b071258e35348ccd044de4a45dedb1c596aaf5807b5adfb2243ee2e2f`. These identify the tested setup, not interchangeable images for arbitrary devices.

## Preparing a fresh KingKong 9

Use the dedicated [fresh-phone guide](FRESH-PHONE.md) and [preparation script](tools/fresh_phone.py) for model/firmware inventory, rooted recovery captures and offline integrity checks. They do not provision iOS storage or flash a boot image. The [installer preview](INSTALLER.md) and [automated image builder](BUILDER.md) now implement the storage/image stages with qualified private inputs. Fresh-device hardware validation remains outstanding. The required stages are summarized below.

This release does not yet provide a validated fresh-device installer. Preparation is engineering work, with these required stages:

1. Back up the device, obtain its exact official firmware, unlock the bootloader, establish rooted Android A and verify hardware Fastboot recovery. Unlocking can erase user data.
2. Capture its actual boot/vendor_boot headers, GPT and all logical-partition metadata copies, RAM reservations, DT, display and input configuration. Validate that the tested assumptions match.
3. Make both Android slots bootable and boot-test each. On the development phone the factory layout needed repair; copying boot A to B alone did not establish a working fallback.
4. Use [automatic component setup](QUICKSTART.md) and the [device-specific builder](BUILDER.md), or build the qualified XNU/helper inputs separately. The launcher downloads/reconstructs components and validates the target memory/storage layout; the board TOML draft alone is not a finished device package.
5. Plan and independently verify space for the read-only `darwin` logical partition and APFS bundle. The tested setup changed shared super metadata and used free space; this is separate from the later boot_a-only test cycle. Do not copy another phone's LP metadata, GPT or hardcoded storage offsets.
6. Validate/read back the installed bundle, preserve Android mappings, and boot-test Android A and B again. Save the successful install journal and the exact metadata/bundle hashes.
7. Build the interactive image, pass its host/emulator checks, then run a short supervised trial with the recovery path ready.

Do not flash the reference image to a fresh phone just because the model name matches. It embeds layout checks and expects the prepared system location. See [development notes](DEVELOPMENT.md) for the sources implementing these stages.
