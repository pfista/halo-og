# iPhone development build

This port targets iPhone 17 Pro Max, arm64, iOS 26.0 or later. It uses the
same native Metal renderer as the Mac. New installs render at the full
landscape drawable resolution with a 60 FPS limit.
The startup log identifies the active GPU with `Native Metal guest command interface`.

## Build

First complete [Apple build setup](../../docs/apple-build.md), including full
Xcode 26+, CMake and your local game maps. For an iPhone-only setup, run
`python3 tools/macos_setup.py --ios`.
You do not need to build the Mac app or the simulator first.
`DEVELOPER_DIR` defaults to `/Applications/Xcode.app/Contents/Developer`;
the build does not change the system's selected developer directory.

Sign into Xcode → Settings → Accounts with your own Apple account. Connect and
unlock the iPhone, trust the Mac, and enable Developer Mode in Settings →
Privacy & Security (restart and confirm when prompted).

The default app and IPA omit Extended Virtual Addressing. An iPhone 18 Pro
Max running iOS 27.3 reserved the 2.25 GiB arena and loaded Beaver Creek
without this entitlement. Both paid team and free Personal Team development
signing worked on this phone. Older devices still need verification.

For a signed development build only, add `--extended-virtual-addressing`
to the device command below to use [Halo.entitlements](Halo.entitlements).
This requires a team that can provision the capability.

Find your own Team ID in your Apple developer membership, and choose a unique
reverse-DNS app identifier. Replace both example values below:

```sh
python3 tools/ios_build.py --platform device --sign \
  --team YOUR_TEAM_ID --bundle-id com.yourname.halo
```

This compiles the game, builds SDL and the native host, packages the maps, and
asks Xcode to provision/sign with your local account. No signing identity is
provided by this repository. Outputs:

- `build/ios/device/Release-iphoneos/Halo.app`
- `build/ios/device/HaloIOS.xcodeproj` (select the **Halo** scheme)

Omit `--sign` and `--team` for an unsigned compile check. Pass `--ipa` (and
optionally `--ipa-output PATH`) to package a data-free, ad-hoc-signed
`Halo-OG-ios-arm64.ipa` for sideloading. It omits the Team ID, provisioning
profile and Extended Virtual Addressing. To use the
Xcode UI, open the generated project, choose your team under Signing &
Capabilities, select your connected iPhone, and run **Halo**. Use Release
configuration for performance testing. Rerunning the build script regenerates
the project from source, so pass your team and bundle ID on subsequent signed
command-line builds.

`--host-only` reuses the compiled game image for signing/UI-only changes. Omit it
when game sources, compiler code or generated bridges change. `--platform both`
builds the simulator and device hosts from the same engine image.

## Sign an IPA with Xcode

