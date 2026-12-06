# Development map

The public tree preserves the original workspace layout so relative source imports remain understandable. It excludes the private inputs on which the assessment scripts depend. Some scripts still use explicit development paths, now replaced with generic placeholders; adapt them to your environment before use.

The new [fresh-phone preparation tool](tools/fresh_phone.py) is self-contained: Python 3.10+, official ADB and a device serial. It automates inventory, rooted recovery captures and offline integrity verification, with 13 synthetic host tests. Follow [FRESH-PHONE.md](FRESH-PHONE.md); it does not implement the remaining storage/build/flash stages.

The [installer preview](INSTALLER.md) adds a reusable staged storage/boot executor and strict LP planner, with failure-injection tests. The [device-specific image builder](BUILDER.md) now recompiles the loader, regenerates target identity/storage bindings, preserves that phone's Android return payload, and runs fresh image suites before attachment. It consumes hash-pinned kernel/helper binaries; it does not yet prove their independent reproducible builds. A second-device installation and physical recovery test remain release gates.

## Components

| Area | Source |
| --- | --- |
| Bounded loader and Android handoff | `xnu-kernel-mtk-helio/loader/xnu_probe.c`, `xnu_probe_start.S` |
| Boot header v4 packaging | `loader/bootimg_v4.py`, `loader/chainboot.py` |
| MT6789 UFS initialization and read path | `loader/ufs_cold_readonly.h` |
| GPU power and bounded jobs | `loader/kingkong9_gpu_power.h`, `kingkong9_gpu_jobs.h` |
| XNU Mali support | `kernel/overlay/bsd/dev/mtk_mali.c` |
| FT8725 touch and MT6366 buttons | `kernel/overlay/bsd/dev/kingkong9_ft_*.h`, `kingkong9_keys*.h`, `mtk_keys.c`, `hakios_input.c` |
| Framebuffer and black sleep | `kernel/overlay/iokit/Kernel/MiniIOMobileFramebuffer.cpp` |
| User input bridge | `userland/src/inject.c`, `kk9_input_batch.h` |
| Kernel patches and build | `kernel/patches/`, `kernel/overlay/`, `kernel/assemble.sh`, `kernel/build.sh` |
| Device tree / image assembly | `kingkong9-assessment/checkpoint_device_tree.py`, `build_xnu_checkpoint.py` |
| Storage preparation | `plan_system_storage.py`, `prepare_system_metadata.py`, `prepare_system_bundle.py`, `install_system_bundle.py`, `storage_metadata_transaction.py` |
| Verification / supervised run | `test_xnu_checkpoint.py`, `test_ufs_cold.py`, `test_full_system_boundaries.py`, `run_xnu_checkpoint.py` |

Paths in the component rows are relative to `xnu-kernel-mtk-helio` unless otherwise shown.

## Build and validation

Use the upstream kernel README for toolchain/dependency setup, then assemble the retained overlay/patches against **XNU 8796.121.2**. The development kernel was built in WSL Ubuntu with a separate Linux-filesystem worktree. The latest tested kernel SHA-256 is `0c911b67b819ab18d5127063e60f9bc602b9532ef2e0a383d3bc09d4f78e670f`.

The reference boot configuration and selected archived driver headers are in `evidence/gpu-v9/`. The complete private build also needs the matching stock/rooted Android images, captured RAM/DT/register evidence, APFS inputs, generated checksums, storage-install journal and prior checkpoint proofs. The public source snapshot is not a replacement for those inputs. An exact binary rebuild has not been demonstrated from this export.

Host-only source checks that do not require the phone include:

```sh
cd xnu-kernel-mtk-helio
python3 tests/bootimg_test.py
python3 tests/loader_layout_test.py
```

The loader-layout test needs the cross-compiler tools and may report a skip if unavailable. Read each test's requirements rather than treating a skipped test as a pass.

For a new interactive image in a complete local workspace, run the UFS driver, full-system boundary and complete-image emulator suites before using the checkpoint runner. Their results must identify the exact image hash. Existing results cannot certify a rebuilt image.

## Wi-Fi work paused

MT6631 WMT initialization/calibration and two WLAN ROM version replies over DMA were verified on hardware. Full memory restoration and Android recovery passed. The main WLAN download candidate `wifi-download-v2` was **not flashed**; its emulator suite was interrupted when publication work began. The capability-query driver is newly written, offline work; only its packet codec has host tests. It has no native test or boot integration.

No native scan, association, DHCP, Internet connection or iOS Wi-Fi service is established. Do not enable the old MT6768 CONNSYS path unchanged on this board.

## Evidence interpretation

Hardware-result JSON, emulator results and user observations are separate evidence. The latest gpu-v9 parser confirms real GL triangle readback and GPU cleanup, but reports `coreanimation_gpu_backend_verified: false`; a smoother UI reported by the user does not override that narrower automated finding. Volume-control response does not prove speaker audio.

Earlier upstream docs describe another phone. The current KingKong-specific entry point is the root [README](README.md) and [startup guide](START.md).

## Automatic component preview

[QUICKSTART.md](QUICKSTART.md) describes pinned downloads and local APFS reconstruction using a separate open-source binary kit. This removes manual component collection for the supported profile; it does not establish a source-to-binary reproducible XNU/Mesa build or fresh-phone qualification. Public-kernel diagnostic/build metadata changes are recorded separately from original native evidence. The component recipe caps APFS compression at two workers and bounds queued results while preserving output order.
