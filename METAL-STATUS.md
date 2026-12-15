# KingKong 9 Metal development status

This branch is experimental. The interface compositor uses Metal on Mali-G57 through the port's AIR compiler and Panfrost backend. This does not establish full Metal or Metal Performance Shaders compatibility for apps.

The owner confirmed that whole-frame redraw removed movement flicker and that the scoped black status-gradient blend fix removed the opaque white status strip. The blend change preserves the original gradient geometry, colors and alpha; it applies only to normalized black stops using `darkenSourceOver` in the Metal compositor configuration.

The original native framebuffer-fetch probe passed two GPU passes, each with all 1024 channels within one 8-bit unit of the expected value. The software backend failed those same cases. These results cover the tested operations only.

## Current performance experiment

`build_device.py --full-frame --refresh-hz 60 --seconds 180` requests whole-frame redraw and a 60 Hz scheduling target. The default remains 30 Hz. This does not reprogram the panel or guarantee 60 displayed frames per second. Build metadata, actual boot arguments and emulated kernel tunables must agree. Timed return and normal-A restoration are unchanged.

## App-facing compatibility work

Full-range texture views with unchanged pixel format and texture type share the existing allocation and retain their parent. Subresource views, format reinterpretation and nonidentity swizzles still return nil. The implementation follows Metal's requirement that writes through either texture be visible through the other; see [Apple's texture documentation](https://developer.apple.com/documentation/metal/mtltexture).

`tests/metal_api_test.m` is an original native probe, compiled against the port's iOS SDK. It checks ordered buffer copy/fill, texture upload/readback, view alias reporting, two-way storage sharing, parent/nested-view lifetime, unsupported-view rejection, and a render-pass clear through a view. It touches only private test resources, with a 25-second process alarm. All named probes passed on the owner's KingKong 9 in the three-minute V8 trial. The owner reported smoother interaction. Retained display samples ranged from 6 to 20 frames/s under varying interaction; this is not a controlled benchmark or a 60 FPS claim.

V8 also passed 107 host tests and 72 fresh-image checks. Normal Android A was restored and boot B's hash remained unchanged.

## Wallpaper and wake testing

The helper lacked the image required by its existing static-wallpaper fallback. The native `render-ca-wallpaper` tool now renders the original iOS 16 layered wallpaper assets into volatile `/tmp`, with a 25-second timeout, bounded dimensions and rejection of blank output. A SpringBoard notification applies it when ready. This restores a static wallpaper; it does not implement PosterBoard's live wallpaper/customization engine.

The first wallpaper trial displayed correctly, but the owner reported a slowdown after lock/wake. The next version marks the replacement layer opaque and hides the covered poster layers only in the wallpaper window. A scoped layout hook maintains that after wake, calling the original layout method first. It does not hide home-screen icons, clock or status windows.

In the three-minute V10 trial, the owner reported correct display and responsive home-screen swipes after two lock/wake cycles. Both captured layer trees show the old poster layers hidden and the replacement image present. The retained GPU log reports no failed job chains. The final framebuffer shows wallpaper behind the app-switcher cards. This is one handset's short trial, not long-duration stability or a controlled frame-rate benchmark. All 72 fresh-image checks passed for V10 as well. The installer completed at `installed-verified`, restored normal Android A and verified the saved boot B hash unchanged.

Remaining gaps include format/subresource texture views, heap allocation and Metal Performance Shaders integration. SpringBoard's direct Metal-device opt-in is intentionally unchanged: the existing source records an MPS initialization failure on that path. The working window-server compositor is separate. Raising capability flags would not implement these features.

The source also has a pipeline warm-up recipe list that is absent from the tested helper. Enabling and qualifying it remains separate work; it was not changed during the wallpaper comparison.

## Reproducing the configuration

This branch includes the test sources and the [V10 wallpaper startup jobs](xnu-kernel-mtk-helio/userland/rc.jobs.kk9-wallpaper). The private developer image, device captures and Apple shader library are excluded. The public setup launcher still fetches the OpenGL helper. Selecting a longer runtime alone does not activate Metal.

For a locally prepared Metal helper, install the iOS build of `render-ca-wallpaper` at `/hakios/bin/render-ca-wallpaper` and the startup jobs at `/hakios/etc/rc.jobs`. The renderer uses Foundation, QuartzCore, ImageIO and CoreGraphics with ARC. The [builder](BUILDER.md) checks the helper against its pinned hash. The tested V10 helper has SHA-256 `69bab0797992e789bd2b387ae0f9e3068082353b26fcf393dba4380bbf87ffd9`.

Use `--full-frame --refresh-hz 60 --seconds 900` on `build_device.py` for the 15-minute configuration. For a verified installed plan, pass the resulting directory to `boot-ios --build`. Keep USB connected through Android's return so the installer can restore the saved normal boot A and verify boot B.
