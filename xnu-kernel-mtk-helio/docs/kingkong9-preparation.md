# KINGKONG 9: historical preparation journal

This journal records earlier stages and contains superseded status statements.
For the current port, working features and startup instructions, use the
[publication README](../../README.md) and [startup guide](../../START.md).

The CUBOT KINGKONG 9 (MT6789) firmware
`CUBOT_KINGKONG_9_D071C_V33_20260618` uses Android boot header v4,
a separate v4 `vendor_boot`, and a 64 MiB boot partition. Its stock ARM64
kernel has `text_offset = 0`. These facts were extracted from the manufacturer's
stock images, not inferred from the MT6768 phone.

## Container support

`loader/bootimg_v4.py` reads the v4 sections and replaces a kernel while
preserving the generic Android ramdisk and command line. It requires an
explicit partition size and unsigned-output intent. Changing the kernel
invalidates both the GKI boot signature and any device AVB footer, so they
are not reused. This does not disable AVB on the phone or establish that its
bootloader will accept the output.

`loader/chainboot.py` accepts v4 only with `--partition-size 0x4000000`
and `--allow-unsigned`. It rejects a loader whose ARM64 `text_offset`
differs from the original kernel. Output cannot overwrite an input.
The v2 path is retained for the existing phone.

`loader/build_flashed.py` has deliberately not been wired to those flags.
The normal cycle is not a supported way to flash this device.

## What remains before a device image

- Validate the loader's entry, relocation and Android return path on hardware.
  The entry now accepts the board's optional `loader.text_offset` (default
  `0x80000` for existing boards). The main/return, exception and watcher stacks
  each have 32 KiB inside the loader reservation, outside its cleared BSS.
  Linker checks reject a reservation crossing `CHAIN_OFFSET` or an entry base
  that violates the ARM64 2 MiB alignment rule. Host checks cover both zero and
  legacy offsets; this does not establish a safe live memory map.
- Validate loader/XNU allocations against the captured live memory map.
  Rooted Android now provides the live tree and named RAM reservations:
  kernel code begins at `0x40000000`, the framebuffer reservation is
  `0xfe06c000 + 0x1f93000`, and ramoops console/pmsg buffers are
  `0x4811f000 + 0x40000` and `0x48160000 + 0x10000`. The framebuffer
  pitch and pixel layout still need validation. No free DRAM addresses should
  be copied from the Infinix example.
- Describe MT6789 and this board with all drivers off first. Stock compatible
  strings are evidence for inventory, not validation of drivers.
- Establish a system-image delivery path within the authorized partition
  scope. The upstream MediaTek run cycle uses an additional system partition
  and its eMMC driver; this device has UFS. A RAM-root approach still needs a
  proven delivery and reserved-memory plan.
  The stock kernel's embedded configuration has both `CONFIG_KEXEC` and
  `CONFIG_KEXEC_FILE` disabled, so stock Android does not provide that
  alternative RAM handoff mechanism.
- Verify recovery independently and check the inactive slot's firmware
  compatibility before selecting it. An intact slot B alone is not a tested
  recovery guarantee.

## Host validation

`python3 tests/bootimg_test.py` covers v4 section boundaries, preserved
ramdisk/command line, removal of stale signatures, partition limits,
offset mismatch rejection and v2 compatibility. It runs in `make check`.
These tests use non-executable fixtures; they are not boot tests.

`python3 tests/loader_layout_test.py` cross-compiles and links the real loader
against the stand-in board at zero and legacy offsets. It checks the ARM64
header and resolved stack addresses, disjoint aligned stack ranges and BSS,
and linker rejection of an oversized reservation or misaligned entry.
Board validation also rejects overlap with the loader's 256 KiB reservation.
These checks use clang, ld.lld and nm; without them this test reports a skip.

Live diagnostics confirmed Android running on slot B. Slot A reached Linux
but failed dm-verity even after restoring the matching stock boot image.
The live logical-partition maps shared system-storage extents between slots.
A subsequent authorized restore of the official shared super image and matching
slot-A boot/verification images successfully booted Android on A, with startup
complete and verity enforcing, without wiping userdata. The factory super image
does not retain B as a complete Android fallback. Subsequently, only B's two
LP metadata copies were rebuilt to map the same read-only stock system extents.
Android's liblp accepted the map and rejected a corrupt negative control;
device readback matched exactly, with A's map and all filesystem bytes unchanged.
B then booted V33 with startup complete and verity enforcing, and returning to
rooted A also succeeded. This shares the system bytes, not an independent backup;
OTA changes can invalidate it. Physical-key bootloader entry was also confirmed.
Slot A subsequently booted with Magisk 31.1, and an ADB root shell was verified.
Read-only backups of both boot partitions match the patched A and stock B
images respectively. The bound panel driver and input enumeration identify
FT8725 hardware; the upstream reference phone's touch driver is not a match.
The original bootloader also rejected `fastboot boot`. The full XNU loader
has not been executed on the phone. The bounded checkpoint loader described
below has now executed real XNU startup through MMU and cache enable.

