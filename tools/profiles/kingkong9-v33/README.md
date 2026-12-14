# V33 builder profile and emulator fixtures

`profile.json` contains the fixed board addresses, hash-pinned XNU segment/symbol map and qualified driver hashes from the recovered gpu-v9 build. The `kk9-static-v2` hardware fingerprint normalizes narrowly identified boot telemetry through `tools/dt_identity.py`, then hashes the canonical live FDT outside `/chosen`, `/memory` and `/reserved-memory`; those excluded sections receive separate identity and memory checks. Runtime installer checks additionally bind all normalized nodes and the FDT reservation table. See [BUILDER.md](../../../BUILDER.md) for the exact normalization limits. No raw device tree or private identity is published.

The public kernel and generated image were tested on the stock-restored development phone on [14 December 2026](../../../evidence/installer-20261214/README.md). Historical `native_fresh_device_tested` and metadata-change `native_tested` fields remain unchanged; the separate dated record describes the later native trial without claiming a second-device test.

GPT identity and storage LBAs are deliberately absent from the base config: the builder calculates them from each target's private backup and allocation. Android return kernel/ramdisk bytes also come from the target backup.

The five register JSON files are a restricted export of historical GIC, UFS, display, GPU power and PMIC measurements. Their source image hashes identify the development evidence. Emulator models use these fixtures to test code paths and cleanup; they do not establish that a second phone has those register states. Runtime loader checks still reject unexpected hardware state.

Changing firmware, kernel/helper hashes, register assumptions or driver hashes requires a new profile and qualification. Passing synthetic or historical replay tests must never be recorded as a fresh-device hardware test.
