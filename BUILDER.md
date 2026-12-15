# Device-specific image builder (preview)

The builder creates a private boot A image from **that phone's backup and installation plan**, recompiles the ARM64 loader, runs fresh image tests, and attaches it to the staged installer. It issues **no ADB or Fastboot commands**. It does not unlock/root a phone, compile XNU or Apple userland from scratch, or supply their binaries.

This is a developer preview for the exact KingKong 9 V33 profile. The generated 900-second image passed a [native trial on the stock-restored development phone on 14 December 2026](evidence/installer-20261214/README.md). A second stock phone is still needed for independent installation/recovery qualification. The generated image is not portable to another device.

Use [QUICKSTART.md](QUICKSTART.md) to download and reconstruct the exact components automatically, then build/install through one launcher. The manual commands below remain available for developers.

## Prepare the host and inputs

Use Windows, WSL **Ubuntu** with `clang`, `ld.lld` and `nm`, Python **3.10+**, Unicorn **2.1.4**, Pillow, and the Windows Consolas font. The loader compiler runs through WSL using argument vectors; paths with spaces are supported. At present the CLI deliberately rejects other host operating systems. Allow several GiB of disk space and enough RAM for the 2.48 GB system mapping plus the emulator. Builds/tests can take several minutes.

Create a Python environment **outside this repository**, for example:

```powershell
python -m venv 'D:\KingKong9-private\builder-env'
$python = 'D:\KingKong9-private\builder-env\Scripts\python.exe'
& $python -m pip install 'unicorn==2.1.4' Pillow
if ($LASTEXITCODE -ne 0) { throw 'Builder dependencies failed.' }
wsl -d Ubuntu -- clang --version
wsl -d Ubuntu -- ld.lld --version
wsl -d Ubuntu -- nm --version
```

Capture the target with the current [fresh-phone tool](FRESH-PHONE.md). The builder needs its root-readable `iomem.txt`, live `hardware.dtb`, GPT, saved normal Android A, and `wifi-address.txt`. The address is private identity metadata only; it does not enable Wi-Fi. Older backups missing these files must be recaptured, not filled with another owner's values.

Follow [INSTALLER.md](INSTALLER.md) to create `$work` with `install_port.py plan`. Supply these exact qualified inputs, or use the component setup launcher; hashes identify the bytes:

| Input | SHA-256 |
| --- | --- |
| Original XNU Mach-O kernel | `0c911b67b819ab18d5127063e60f9bc602b9532ef2e0a383d3bc09d4f78e670f` |
| `root-controls.apfs` helper (5,906,432 bytes) | `08fb3ef15f2fd8e5afc96620e89e2e925e32b50d0e5fd670de0a15a6e59d9ad0` |
| `system.apfs` (2,476,732,416 bytes) | `023449a0d56c72a9641ee72639e47950475f4e5071bed3fc4bdae9f3cbcf38c4` |

The automatic component kit supplies public kernel SHA-256 `913adc048c10b6ad64796fcb6cd60e1c8a957ad662ac6f810fbcca1a8767bde3`; only fixed-length version, builder and diagnostic path strings differ from the original. Both hashes are explicitly accepted.

The plan also requires the separate 4 MiB reference `root.apfs`. That is **not** the larger controls helper carried inside boot A. See [development notes](DEVELOPMENT.md) for component sources. If your independently built kernel/helper differs, stop: qualifying a new input is separate work. The setup recipe reconstructs the APFS inputs from pinned downloads and checks every output hash. This does not establish fresh-phone hardware qualification.

## Build, test and attach in one command

From the repository root, after a successful storage plan:

```powershell
$work = 'D:\KingKong9-private\install-01'
& $python -E .\tools\install_port.py build-image --work $work --kernel 'D:\OwnInputs\xnu-arm64.experimental.macho' --helper 'D:\OwnInputs\root-controls.apfs' --system-apfs 'D:\OwnInputs\system.apfs' --out 'D:\KingKong9-private\build-01' --seconds 300
if ($LASTEXITCODE -ne 0) { throw 'Build/test failed; preserve output and stop.' }
```