On a Mac, you can use a free Personal Team and sign in only through Xcode.
This uses the prebuilt game. You can skip the compiler and game build above.
Install Xcode with iOS support and [XcodeGen](https://github.com/yonaskolb/XcodeGen)
(`brew install xcodegen`). Save the matching Halo OG IPA in Downloads.
Run this from the repository root to create a fresh project.

```sh
(
set -e
mkdir -p build/ios
kit=$(mktemp -d "$PWD/build/ios/PersonalTeam.XXXXXX")
cp port/ios/personal-team.yml "$kit/project.yml"
unzip -q "$HOME/Downloads/Halo-OG-ios-arm64.ipa" 'Payload/Halo.app/*' -x '*/_CodeSignature/*' '*/PkgInfo' -d "$kit"
mv "$kit/Payload/Halo.app" "$kit/Game"
plutil -replace CFBundleIdentifier -string '$(PRODUCT_BUNDLE_IDENTIFIER)' "$kit/Game/Info.plist"
plutil -remove UIDeviceFamily "$kit/Game/Info.plist"
(cd "$kit" && xcodegen generate)
open "$kit/Halo OG.xcodeproj"
)
```

1. Sign in under **Xcode → Settings → Apple Accounts**. Connect and unlock
   your iPhone and tap **Trust** if asked.
2. Select the blue **Halo OG** project, then **Targets → Halo OG → Signing
   & Capabilities**. Choose your Personal Team and keep automatic signing on.
3. Choose your iPhone in the toolbar and press **⌘R**. Follow the
   [Developer Mode and trust instructions](../../docs/setup-ios.md#1-install-halo-og)
   if needed. Open Halo OG and [copy the disc image](../../docs/setup-ios.md#2-copy-the-disc-image).
4. Keep the generated folder. To refresh a free profile after seven days,
   open the same project and press **⌘R** again with the same team.
   Leave the app installed to preserve maps and saves.

The project stages the executable in a build script before Xcode signs it.
Copying the executable as a resource can replace the signed copy on repeat runs.

## Install on a phone

With `DEVELOPER_DIR` set as in the setup guide:

```sh
xcrun devicectl list devices
xcrun devicectl device install app \
  --device DEVICE_ID build/ios/device/Release-iphoneos/Halo.app
xcrun devicectl device process launch \
  --device DEVICE_ID com.yourname.halo
```

Replace `DEVICE_ID` with your phone's identifier and use the bundle ID passed
at build time. Alternatively, use Xcode's Run button. The default bundle ID is
`local.halo.og.ios`; choose your own for device provisioning to avoid
registration conflicts.

The default local build includes `assets/maps` (roughly 1.8 GB). Use
`--no-bundle-maps` to test [first-launch import from Files](../../docs/setup-ios.md#3-import-and-play).
The app prefers existing `Documents/GameData/maps` over bundled maps.
Saves, `config.toml` and `halo.log` are in `Library/Application Support/Halo`
inside the app container. Do not publish the app bundle or local signing logs.

For multiplayer on a physical phone, see [Mac and iPhone System Link](../../docs/apple-multiplayer.md).

## Invite links

The app registers `halo-og://join/...` invite links. Opening one starts Halo OG
or delivers it to the running game. SDL's UIKit scene delegate retains links
during startup and sends later links through the same native event bridge; the
complete invite is written atomically to this app's save folder for the game's
next network poll. Internet play must be enabled in `config.toml`.

The app does not register the inherited `halo://` scheme. The iPhone never
reads or writes the clipboard: iOS asks permission for every paste, and a
hosting phone's own invite would be joined again at its next launch. A phone
finds games in the [System Link directory](../../docs/system-link-directory.md)
or opens a `halo-og://` link.
iOS does not use the desktop Discord RPC integration.

The default development bundle identifier is now `local.halo.og.ios`. Continue
passing an existing signed build's `--bundle-id` when updating that app to retain
its container and saved data; a different identifier installs a separate app.

## Simulator

No device development team is needed:

```sh
python3 tools/ios_build.py --platform simulator
xcrun simctl list devices available
```

Choose an installed iPhone simulator's UUID, then:

```sh
xcrun simctl boot SIMULATOR_ID   # skip if already booted
open -a Simulator
xcrun simctl bootstatus SIMULATOR_ID -b
xcrun simctl install SIMULATOR_ID build/ios/simulator/Release-iphonesimulator/Halo.app
SIMCTL_CHILD_HALO_TOUCH_CONTROLS=1 xcrun simctl launch \
  SIMULATOR_ID local.halo.og.ios
```

Use your selected `--bundle-id` in the launch command if you overrode the default.
Simulator performance does not predict phone performance.

## Controls

Touch input uses two sticks plus A/B/X/Y, triggers, crouch, zoom, flashlight,
grenade type, Back and Pause. These feed the existing Xbox controller mapping.
The layout is an initial playable implementation; sensitivity and ergonomics
still need testing on the phone. Physical controllers use SDL's GameController
backend, and touch controls hide when a system controller is present. Physical
gamepad gameplay has not yet been validated on the iPhone.

To check touch input on a phone, disconnect any physical gamepad. Hold Move
while dragging Look and tapping Fire. Release and immediately press Look
again. Repeat with the sticks reversed. Only the released stick should
center. A stationary finger should keep moving or aiming. Hold Move while
rapidly tapping X, X, Y, A and B. Lift both fingers, check that the stick
centers and the buttons release, then move again without switching apps.
Background the app during a drag and verify all controls are neutral on return.

The game runs on a dedicated thread so UIKit can deliver touches on its
normal main event loop. SDL window and event operations stay on the main
thread. The overlay checks all fingers for releases, including when another
finger moves. The app logs controller changes and recovered releases to
`halo.log`. With `HALO_PERF_LOG=1`, five-second summaries show touch counts,
held controls, window focus and the virtual pad's stick positions.
`max-delay-ms` measures the longest delay from a touch event's timestamp to
its callback in that interval. If no callbacks arrive, it stays at zero.
Run `python3 -m unittest tools.test_ios_controls` on macOS to exercise the
handlers with simulated touches.

For simulator touch testing, launch with `SIMCTL_CHILD_HALO_TOUCH_CONTROLS=1`
before `xcrun simctl launch`; the simulator may advertise a system gamepad.
`HALO_TOUCH_CONTROLS=0` hides the overlay. The Mac window uses neither setting.

## Frame rate

New installs use Native resolution, Smooth Motion, a 60 FPS limit and
asynchronous Metal submission. The CPU prepares work while the GPU finishes
earlier commands, with at most two pending presentations. At the 60 FPS
setting, Metal holds the preceding drawable for at least 1/60 second.
The CPU frame limiter still bounds submissions. Saved settings take priority.

The app opts into ProMotion and SDL requests the display's maximum refresh
rate. On ProMotion iPhones it can request 120 Hz. UIKit schedules Metal
presentation at the available rate. `display.interpolation` in `config.toml`
(on by default since 0.7) interpolates rendering between the original 30 Hz
game ticks; set it to `false` for the original 30 frames a second.

**Game Settings → Video** has **FPS Limit** (Uncapped, 30, 60 or 120),
**Resolution** and **Direct Camera**; see [Video settings](../../docs/native-settings.md#video).
For a 60 Hz display request instead, set `HALO_IOS_REFRESH_RATE=60`
in the Xcode scheme's environment or pass it through `devicectl`:

```sh
xcrun devicectl device process launch --terminate-existing --device DEVICE_ID \
  --environment-variables '{"HALO_IOS_REFRESH_RATE":"60"}' com.yourname.halo
```

Omit the variable (or set it to `120`) to request the display's maximum again.
This is a refresh-rate preference, not a guarantee of sustained 120 FPS: iOS can
reduce the rate for Low Power Mode, the Accessibility → Motion → Limit Frame
Rate setting, or thermal conditions. See Apple's
[ProMotion guidance](https://developer.apple.com/documentation/quartzcore/optimizing-iphone-and-ipad-apps-to-support-promotion-displays).

For device measurements, set `HALO_PERF_LOG=1` at launch. For example,
with the app closed, run:

```sh
DEVICECTL_CHILD_HALO_PERF_LOG=1 xcrun devicectl device process launch --device DEVICE_ID com.yourname.halo
```

This writes per-frame
timings to `Library/Application Support/Halo/frames.csv` in the app container.
Each profiled launch overwrites that file. The native renderer uses the Metal
drawable's presentation timestamp. The interval between successive presentations
is about 8.33 ms at 120 FPS or 16.67 ms at 60 FPS. Profiling is off on ordinary
launches. The simulator does not expose drawable presentation timestamps.

To isolate a pickup from camera movement, launch a solo test with the
following options. Use an installed map with an overshield. This moves the
map's own pickup into reach 12 seconds into play. Check for the tick 360
marker in `halo.log` and verify the player's shield rises above 1.00 before
interpreting the frame intervals. A normal launch clears the test options.

```sh
DEVICECTL_CHILD_HALO_PERF_LOG=1 DEVICECTL_CHILD_HALO_NET_ONLINE=0 \
DEVICECTL_CHILD_HALO_NET_BROADCAST=127.0.0.1 \
DEVICECTL_CHILD_HALO_NETWORK_TEST=host:worthy DEVICECTL_CHILD_HALO_NETWORK_TEST_START=2 \
DEVICECTL_CHILD_HALO_NETWORK_TEST_PICKUP=12 DEVICECTL_CHILD_HALO_NETWORK_TEST_PICKUP_WEAPON=overshield \
xcrun devicectl device process launch --device DEVICE_ID com.yourname.halo
```

For a weapon pickup test on Worthy, replace `overshield` with `sniper` and
add `DEVICECTL_CHILD_HALO_TEST_INPUT=press:21=rs,24=rs,26=rs,29=y,31=y,33=rs`
before `xcrun`. The test gives camouflage three seconds before moving the
player to the rifle, holds the action button to swap, then uses the default
zoom and weapon buttons. Check the inventory in the tick log before using
the measurements. `DEVICECTL_CHILD_HALO_GPU_STATS=1` adds per-frame texture
and shader timings to `halo.log`. Use it only for short diagnostic runs.

## Runtime design

The game retains 32-bit pointers and structure layouts. Its ARM instructions
are embedded into the app's signed Mach-O `__TEXT,__halo` section at build time.
The ELF is an intermediate build artifact, not runtime-loaded executable code.
No JIT, writable executable mapping or runtime instruction patching is used.

The LLVM adapter materializes original game addresses and translates data
accesses into a separate non-executable arena. iOS chooses a free 4 GiB-aligned
base on each launch. Every game thread has its stack inside the arena, so the
compiler can recover the base from the upper bits of the stack pointer. The
host reserves 2.25 GiB of virtual space and commits memory as used.
Indirect calls add an immutable code-image delta.
Native callbacks use the same translation. Thread-local control blocks are
lowered before rebasing. iOS has a distinct ABI version to prevent mixing its
image with the Mac or Android loaders.

## Verification

```sh
python3 -m unittest tools.test_mobile_invites
python3 tools/ios_invite_smoke.py
python3 tools/test_ios_runtime.py
python3 tools/ios_mac_runtime_check.py
HALO_DATA_ROOT="$PWD/assets" HALO_GPU_STATS=1 HALO_EXIT_AFTER=8 \
  build/ios/mac-runtime-check/halo
```

The invite smoke creates and removes a separate simulator. It uses SDL's UIKit
delegate, the production native invite/event bridge and the iOS bundle template
to check cold and warm URL opens with complete 79-byte links. It requires the
existing simulator SDL build and an installed simulator runtime. It neither
installs on a phone nor joins a network game.
Show the **Halo OG URI probe** device in Simulator or Xcode's Device Hub, then
tap **Open** when iOS asks **Open in Halo OG?** for either URI.

The standalone signed-image test covers globals, indirect calls, stack pointers,
unaligned accesses, atomics, varargs and Xbox memory addresses. On a Mac with a
Metal device, it also clears a texture and reads the pixel back through the
shipping iOS Metal imports at two different guest memory bases. The Mac diagnostic
host exercises the complete iPhone engine layout independently of UIKit and
device signing. It is not an iPhone performance benchmark.

The following measurements used the earlier ANGLE renderer. On September 27,
2026, the 45-second Mac diagnostic campaign with repeated
explosions exited successfully: median frame time 16.66 ms, p95 17.11 ms,
maximum measured footprint 465 MB. Mac allocator and audio regression probes
also passed. The iPhone simulator rendered the menu at 2868×1320 with Metal and
displayed touch controls. A development build on iPhone 17 Pro Max with
iOS 26.6.2 confirmed the signed engine, 2868×1320 Metal drawable and A19 Pro GPU.
Campaign gameplay, movement/aiming, touch controls and audio were tested on the
phone.

ProMotion validation on the same phone measured the following buffer-swap
intervals with optional frame logging enabled:

| Session | Duration | Average FPS | Median frame | p95 frame |
| --- | ---: | ---: | ---: | ---: |
| 60 Hz override, main menu | 15 s | 59.99 | 16.66 ms | 16.82 ms |
| 120 Hz target, campaign play | 179 s | 119.42 | 8.33 ms | 8.61 ms |

The campaign capture included 21,368 frames, a 9.65 ms p99, an isolated
114.97 ms maximum frame, and a 455 MiB peak physical footprint. A separate
1.70-second sequence of 205 Metal drawable presentation callbacks in Instruments
averaged 119.97 FPS; the trace reported a nominal thermal state. Movement,
aiming, firing and audio were confirmed on the device. The menu and campaign
rows cover different workloads; these short checks do not establish a sustained
120 FPS minimum across every level or long thermal sessions.

Bink movies remain unsupported, as in the Mac port. Multiplayer, sustained
thermal behavior, background/resume behavior and the full campaign require
separate device testing before treating this as a finished iPhone release.
