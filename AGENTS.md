# Halo OG contributor and agent rules

Halo OG (`pfista/halo-og`) faithfully reconstructs original Xbox Halo: Combat
Evolved (NTSC) gameplay, presentation, and LAN feel across Mac, iOS, Windows,
Linux, and Android. Community maps are content imports; competitive features
(PB Options) are optional and default off.

## Hard red lines (do not cross without explicit user override)

| Boundary | Never do | Required standard |
| --- | --- | --- |
| **Menus & UI** | Import PC-style menus, server browsers, chat/ballot overlays, or overhead player labels; use OS-native windows for game discovery. | Keep original Xbox menus, fonts, HUD, and scoreboard. New options live inside Xbox-style menus and follow `docs/native-settings.md`. |
| **Visuals & rendering** | Add non-OG visual re-interpretations (modern bloom, per-pixel dynamic shadows, HDR/tonemapping, reversed-Z, first-person legs, third-person passenger cam, raised particle/light caps). | Preserve original Xbox pixels at 480p / Original settings. Every renderer change must preserve native Metal parity and the 260-byte `nv2a_pixel_shader_key` ABI. |
| **Gameplay & rules** | Change stock 30 Hz simulation, movement, physics, weapon damage/spread/pickup rules, timers, or the Halo 1 weapon roster by default (Sentinel Beam is the sole approved community exception, optional). | Original Xbox behavior (quirks included) is the acceptance test. Baseline changes require Xbox discrepancy evidence; everything beyond stock defaults to original. *(Sole standing exception since 0.7: new installs default to native resolution, Upres assets, and Smooth Motion, with Original Xbox picture selectable.)* |
| **Netcode & services** | Track OpenCE protocol versions, online co-op, bots, or upstream directory/broker services. | Halo OG plays with Halo OG. Port upstream netcode fixes only when they improve Halo OG's own protocol; never bump `HALO_PORT_NETWORK_VERSION` on a patch. |
| **Upstream ports** | Merge OpenCE wholesale or drop platform parity (`HALO_RELEASE`, Metal vs GL). | Review diffs one by one, split mixed commits, state each commit's licence era (OpenCE is AGPL from `4b09168e`; Halo OG uses AGPL-3.0-or-later since `29118390a`), and log every decision in `docs/xbox-fidelity.md`. |

## Conditional reading (open only what matches your task)

Keep context small: read only the guide(s) relevant to the work you are doing.

| If you are working on... | Read first |
| --- | --- |
| **Upstream OpenCE / decomp ports or fidelity questions** | [docs/xbox-fidelity.md](docs/xbox-fidelity.md) and [docs/opence-adoption.md](docs/opence-adoption.md) |
| **Building, testing, or validating changes** | [docs/building.md](docs/building.md) (toolchains, targeted test routes, testing/docs policy) |
| **Native Metal renderer or Mac/iOS builds** | [docs/apple-build.md](docs/apple-build.md) and [docs/metal-renderer.md](docs/metal-renderer.md) |
| **Pause, Video, Audio, or Controller menus / settings** | [docs/native-settings.md](docs/native-settings.md) and [docs/high-resolution-hud.md](docs/high-resolution-hud.md) |
| **Community maps, conversion profiles, or map publishing** | [docs/community-maps.md](docs/community-maps.md), [docs/community-map-conversion.md](docs/community-map-conversion.md), [docs/map-publishing.md](docs/map-publishing.md) |
| **Multiplayer, directory, invites, or netcode testing** | [docs/network-interoperability.md](docs/network-interoperability.md), [docs/system-link-directory.md](docs/system-link-directory.md), [docs/netcode-fidelity-testing.md](docs/netcode-fidelity-testing.md) |
| **Tagging, versioning, releases, or announcements** | [docs/releases/README.md](docs/releases/README.md) and [docs/macos-menu-and-releases.md](docs/macos-menu-and-releases.md) |
| **Playtesting or player setup** | [docs/playtesting.md](docs/playtesting.md) |

## Core workflow rules (always apply)

- Keep desktop features working on Windows, Linux and Mac, even when testing on just one.
- **One commit per cohesive fix/feature**, using Conventional Commits
  (`feat:`, `fix:`, `perf:`, `docs:`, `test:`, `refactor:`, `build:`, `ci:`,
  `chore:`) with concrete, standalone player-readable subjects (changelogs use
  subjects directly). Keep unrelated pending work out of the commit.
- **Explicit authorization required** before pushing, merging to `main`,
  creating/pushing tags, dispatching release workflows, publishing releases,
  deploying services, or posting announcements. Never rewrite published history
  without explicit authorization.
- **Local Mac installation default:** After a successful local Mac app build,
  install into `/Applications/Halo OG.app` with `--install` unless instructed
  otherwise, preserving game data, saves, and settings, and verify the
  signature plus `Contents/Resources/BuildInfo.txt`.
- **Honest validation:** Run the smallest relevant checks from
  [docs/building.md](docs/building.md#validation-and-contribution). Report
  skipped tests and untested platforms explicitly; a build or smoke run never
  proves retail Xbox parity.
- **Asset provenance:** Distinguish stock Xbox content, imported community
  content, and conversion changes in comments and conversion profiles; never
  blindly copy one map's HUD sizing or script policy to another.
- **Keep one home per rule:** Update the canonical guide above instead of
  duplicating prose here or creating a new doc per task.
