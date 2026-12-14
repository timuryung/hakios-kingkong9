# Installer hardware test — 14 December 2026

Author and device owner: **Timurara**. Device: **CUBOT KINGKONG 9 / MT6789**, firmware `CUBOT_KINGKONG_9_D071C_V33_20260618`.

The development handset had been restored to official Android, relocked and wiped before this installation. For this test the owner unlocked it again, completed Android setup, authorized USB debugging and granted ADB shell root through Magisk. Physical Fastboot access was confirmed using the phone buttons. Unlock/root preparation was outside the installer.

## Observed result

- The setup CLI used verified cached public components and a new capture of this phone to generate a new, device-specific 900-second boot A image.
- The generated image passed 58 ARM64 UFS cases, 5 full-system boundary cases and 9 packaged-loader/XNU cases. The host suite passed all 97 tests.
- The staged installer prepared the supported Android B fallback map, booted Android B and A, installed the system bundle with a matching full readback hash, then booted both Android slots again. Android reported boot completion on V33 with enforcing verity.
- The script flashed the generated image to A and started the native trial. In response to a question about the home screen, touch and power/volume buttons, the owner reported **“everything works”**.
- The phone returned to Android. USB debugging toggling/reconnection was needed before the script could continue; it then collected the return log, restored saved normal rooted A and exited successfully with journal state `installed-verified`. A live check confirmed slot A, Android boot completion, shell root and the original P3 modem. The final health check verified the saved boot A/B hashes and installed storage metadata.

The generated image SHA-256 is `9d250c5e4d2f06ddc3e102c26f331a1b74817d65667ec84b19c290e0d58da81a`. This identifies the tested private artifact; it is not an image for another phone to download or flash. The public kernel used in this trial is SHA-256 `913adc048c10b6ad64796fcb6cd60e1c8a957ad662ac6f810fbcca1a8767bde3`.

## Fixes exercised

Binary captures previously included `dd` diagnostic output on this ADB transport. The read command now suppresses that output while retaining exit-status and exact-length checks.

Device-tree checks previously rejected the same phone after reboot because boot timing, fuel-gauge samples, DRAM diagnostic values, touchscreen ADC readings and measured display refresh changed. The new identity helper normalizes only named fields with expected shapes, including refresh measurements within 115–125 Hz of the 120 Hz mode. Runtime checks still bind memory and reservation ranges, framebuffer addresses/size/panel, register maps, boot security arguments and other configuration. Regression tests check that configuration changes remain rejected.

The first attempts stopped at those checks. After fixing them, installation continued using the existing plan, journal and documented `recover-a`, `test-android`, `install-storage` and `boot-ios` stages. No checks were bypassed, and private evidence was not relabeled. **This was a supervised, interrupted development installation, not a clean unattended run of the final launcher from beginning to end.**

## Scope

This is a native test on one stock-restored handset. It does not establish compatibility with a second fresh KingKong 9, other firmware or different hardware revisions. Components were already cached, so this run did not retest downloading them. The public PowerShell launcher delegates to the tested Python workflow; its host dependency installation was not repeated in this native run.

Android B was actually boot-tested before and after storage installation, and `boot_b` was not flashed. A and B still share Android system storage; B is not a separate full-device backup. Wi-Fi remains unavailable, and this run does not establish cellular, camera, audio or complete Metal compatibility in HakiOS.

Only summarized evidence is published. Device identifiers, raw logs, captures, recovery images, plans and Apple system files remain private. Historical build-time `fresh_device_boot_tested: false` fields are retained; this dated record describes the subsequent native run.

See [result.json](result.json) for the machine-readable summary and source/image hashes.
