# Build on Apple Silicon

Start here for both macOS and iPhone. All commands run on an Apple Silicon Mac
from the repository root unless stated otherwise. Both games use native ARM code.
The iPhone uses the Mac's native Metal renderer.

To run Halo OG on Mac without compiling, download the
[macOS DMG](../port/macos/README.md#download). Published testing prereleases have
direct asset links; unpublished CI artifacts require GitHub sign-in and expire.
The DMG bundles the runtime
dependencies; only your own original Xbox game data is needed separately.

## 1. Clone and install public dependencies

```sh
git clone https://github.com/pfista/halo-og.git
cd halo-og
```

Install Xcode Command Line Tools for a Mac-only build, or full Xcode 26 or later
for iPhone. Open Xcode once to accept its license and install the iOS platform
support. For simulator testing, also install an iOS 26+ simulator runtime in
Xcode's Settings → Components. Physical-device builds do not need a simulator.

Using [Homebrew](https://brew.sh/):

```sh
brew install python cmake llvm@22 lld@22 sdl3 ninja
export HALO_MACOS_LLVM_BIN="$(brew --prefix llvm@22)/bin"
export PATH="$(brew --prefix lld@22)/bin:$PATH"

# For iPhone builds; adjust if Xcode is installed elsewhere:
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer

python3 tools/macos_setup.py       # Shared Mac and iPhone toolchain
```

The compiler adapter requires **LLVM 22** (tested with 22.1.8), not Apple clang
or a newer LLVM major. [Homebrew's LLVM 22 formula](https://formulae.brew.sh/formula/llvm@22)
provides that version; LLD is a separate formula. Keep the exports in the shell
used for later builds. Do not put LLVM's entire `bin` directory ahead of the
system compiler: the host builds with Apple's clang, while
`HALO_MACOS_LLVM_BIN` selects the game compiler. Python 3.10+ and CMake 3.28+
are required.

Already have LLVM 22 at `/opt/homebrew/opt/llvm`? Use that keg for
`HALO_MACOS_LLVM_BIN` instead. Setup accepts an ELF-capable `ld.lld` on `PATH`;
if unavailable, installing `uv` enables its local Zig/LLD fallback. Ninja can
come from Homebrew or that fallback environment.

The build uses public dependencies including SDL3 3.4.16 and musl 1.2.5.
Standalone OpenGL reference checks on an Apple Silicon development machine
require `python3 tools/macos_setup.py --gl-reference`. That option adds the
pinned ANGLE test dependency. [Dependency checksums](../port/macos/dependencies.json)

## 2. Supply game data to play

Mac and iPhone native builds use the declarations in
[port/include/xdk](../port/include/xdk/README.md). They do not require the
private Xbox SDK, `xbox/include`, or `cachebeta.exe`. The Mac app can be compiled
and packaged without game data using `python3 tools/macos_build.py --no-data-path`;
first launch then asks for the user's disc image or extracted maps folder.

To play, supply **original Xbox Halo: Combat Evolved maps** extracted from your
retail disc image. These are not included or downloaded by the build scripts.
Supported Xbox version-5 headers are PAL `01.01.14.2342` and USA
`01.10.12.2276`. Use one complete set; do not mix regions or builds. Halo PC,
Custom Edition, Anniversary and MCC maps are not substitutes.

The checkout should look like this:

```text
halo-og/
  assets/
    maps/
      ui.map
      a10.map
      a30.map
      ...                  # all remaining campaign and multiplayer maps
```

To extract an existing XISO, one option is the open-source
[XboxDev/extract-xiso utility](https://github.com/XboxDev/extract-xiso#building).
Build it under the ignored build directory, then copy only the maps into place:

```sh
git clone https://github.com/XboxDev/extract-xiso.git build/tools/extract-xiso
cmake -S build/tools/extract-xiso -B build/tools/extract-xiso/build
cmake --build build/tools/extract-xiso/build
build/tools/extract-xiso/build/extract-xiso \
  -x -d build/game-extracted "/path/to/your/Halo.xiso.iso"
mkdir -p assets
cp -R build/game-extracted/maps assets/
```

Use the actual paths and filename case from your extraction. If you already
have an extracted `maps/` folder, copy it directly; extraction is unnecessary.
Keep the disc image outside the repository. Supply the full set to play the full
campaign. The Mac data importer validates supported map headers when selecting
a disc image or game folder. The older SDK-oriented `macos_preflight.py` check
is not a prerequisite for these native builds.

## 3. Build and play

- [macOS: compile, launch, controls and performance](../port/macos/README.md#build).
  No Apple development account or special entitlement is needed.
- [iPhone: compile, sign and install](../port/ios/README.md#build).
  Use your own paid Apple development team, a unique bundle identifier and a
  phone in Developer Mode. A Personal Team could not provision the required
  Extended Virtual Addressing entitlement in testing.
- [iOS simulator](../port/ios/README.md#simulator): useful for menu and touch
  checks without device signing; it does not establish device performance.

The tested devices are an M5 Mac on macOS 26.5.1 and an iPhone 17 Pro Max on
iOS 26.6.2. The bundled SDL3 is Homebrew's build for the macOS it was installed
on, and packaging makes its requirement the app's minimum version: macOS 27.0
for the builds CI publishes (see "The runner's macOS version sets the DMG's
minimum" below). The iPhone build targets iOS 26+.
Other OS/device combinations have not been exhaustively tested.

## Development workflow

Use the [validation commands below](#validation) for runtime and UI checks.

Use `main` in [pfista/halo-og](https://github.com/pfista/halo-og)
as the working branch. `origin` points to that fork; `upstream` points to
[cybersecurity/halo-ce-universal](https://github.com/cybersecurity/halo-ce-universal).
For a fresh clone, add the upstream remote:

```sh
git remote add upstream https://github.com/cybersecurity/halo-ce-universal.git
git fetch upstream
```

This is an independent fork with an [original-Xbox fidelity policy](xbox-fidelity.md).
Keep the last integrated baseline recorded while staying current with useful core
improvements through selective review. During upstream-update work, inspect every
new commit's actual diff and behavioral effects. Prioritize verified matching-
decompilation progress, performance, stability and platform fixes. Consider netcode
and potential matchmaking improvements individually, with timing and fairness
validation. Preserve original Xbox NTSC gameplay and presentation; high-refresh
rendering can coexist with the original 30 Hz simulation.

Do not merge upstream `main` wholesale. Select or cherry-pick accepted changes and
split mixed commits to exclude unrelated modifications. Renaming/rebranding,
replacement fonts/artwork/HUD, overhead player labels and changes to gameplay rules
are excluded by default unless the user requests them separately. Record each
commit's hash, category, decision, reason, validation and integration status in the
update's review ledger, including rejected, deferred and already-equivalent
changes. Record how far upstream was reviewed separately from how far it was
integrated. See the fidelity policy for the detailed review criteria.

When a contribution is ready, prepare a focused branch against
`upstream/main` and open a pull request into that repository. CI still checks
fork pushes; automatic releases and Discord build notifications run only in
the upstream repository. Our fork also has a separate, explicitly dispatched
[testing prerelease workflow](macos-menu-and-releases.md#manual-testing-prerelease)
that collects successful Mac, Windows, Linux and Android builds from the same
latest-main revision. Its protocol metadata comes from that revision; current
source uses protocol 11. Fork CI disables the existing upstream self-updater.

## Source and build artifacts

`assets/`, `xbox/`, `original/` and `build/` are ignored, along with disc images,
map files, SDK archives, Apple signing material and generated Xcode projects.
Generated game binaries stay under `build/` and must not be committed. The
[macOS DMG workflow](https://github.com/pfista/halo-og/actions/workflows/macos-dmg.yml)
builds a separate downloadable artifact from the committed source and public
dependencies, with no game data or private SDK inputs. It audits the bundle
before packaging and retains the DMG artifact for 14 days (3 for a pull
request's). This CI download is
separate from the Developer ID and Sparkle release process. Manual testing
publication can promote those audited CI outputs to a GitHub prerelease with
tagged direct download links, without personal signing credentials or game data.
The Mac download is `Halo-OG-macos-arm64.dmg` containing `Halo OG.app`.
The bundle identifier remains stable. The app copies prior data from
`~/Library/Application Support/Halo CE Universal/` into the canonical
`~/Library/Application Support/Halo OG/` directory, preserving original files
and any files already present in the new directory.

Device signing settings belong in your local Xcode account and ignored build
directory. Pass your team ID and bundle identifier on the command line; do not
hardcode your team, certificate name, device IDs or provisioning profile into
source files. The checked-in entitlement file contains only a capability flag,
not an identity or secret.

iPhone apps bundle your maps by default. `--no-bundle-maps` leaves them out,
but does not turn a locally built app into an approved redistributable package.
Keep compiled apps, logs and provisioning profiles local. When contributing
source, inspect `git diff --cached --name-only` and `git diff --cached` before
committing; ignore rules cannot prevent an explicit `git add -f`.

## Validation

From an Apple Silicon Mac with the dependencies above, source/runtime checks
use authored fixtures rather than original assets:

```sh
python3 tools/macos_build.py --plugin-only
python3 tools/test_macos_runtime.py --standalone
python3 -m unittest tools.test_input_bindings tools.test_visibility_queries tools.test_geometry_cache tools.test_presentation tools.test_macos_preflight tools.test_macos_benchmark
python3 tools/test_macos_menu.py
python3 tools/test_macos_menu.py --check-ui
```

The UI check requires a WindowServer session. For the iPhone compiler/runtime
path, also run `ios_build.py --plugin-only` and `test_ios_runtime.py` from `tools/`.

These are run by hand, before a change that touches what they cover. CI runs
only the few listed under [What CI does on the Mac](#what-ci-does-on-the-mac).

### What CI does on the Mac

One job, `dmg` in [`macos-dmg.yml`](../.github/workflows/macos-dmg.yml),
builds the Mac app and its DMG. It runs for a pull request that changes
`source/`, `port/`, `tools/` or `configure.py`, so a change that breaks the Mac
build is caught before it merges, and for `main`, whose DMG is the one a
testing release publishes. The DMG is an artifact of every run.

It is a build, not a test suite. The owner pays for the runner by the minute,
and testing is mostly done by playing. The checks it keeps are the ones about
what a player downloads and whether the game runs at all:

| Check | What a failure would mean |
| --- | --- |
| Package rules (`test_macos_native_package`, `test_macos_dmg`, `test_macos_menu.ReleaseBoundary`, `test_community_packages`, `test_macos_content_tools`) | The app or DMG holds something it must not, or is signed in the wrong order |
| `tools/test_macos_release_updates.py` | The app reads the list of releases wrongly and offers no update, or the wrong one |
| `tools/test_macos_runtime.py --standalone` | Code compiled the way the game is does not load or run under the Mac host |
| The audit of the finished DMG, in the workflow | A broken signature, a wrong architecture or a missing update key |

To stay near a minute, the game's compile goes through
[ccache](https://ccache.dev) (`tools/macos_build.py --compiler-launcher
ccache`), and the cache is kept on the runner profile's cache volume with
[Namespace's cache action](https://namespace.so/docs/reference/github-actions/nscloud-cache-action).
A run recompiles only the source files its commit changed. A change to a
header that every file includes recompiles everything, as does a new version
of the compiler.

The iPhone app is not built in CI. Build it on your own Mac
([iPhone guide](../port/ios/README.md#build)). Nothing in CI compiles the
iPhone game image or app, so a change that breaks only the iPhone build shows
when someone next builds it.

### Who can start the Mac jobs

The Mac jobs run on a [Namespace](https://namespace.so) runner, the profile
`namespace-profile-macos`, which is paid for from the owner's Namespace
account. This repository is public, so they are set up to start only for the
owner. Linux, Windows and Android jobs still run on GitHub's own runners, for
everyone.

Two jobs use the Mac runner: `dmg` in `macos-dmg.yml`, and the Mac leg of the
matrix in `community-toolchain.yml`, a workflow that runs only when started by
hand. Each has the same condition, and starts only when all of these hold:

- the repository is `pfista/halo-og`, so a fork's own Actions do not wait for
  a runner they do not have;
- the person who caused the run, and the person who started or re-ran it, is
  the repository's owner;
- for a pull request, its branch is in this repository, not in a fork.

Otherwise `dmg` is skipped, and the matrix job runs without its Mac leg. A
skipped job counts as passed.

The condition lives in the workflow files, and a pull request from a fork can
change those files. What stops that is a repository setting, not the files:
**Settings, Actions, General, Approval for running fork pull request
workflows** is set to **Require approval for all external contributors**. No
workflow runs for a pull request from outside the repository until the owner
approves it. Before approving one, read its changes to `.github/workflows`: a
changed `runs-on` or a removed `if` there is what would reach the Mac runner.

Only the owner has write access today. For anyone later given write access,
the condition skips the Mac jobs on their pushes and manual runs, since they
are not the owner. It does not stop them deliberately: a person who can push a
branch can also push a changed workflow file. Write access is trust with the
runner.

To check the setting:

```sh
gh api repos/pfista/halo-og/actions/permissions/fork-pr-contributor-approval
```

It should print `all_external_contributors`.

### The runner's macOS version sets the DMG's minimum

Published Mac builds require **macOS 27**. The owner chose that on November
30, 2026, when the Mac jobs moved to the Namespace runner, whose image is
macOS 27. Halo OG 0.7.0 and earlier were built on macOS 26 and run there.

The number is not written anywhere in the build. The app's minimum macOS
version is the highest one any of its binaries asks for, and Homebrew's SDL3
asks for the macOS it was built for. Homebrew gives a runner the build for
that runner's own macOS, so the image decides the result:

| Runner image | Homebrew build | DMG requires |
| --- | --- | --- |
| macOS 26 (Tahoe), as GitHub's `macos-26` was | `arm64_tahoe` | macOS 26.0 |
| macOS 27 (Golden Gate), the Namespace profile's | `arm64_golden_gate` | macOS 27.0 |

The same number goes into the update feed, so a player on macOS 26 is not
offered a build that needs macOS 27 and stays on the last one that runs
there. A build for an older macOS needs an SDL3 built for it, chosen with
`HALO_MACOS_SDL_PREFIX`.

Only `main`'s builds carry the public source identity that release discovery
compares, and the DMG job's last step requires it there. A pull request's or
another branch's build has none, and the step checks that it is absent.

Real gameplay, rendering and multiplayer probes require separately supplied
maps, fresh output folders and isolated saves. Use the
[Mac performance guide](../port/macos/README.md#performance-checks),
[multiplayer guide](apple-multiplayer.md#diagnosing-a-disconnect) and
[community-map checks](community-maps.md#validation). Keep generated measurements,
private room invites and game data out of Git. Compilation/fixtures do not
establish physical-device gameplay or reference-Xbox parity.
