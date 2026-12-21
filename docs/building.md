# Building Halo OG

Players can use the [testing packages](../README.md#download) without developer
tools. Native ports use the checked-in [Xbox SDK declarations](../port/include/xdk/README.md);
the private Xbox SDK and original executable are not needed to compile them.
Supply your own original Xbox game data to play. Maps, disc images, signing
identities, provisioning profiles, and built apps are excluded from Git.

```sh
git clone https://github.com/pfista/halo-og.git
cd halo-og
```

## Choose a platform

| Platform | Build instructions |
| --- | --- |
| Apple Silicon Mac | [Apple dependencies](apple-build.md), then [Mac build](../port/macos/README.md#build): `python3 tools/macos_build.py` |
| iPhone development | [Apple dependencies](apple-build.md) and [Xcode/device signing](../port/ios/README.md#build); use your own Apple team and app identifier |
| Windows | Build on Windows or cross-compile on Linux with Clang, the x86 MSVC libraries, and the Windows SDK. [Windows build instructions](../port/windows/README.md#build-the-game) |
| Linux | [Linux tools/build](../port/linux/README.md#requirements) |
| Android | [Android tools/APK](../port/android/README.md#requirements) |

For Windows/Linux, install Python, Ninja, and the platform's compiler/runtime
dependencies, then configure and select the target:

```sh
python configure.py --release --portable
ninja windows   # on Windows, or on Linux after configuring with --windows-cross
# or: ninja linux
```

Android uses `python configure.py`, then `ninja android_apk` with its documented
toolchain. Without an explicit target, Ninja builds the default configured
platform. `tools/ci_build.py` follows the CI platform build; for example,
`python tools/ci_build.py linux release`.

Mac and iPhone render directly through Metal. Both use the pinned
compiler toolchain described in [Apple setup](apple-build.md).

## Build options

Pass these to `configure.py` for the generic native builds:

| Option | Purpose |
| --- | --- |
| No release flag | Debug build; failed assertions stop the game. |
| `--release` | Release build without assertion checks. |
| `--portable` | Avoid host-specific CPU instructions in Windows/Linux packages. Use for distribution. |
| `--lto=thin`, `--lto=off` | Reduce link-time optimization and link time. |
| `--pgo=off` | Disable profile-guided optimization. |
| `--pgo=train` | Record an optimization profile with game data installed. |

Without `--portable`, Windows/Linux builds use the build machine's instructions
(`-march=native`) and may fail on another computer. Apple scripts have their
own options; use `python3 tools/macos_build.py --help` and the Mac guide.

## Optimization profiles

The generic builds use `pgo/halo_linux.profdata` for Linux/Android and
`pgo/halo_windows.profdata` for Windows. These profiles need clang 22 or later;
an older clang does not use them.

To record a replacement profile, preserve any current profile you need, remove
the target profile, run `python configure.py --pgo=train`, then `ninja linux`
or `ninja windows`. With original game data under `assets/`, training visits
the main menu and the opening minute of each campaign level for about fifteen
minutes. This measures optimization workloads; it does not certify fidelity.

## Validation and contribution

Follow [AGENTS.md](../AGENTS.md) and the [Xbox fidelity policy](xbox-fidelity.md).
Keep original presentation/rules as the baseline, preserve the 30 Hz simulation,
and review upstream changes individually. Matching the original build-2342 Xbox
executable is distinct from validating a native ARM/x86 port.

Select existing checks for the changed behavior; these are routes, not a checklist
to run for every edit. From the repository root:

| Change | Example focused check |
| --- | --- |
| Input timing or wire protocol | `python3 -m unittest tools.test_input_delay tools.test_network_v11` |
| A host's checks on what joined games report, or internet play's connections | `python3 -m unittest tools.test_grenade_reports tools.test_banned_join_refusal tools.test_p2p_resume` |
| Settings persistence or player-data migration | `python3 -m unittest tools.test_game_settings.ConfigBooleanPersistenceTests tools.test_save_migration` |
| Download integrity or cache identity | `python3 -m unittest tools.test_download_transport_limits tools.test_cache_file_identity` |
| Release selection, changelog or update notices | `python3 -m unittest tools.test_testing_release tools.test_release_changelog tools.test_release_discovery` |
| Native directory client | `python3 -m unittest tools.test_game_directory tools.test_game_directory_worker` |
| Directory server | In `services/game-directory`, run `npm ci`, then `npm test`; the real lease-expiry case takes about 91 seconds. |
| Forge | Run `python3 -m unittest tools.test_forge_layout tools.test_performance_pause_menu tools.test_performance_network tools.test_game_directory_worker`. With a local Mac build and game data, `python3 tools/macos_forge_smoke.py --output build/forge-check --pictures` exercises the real editor, disk reload, private invite, edit lock and guest copy. Add `--full-budget` to exercise all 128 placements. Use a fresh output directory. |
| Menu text, menu boxes or Upres fonts | `python3 tools/menu_layout_check.py --output build/menu-layout/<new folder>` walks the real menus in a local Mac build and fails on any text that does not fit its box; it saves a picture of each screen. |
| Scope blur or cinematic screen effects | `python3 -m unittest tools.test_screen_effect_scale`. To see one in a local Mac build, `python3 tools/menu_layout_check.py --output build/menu-layout/<new folder> --host bloodgulch --render-height 1080 --steps "wait:24,run:cinematic_screen_effect_start true,run:cinematic_screen_effect_set_convolution 1 1 2 2 0,wait:1.5,shot:blur"` starts a blur from the script console and saves a picture; convolution type 1 is the blur and 2 is the warp a scope uses. For a real scope, host CTF, which starts the player with a pistol: `--game-type ctf --steps "wait:26,press:y,wait:2.5,press:rs,wait:1.2,shot:zoom"`. |
| Two-player online campaign | [Online Co-op checks](online-coop.md#verification) cover the native menu, lobby admission, peer connection and a team wipe. |
| Checkpoint wait or death timers | `python3 -m unittest tools.test_campaign_timers` |
| Upres letter shapes, sizes or spacing | `python3 tools/font_lab.py --output build/font-lab/<new folder>` writes a page comparing the maps' letters with each candidate redraw (NumPy and Pillow). |
| Metal CPU/transport behavior | `PYTHONPATH=tools python3 -m unittest tools.test_metal_guest_transport` |
| Product vision, stock defaults & release-build parity | `python3 -m unittest tools.test_vision_guardrails tools.test_release_build` |

### Testing and documentation standards

- **Targeted tests, not coverage chasing:** Do not add tests automatically for
  routine refactoring, docs, presentation tweaks, or experiments. Add or extend
  a test when requested or to protect a named regression or critical contract
  with an independently established expectation (Xbox evidence, user
  requirement, reproduced bug, or wire/format contract).
- **Prefer real production code:** Exercise production behavior with a negative
  control where practical; avoid repeating the implementation, freezing source
  spelling, or testing only mocks. Preserve intentional ABI, architecture,
  security, and provenance checks — never weaken assertions just to pass.
- **Run the smallest relevant route:** Run targeted checks and compile probes
  for the touched subsystem, stop once they pass, and leave broader regression
  to CI. Report skipped checks and untested platforms honestly; a skip or build
  success never proves retail Xbox parity.
- **Keep docs lean and authoritative:** Update the single canonical guide only
  when behavior, build steps, defaults, or constraints change. Do not create a
  new document per fix; link to code and tests instead of repeating them. Label
  historical evidence with its source/version and remove stale guidance when
  updating its home.

Extracted game data (`assets/`) and Mac build products (`build/macos/`) are
ignored by git and exist only in the main checkout. Tools run from a git
worktree find them there through `tools/primary_checkout.py`; use its `PRIMARY`
instead of naming a checkout directory.

Select individual cases when a module covers unrelated behavior. CI builds every
port and runs only a few of these tests: the ones that guard what machines send
each other, updates, saves and how a release is assembled (the `checks` jobs in
[`build.yml`](../.github/workflows/build.yml), and the Mac job's own,
[listed here](apple-build.md#what-ci-does-on-the-mac)). The rest are run by
hand with the commands above; the service workflow runs for directory changes.
Release preparation and publication require successful Build and macOS DMG runs
from the same source commit. These checks do not authorize publication.

Historical Metal evidence audits (`tools/audit_metal_*.py`) and preview/toolchain
checks (`tools/check_metal_*.py`) are selected explicitly for those investigations.
Keep their source/capture requirements with the [Metal reference guide](metal-reference-comparison.md).
Metal GPU checks require macOS/Metal and remain relevant to renderer changes.
Use the [netcode measurement guide](netcode-fidelity-testing.md) for live timing
comparisons; keep GPU benchmarks and gameplay measurements sequential.

[Community maps](community-maps.md) documents rebuilding source tags into Xbox
v5 NTSC caches. [Release/data instructions](macos-menu-and-releases.md) cover
packaging without bundled game data and managed downloads. Cross-platform gameplay,
physical controllers, campaign coverage, and reference-Xbox comparisons need
explicit runtime evidence beyond successful compilation.