The stackless `loader/entry_probe.S` is a separate headless diagnostic. It writes
only a small ramoops console record and copies the original Android Image into
place. Its appended `entry_probe_chain.S` executes inside the loaded image's
extent, beyond the copy source, so no external scratch address is needed. It
preserves the firmware DTB and checks it does not overlap the loaded image.
The local build validates RAM reservations, the captured initrd, stock kernel
and ramdisk preservation, and bounds. It contains no XNU or hardware drivers.
Host CPU emulation verified full stock-kernel relocation, EL1/EL2 handoff,
non-eight-aligned file lengths, and refusal of an overlapping DTB or enabled
data cache. Then the diagnostic was flashed to boot A: its exact marker appeared
in pstore, Android completed startup on A, root worked, verity was enforcing,
and the flashed bytes matched. The normal rooted A image was subsequently
restored and its complete partition hash reverified. B's stock boot hash and
the shared LP maps were unchanged. This proves early entry/logging/Android
handoff. Subsequent XNU tests are described below; no functioning iOS system
has been demonstrated.

`loader/xnu_probe.c` and `loader/xnu_probe_start.S` implement a bounded checkpoint
loader with an Android return path. Host packaging validates the actual Mach-O
segments and a 4 GiB XNU window at 0x200000000 against the captured live DT and
Linux RAM reservations. Hardware checkpoints 1-5 passed, including initial
page tables, translation registers, MMU/cache enable, and return to Android A.
The normal rooted A image was restored and A/B boot hashes plus shared LP maps
verified after every successful cycle. The B fallback also booted after an
earlier malformed-image test. No system filesystem or slot B boot was written.

Further hardware tests reached checkpoints 10, 11, 12, 14, 16, 17, 20 and 21:
early C/platform/CPU setup, virtual-memory initialization, headless console,
then GICv3 and virtual-timer initialization. The measured boot redistributor
has affinity zero, and the actual counter frequency is 13 MHz. These are bounded
kernel tests, not proof of interrupt delivery or iOS userspace. Later scheduler
and IOKit checkpoints are described below.

The checkpoint loader now saves both EL1 timer controls and compare values,
CNTKCTL, the GIC CPU-interface registers touched by XNU, and the boot
redistributor's virtual-timer configuration. It restores them before Android
handoff and records hardware read-back verification. GIC hardware waits are
bounded. A disabled system-register interface or sleeping boot redistributor
causes this diagnostic to decline XNU entry.

The initialization emulator fixture permits only explicit GIC registers and
checks their restoration. It does not deliver interrupts. Unicorn 2.1.4's native
CNTV_CVAL MSR failed a standalone two-instruction reproduction; the fixture
models that write through Unicorn's register API. This limitation is recorded
in the test results, and real-device read-back separately verified restoration.

The phone now displays a bounded XNU boot log, visually confirmed by its owner.
A read-only capture identified active OVL0 layer 1 at 0xfea84000, stride 4320,
1080x2408, CON=0x21ff (32-bit ARGB). `checkpoint_console.h` checks that exact
configuration again at runtime, saves the upper 1152 rows in checked RAM,
draws the real returned kernel log, waits five seconds, then restores and
read-verifies every touched pixel. It never writes a display controller register.
An emulator capture validates the compiled renderer, and a changed-stride
negative case verifies it declines drawing. Its generated font contains actual
glyphs; the blank Linux host-check font is not used. This is not an interactive
console, a full display driver, or evidence of iOS userspace startup.

Checkpoints 22-26 also passed on hardware: Mach VM bootstrap (22), scheduler
setup (23), initial thread creation (24), execution of the bootstrap thread and
its scheduler services (25), and return from PE_init_iokit before interrupt
unmasking (26). Normal rooted A was restored and verified after every cycle.
The evidence for this stage is `kingkong9-assessment/xnu-bringup/checkpoint-26-avb/`.
IOKit initially panicked in emulation because the minimal tree lacked NVRAM
properties. Supplying the main loader's empty 8 KiB CHRP bank in RAM resolved
this. The tree is 10,136 bytes, within its reserved 16 KiB. This does not access
the phone's persistent NVRAM. Six emulator cases passed before the device test.

Hardware checkpoints 27-29 now prove two polled timer events, two timer IRQ
exceptions through XNU, and two dispatches through `rtclock_intr/timer_intr`.
The measured ICC_CTLR_EL1 is 0x8402: split EOI mode needs DIR after EOIR1.
The driver now handles both split and combined modes. Each bounded test saves
all interrupt-enable banks it touches, masks unrelated firmware sources, clears
its owned timer state and verifies restoration before returning to Android.
The expanded emulator models timer delivery and exception entry; XNU's vector,
handler and exception return execute as guest code. Both EOI modes and missing
timer delivery have explicit tests. CNTV_CTL and CNTV_CVAL MSR need fixture
support because standalone native Unicorn reproductions failed to retain them.

