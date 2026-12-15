# KingKong 9 Wi-Fi v14 result

This summary separates the device capture from the owner's direct interaction report. It contains no firmware, network names, addresses, credentials, or raw device logs.

## Device observations

- The v14 capture reports `en0_attached=true`, `station_attached=true`, and a registered network service.
- It records 12 scans over 41 channels and 28 networks heard. The capture reports 319 `wifid` reads and 45 writes.
- The owner separately confirmed that, on the phone, they joined a Wi-Fi network and loaded a web page.
- The automated capture did not record that interaction: it has `join_reported=false` and `ip_connectivity_verified=false`. The owner observation and the automated trace are kept distinct.
- Image SHA-256: `14911bfa67fab12cb9adb7d13132e19763ef74b1807cf26609351a3d0e033122`.

## Android recovery

The timed run returned to normal rooted Android A. The saved stock B boot-image hash was verified, the shared `super` partition was unchanged, and no manual recovery was required. Slot B was not separately booted during this v14 run.

## Validation limits

The v14 run reused 101 host cases from v5 and ran one new full-XNU return case; it was not a clean full-suite rerun. The captured record does not independently verify the manual join or page load, and this source-only publication does not include a flashable image or the phone's firmware. Treat Wi-Fi as an experimental feature confirmed in one owner-reported session, not a qualification of reliability across networks or devices.