Use `--seconds 180` for a three-minute return setting, or `--seconds 900` for 15 minutes. The default is five minutes. There is no unlimited option. Outputs must be new private directories outside the repository; an existing candidate is not replaced. To build without attachment, use `tools/build_device.py` with the same arguments. Its optional `--attach` requests attachment after all tests pass.

For an already installed and verified plan, `install_port.py boot-ios --build <new-build-directory>` tests a separately validated image tied to that same plan. Supply the usual work directory, device arguments and plan hash. It retains the original candidate and uses the saved normal Android A for recovery. This command does not install a new system bundle. Experimental helper variants are accepted only by their pinned content hash; enabling a Metal driver or compositor profile does not establish Metal compatibility or successful native rendering.

For developer comparisons, `build_device.py --full-frame` disables CoreAnimation dirty-region rendering and records that choice in the validated image. It requires a qualified experimental Metal compositor helper and is rejected with the normal OpenGL helper. The default remains partial redraw; this option is a diagnostic, not a Metal compatibility claim.

`build_device.py --refresh-hz 60` requests experimental 60 Hz compositor pacing; the default remains 30. This requires a Metal compositor helper. The installer binds the reported rate to the actual boot argument, and emulator checks read the resulting kernel tunable. It changes neither panel registers nor the recovery deadline and does not guarantee 60 displayed frames per second. Native frame timings and visual testing are still required.

The command:

1. Revalidates the backup/plan and all pinned component hashes. It computes the GPT checksum and system/helper LBAs from this target's captured layout.
2. Checks the hardware-tree fingerprint, physical RAM, reservations, initrd, pstore and framebuffer bounds. A changed board or unknown layout stops the build. It generates a new Apple device tree using this target's identity and a fresh random seed.
3. Compiles the loader from a private snapshot of repository sources. It embeds the target's saved Android kernel and ramdisk, qualified XNU, new boot arguments, and controls helper. It creates and independently verifies the full 64 MiB unsigned AVB image.
4. Executes the real compiled ARM64 UFS driver fault suite (58 cases), full-size storage boundary suite (5 isolated case processes), and packaged-loader/XNU emulator suite (9 isolated case processes, so multi-GiB emulator mappings are released between cases). Tests use the generated image, target GPT and allocation. Register fixtures are historical development-phone measurements, not measurements of the target.
5. Rechecks the image against the installation plan and attaches it only after all suites pass. `builder-result.json` explicitly records no device commands and no fresh-device boot qualification.

Keep the build, backup, work directory and test logs private: they include identity, paths and recovery images. `build-verification.json` records source/profile hashes; a fresh random seed means separate builds need not have identical image hashes. Old emulator reports are never copied or relabeled as results for a newly generated image.

The `kk9-static-v2` hardware fingerprint normalizes only observed V33 boot telemetry: bootprof timing cells, two fuel-gauge readings and last-shutdown time, the fixed-size DRAM MR diagnostic array, and the touchscreen ADC sample in boot arguments. Register maps, DRAM type/ranks/sizes/frequencies and diagnostic field shapes remain checked. The live installer also binds all other DT properties, memory ranges, boot settings and the separate FDT reservation table across reboots. For the 64-byte video handoff record it tolerates measured refresh values from 115 to 125 Hz around the supported 120 Hz mode, while retaining the framebuffer address, VRAM size, panel name and all other fields. The original development capture and two normal boots of the restored V33/P3 phone were compared; this does not qualify another model or firmware.

## Install and recover

Return to [the staged installation instructions](INSTALLER.md#run-the-staged-installation). Enter physical Fastboot, then run `install_port.py install` with the exact plan hash. Building alone does not flash anything.

The installer preserves all existing Android extents, requires actual B/A boot tests before and after storage installation, never flashes boot B, and saves normal A for recovery. A/B share Android system storage; B is not an independent full-device backup. Unknown state or an interrupted write requires the journaled recovery instructions, not a new plan or a bypassed check.

## Maintainer checks

Run `python -E -m unittest discover -s tests -p 'test_*.py' -v`. These synthetic tests check target binding, READ(10) bounds, memory collisions, invalid identity, hardware differences and shell-safe compiler arguments, alongside installer interruption/rollback tests. The three fresh ARM64 suites run automatically during `build-image`; they require the private inputs above. Neither type of host test certifies fresh-device hardware operation.