Hardware checkpoints 50-52 reached EARLY_BOOT service initialization, kernel
lockdown/CPU restrictions, and BSD mounting a small RAM root with its root vnode
installed. IDs 30-35 and 40-44 already belong to upstream early startup sites;
the unused checkpoint-30 artifact was superseded and never flashed. Numbers
identify source locations, not a completion percentage or fixed total.
The RAM-root mounting evidence is
`kingkong9-assessment/xnu-bringup/checkpoint-52-avb/`. Normal rooted A, stock
boot B and the shared partition metadata were hash-verified after restoration.
The RAM disk holds a 16,480-byte static Darwin test executable, exposed through
the existing mock filesystem. It is not the 2.47 GB iOS system image, and stage
52 stops before executing it. The emulator delivers a verified translation
fault to XNU's own fault handler, which supplies the page mapping; it never
fabricates guest page tables.

Checkpoint 53 also passed on the phone: the static test program ran in EL0 as
PID 1, opened `/dev/console`, printed `Hello from user space on Darwin!`, and
reached `getpid`. Its getpid checkpoint returns before the test program exits.
This uses the mock filesystem's `/sbin/launchd` path; it does not execute Apple's
launchd. Six emulator cases passed, then the phone returned to Android and
normal rooted A was restored. Full A/B boot hashes and the shared super metadata
prefix matched the saved recovery state. Evidence is in
`kingkong9-assessment/xnu-bringup/checkpoint-53-avb/`.

The emulator verifies and delivers EL0 SVC exceptions and page access-flag faults
to the real guest handlers. Unicorn 2.1.4's PSTATE API does not refresh its cached
EL/MMU flags; a standalone reproduction demonstrates the failure and refreshing
them through the CP_REG API. This workaround exists only in the host fixture.
No guest syscall result or guest page table is fabricated.

The immediate full-iOS blocker is system-image delivery: this MediaTek loader
reads eMMC, while this phone uses UFS. The newer repository's UFS path assumes
Qualcomm UEFI, and its USB RAM-download path locates UEFI USB protocols that this
LK-based phone does not expose to our loader. Neither is a ready MT6789 driver.
The existing 2.47 GB system component cannot be included as-is in the 64 MiB
boot partition. Full iOS system-image delivery, Apple userspace services,
persistent graphics and touch remain unproven. There is no lock-screen ETA.

The MT6789 UFS investigation subsequently reached a native READ(10) submission,
but did not read the GPT successfully. Revision `ufs-reuse-v3` logged OCS=5
(peer communication failure), status=100 and restored=0, then halted before
XNU. Android later booted on fallback B, and the normal rooted A boot image was
restored; A/B boot hashes and the existing shared metadata were verified.
The earlier diagnostic captured UECPA=0x80000010 (LINERESET), with the other
four error registers clear. This does not establish the cause of the command
failure. Twenty-eight native-driver model cases and six complete-image emulator
cases passed; they do not substitute for a successful hardware read.

A 2,481,979,392-byte APFS bundle is prepared and fully read-back-verified on the
PC. An offline read-only `darwin` allocation proposal preserves every existing
Android map; Android liblp accepted the proposed metadata and rejected a
corrupt control. Neither the allocation nor the bundle was installed. The
loader does not yet consume the full bundle. Evidence and the next investigation
are recorded in `kingkong9-assessment/storage-loader/README.md` and `status.json`.

Every checkpoint image must contain a complete 64 MiB partition image with
consistent AVB hash/footer metadata. Short boot images may leave a stale footer
at the end of the partition, pointing into overwritten data. Repacking with a
fresh unsigned hash/footer resolved the initial failure on this unlocked device.
CPU emulation uses real stage-one page-table walks and explicitly configures
non-secure AArch64 lower exception levels. The return stub cleans caches before
disabling translation and handing control to the preserved Android kernel.

`tools/devicetree.py` also recognizes peripherals below explicitly identity-mapped
`simple-bus` nodes with matching 64-bit address/size cells. Translated buses,
missing `ranges`, mismatched cell widths and disabled buses are not imported.
This allows the stock MT6789 `/soc` entries to be inventoried without treating
bus-relative addresses as physical addresses. Driver compatibility remains untested.

The actual stock CUBOT image was also used for a local in-memory repack check;
kernel and ramdisk must compare byte-for-byte. No test output is a release image.

The offline Linux build uses XNU 8796.121.2 and the iPhoneOS 16.5 SDK. This host
does not have `dsymutil`; `kernel/build.sh -j2 -k BUILD_DSYM=0` builds the kernel
without the optional debug-symbol bundle. The upstream `BCM2837` build
configuration does not imply a working MT6789 board configuration.

APFS validation now honors `XNU_SRC` and recognizes `kernel/overlay` in the
current source layout. The formatter's software identifier is bounded to
31 bytes plus a terminating NUL in its 32-byte field. Both `apfsck` and the
kernel APFS reader must pass for an exported filesystem component.

References:

- [CUBOT firmware](https://cubot.net/platform/Support/detail/id/1362/cid/?l=en-es)
- [AOSP boot image headers](https://source.android.com/docs/core/architecture/bootloader/boot-image-header)
- [AOSP vendor boot](https://source.android.com/docs/core/architecture/partitions/vendor-boot-partitions)
- [ARM64 entry protocol](https://www.kernel.org/doc/html/latest/arch/arm64/booting.html)
- [MediaTek porting requirements](porting.md)
