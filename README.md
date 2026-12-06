# HakiOS for CUBOT KINGKONG 9

Experimental MediaTek MT6789 / Helio G99 port by **Timurara**. Tested on CUBOT V33 firmware, with Darwin 22.5.0 / XNU 8796 and an iOS userspace reaching the home screen.

This is a **source and development-evidence release**, not a universal flashable installer. The tested route starts from slot A, loads APFS images through UFS, and returns to Android after a bounded run. Slot B was separately boot-tested as an Android fallback. Both slots share Android system storage; B is not an independent backup of the whole phone.

**New owner: [Automatic component setup and installer preview](QUICKSTART.md).** Complete [unlock/root and recovery preparation](FRESH-PHONE.md), then run `Install-KingKong9.ps1`. It downloads pinned inputs, reconstructs components locally, and builds this phone's own image. Already provisioned: [Startup and Android recovery](START.md).

**Installer development preview:** [Staged installation and recovery](INSTALLER.md) implements fallback-map preparation, bounded system storage installation, A/B boot tests and timed boot-A trials. The [automated image builder](BUILDER.md) creates and tests a target-specific image from private captures and hash-verified kernel/helper/system inputs. The [setup launcher](QUICKSTART.md) now obtains those inputs automatically. No fresh-phone installation has been qualified.

## Tested status

| Feature | KingKong 9 status |
| --- | --- |
| Home screen | Reached and reported by the owner |
| Display | 1080 × 2408 physical panel, scaled virtual canvas |
| Touch | Native FT8725 input; owner confirmed accurate taps after input-queue fixes |
| Power / volume buttons | Lock/wake and volume controls confirmed by the owner |
| Screen sleep | Black screen during sleep and normal wake confirmed |
| GPU | Native Mali-G57 jobs and Mesa OpenGL triangle readback verified; owner reports smoother interaction |
| Full graphics compatibility | Partial. Metal is not verified; the latest automated log did not independently identify the CoreAnimation GPU backend |
| Wi-Fi | Not working in iOS. Separate ROM-DMA bring-up succeeded; main firmware loading is untested on hardware and work is paused |
| Bluetooth / cellular / camera / speaker audio | Not established for this port |
| Charging / battery reporting inside iOS | Not established |
| Android return | Tested timed return and restoration of normal rooted A; B boot hash and shared metadata prefix checked |

The reference interactive build is `checkpoint-54-avb-ufs-system-gpu-v9`, with a 300-second XNU runtime setting. It is experimental, and sustained reliability is not established. Display submission samples are not a controlled FPS benchmark.

## Source layout

- [`xnu-kernel-mtk-helio/`](xnu-kernel-mtk-helio/): upstream MediaTek port source with the KingKong 9 loader, UFS, display, touch, buttons and GPU changes.
- [`kingkong9-assessment/`](kingkong9-assessment/): development builders, checkpoint runner and host models. Private captures and build inputs are deliberately absent.
- [`evidence/gpu-v9/`](evidence/gpu-v9/): selected, sanitized build/results metadata. Build-time flags such as `device_boot_tested: false` are historical packaging metadata; the separate device result records the subsequent hardware run.
- [`DEVELOPMENT.md`](DEVELOPMENT.md): implementation map and reproduction limits.
- [`SOURCE-PROVENANCE.json`](SOURCE-PROVENANCE.json): upstream commit, export changes and excluded material.

The source snapshot contains later, disabled Wi-Fi experiments as development work. It is not claimed to reproduce the gpu-v9 image byte for byte. Follow the identified interactive build and its checks rather than choosing the newest diagnostic image.

## Credits and licensing

Based on [oosexgang/xnu-kernel-mtk-helio](https://github.com/oosexgang/xnu-kernel-mtk-helio), upstream commit `fa0e15fe6a991a0ec28157a934103c65b8f86038`, and Apple's open-source XNU. Existing notices and file licenses are retained; see [NOTICE](xnu-kernel-mtk-helio/NOTICE.md) and [LICENSES](xnu-kernel-mtk-helio/LICENSES/).

No Apple system image, SDK, vendor firmware, personal device backup or credentials are distributed here. This is an independent port, not affiliated with Apple, CUBOT or MediaTek.
