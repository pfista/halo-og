# Adopting OpenCE work in Halo OG

Halo OG stays its own build and takes OpenCE's engine work in ordered batches.
The native Metal renderer, the original menus and Halo OG's own network
protocol stay as they are. This page records what was decided after the
November 23, 2026 player meeting, the rules for taking a change, and where
each batch stands. Per-commit decisions are in
[the fidelity policy](xbox-fidelity.md#november-24-adoption-for-07).

## Decisions

| Question | Decision (November 24, 2026) |
| --- | --- |
| Patch releases | 0.7.1 continues the adoption (November 26). A patch must play with 0.7.0, so it takes only changes that leave what machines send and the simulation alone: picture, sound, HUD, menus, local input, crash and bounds fixes. Anything else waits for 0.8. |
| Re-fork from OpenCE or pull selectively | Pull selectively and be more permissive about what is pulled. No online co-op, no OpenCE netcode or services, no PC menus. |
| Release | These changes are Halo OG 0.7. 0.7 builds play with 0.7 builds. |
| Picture defaults | A new installation uses the display's resolution, Upres assets and Smooth Motion. The original Xbox picture stays selectable. |
| Player cap | A host admits 32 players. |
| MCC maps | Fix Halo OG's own converter so converted maps are correct, then add self-service import. OpenCE's runtime loader is not ported. |
| Licence | Adopted AGPL-3.0-or-later on December 1, 2026 (`29118390a`) after taking the wanted CC0-era commits in 0.7.1. |
| Non-original weapons | The Sentinel Beam is the only exception to "Halo 1 weapons only". |

## Rules for taking a change

An OpenCE engine improvement is a candidate by default when it passes all four
tests. Review each change on its own and never merge wholesale.

1. **Stock behavior is unchanged**, or the change is an option that defaults to
   the original. A fix to an original Xbox quirk is a change to stock behavior.
2. **It needs none of OpenCE's protocol, co-op, online services or PC menus.**
3. **It works on Metal**, or its Metal half ships in the same pull request.
4. **Its licence era is stated.** OpenCE is CC0 up to commit `4b09168e`
   (October 19, 2026) and AGPL-3.0-or-later from it. Check with
   `git merge-base --is-ancestor <commit> 4b09168e && echo CC0 || echo AGPL`.
   Halo OG has used AGPL-3.0-or-later since `29118390a` (December 1, 2026);
   recording each adopted commit's licence era remains required for provenance.

OpenCE changes no file under `port/macos` or `port/ios`, so it cannot overwrite
the Metal renderer. The exposure is narrower:

- Five shared files that both projects rewrote: `nv2a_psh.c`, `nv2a_vsh.c`,
  `xbox_textures.c`, `xgpu.h` and `hud_hires.c`. Merge these by hand.
- A change to `d3d8_gl.c` reaches Windows, Linux and Android only. Mac and
  iPhone need the same behavior written in `d3d8_metal.c`.
- Metal stops the game on render state it does not recognise, so a renderer
  change needs a live Metal run, not only a build.

`d3d8_gl.c` is not compiled by the Mac build. To compile it on a Mac, configure
the guest-only OpenGL build and build its object, then configure for Mac again:

```sh
python3 configure.py --android-guest-only --pgo off \
  --android-guest-llvm-bin build/macos/toolchain/bin \
  --android-guest-gl-include <checkout with tools/macos_setup.py --gl-reference>/build/macos/toolchain/gl
ninja build/android/guest/obj/port/linux/src/d3d8_gl.o
python3 configure.py --macos --android-guest-llvm-bin build/macos/toolchain/bin --pgo off
```

## Licence

Halo OG now uses AGPL-3.0-or-later. The following transition notes describe the CC0 releases. Everything adopted for 0.7 so far comes from OpenCE's CC0-era
commits or is new work. OpenCE's MCC map support, dedicated servers, measured
Xbox audio and most of its later fixes are AGPL.

Moving Halo OG to AGPL-3.0-or-later is compatible with being open source. What
it changes:

- Every build that contains AGPL code is distributed under the AGPL, with
  OpenCE's copyright and licence notices kept and the exact source of each
  release available. The public repository and release tags already do that.
- Everyone who forks or redistributes Halo OG must publish their changes under
  the AGPL too. Someone who runs a modified build as a network service, such
  as a dedicated server, must offer its source to the players who connect.
- It is one-way. AGPL code cannot later be offered as CC0, and contributions
  made after the change arrive under the AGPL.
- The App Store's terms have historically conflicted with GPL-family licences,
  and only OpenCE's authors can grant an exception for their code. iPhone
  builds are sideloaded today, so nothing changes now. An App Store or
  TestFlight release would need that permission first.
- Bundled libraries (SDL3, Sparkle, mbedTLS, miniupnpc, KCP, tomlc17, stb,
  musl) have licences compatible with the AGPL. Game data is never distributed.

Halo OG 0.5.2 and later already contain adaptations of a few AGPL-era fixes
(split-screen fog, looping sounds, lens flares, turning in midair). The licence
change settles those too. This is a description of the history and of the
licences, not legal advice.

When the change is made, make it one commit: replace `LICENSE.md`, add the
notices, and update the README. AGPL-era ports land only after it.

### Before the change: OpenCE's CC0-era commits

The owner approved the move to AGPL on November 27, 2026, on one condition:
everything wanted from before OpenCE's own licence change goes in first, while
Halo OG is still CC0. The licence commit follows that, and AGPL-era code
follows the licence commit.

OpenCE has 543 commits between the fork point (`c55e4e2b`, October 2) and its
licence change (`4b09168e`, October 19). Where they stand in Halo OG 0.7.1,
the last version before the licence change, checked commit by commit against
Halo OG's history, documents and tree:

| Commits | Standing |
| --- | --- |
| 121 | In Halo OG: the same patch, or adopted in a commit that names it |
| 115 | Read and decided in these documents: taken in another form, covered by Halo OG's own work, not applicable, or declined with a reason |
| 228 | Out by the rules above: co-op, PC menus, Custom Edition maps, Android touch, OpenCE's online services, the web build, the MCC loader, new modes |
| 24 | Looked at for 0.7.1 and not wanted or not applicable |
| 32 | Never read one by one, because their subject alone places them: protocol version bumps, OpenCE's CI and documents, its voice and chat HUD, its profiling build and crash reporting |
| 23 | Wanted or possibly wanted, and not in. Listed below. None has to land before the licence change. |

No commit is now judged from its subject alone unless the subject is all it
needs. [Xbox fidelity](xbox-fidelity.md) has every commit that was read, with
what was done and why.

Done between November 27 and 30:

- The eighteen commits flagged for a real look, the three OpenGL correctness
  fixes, two of the seven OpenGL speed-ups, the audio mixer with reverb and
  wall muffling as options that default to off, OpenCE's test harness with
  its mixer and sound tests, and a second pass over the 72 commits that had
  only been judged from their subject.
- The fuller Upres HUD: thirteen exact reticles, the sniper rifle's reticle
  and zoom labels, redrawn buttons in prompts and menus, smoothly enlarged
  labels, and Asset Quality applied without a relaunch. The owner chose each
  visual question from a sheet. Five commits of button styles were ruled out
  by those choices.
- The other five OpenGL speed-ups, which change how OpenGL state is kept, and
  the five Android and OpenGL ES changes, with the texture binding fix they
  are built on (`61623e68d`). None has been run on Windows, Linux or Android:
  the owner chose to take them on fixtures and compile checks and let players
  on those platforms report.
- The host's check on grenade damage reports, internet play after a suspend,
  and a banned machine's message. Two Macs played six grenade matches against
  each other with nothing refused for want of a grenade.

Declined by the owner on November 30: SteamOS's trace markers, fullscreen
under gamescope, plain file names from a disc image and write tracking under
an Android emulator (`db44dba83`, `7809af086`, `20861c06d`, `d2256722c`,
`98a791a7d`). Mac and Windows come first, then iPhone and Linux, and none of
these helps them. The first four were built and are kept on the branch
`t3/opence-platform-fixes`.

Selected after 0.7.1: remote vehicle light state (CC0, `767a4edb0`).

Not in, all CC0:

- A health bar fix that reads segment thresholds from a texture channel of
  their own (`c40d7b22f`, `a56488379`, `be69b5abc`, `ebe691792`). Halo OG's
  Upres health bar lights the right segments; what the fix would remove is a
  faint speck beside the bar at some values, at the price of new shader text
  on both renderers.
- Twelve changes to simulation or to what machines send, which wait for 0.8
  (`08d91f82f`, `1860a9481`, `a2166da35`, `fd7f2d30b`, `102e09343`,
  `8b5671b16`, `70a28f42e`, `f90a8f3bf`, `cdfb64e83`, `3f6c0c37a`,
  `4d35b9cb1`, `9d8e471f7`).
- Map hardening (`c3657ae91`, `d7efd3934`) and the field of view setting
  (`cc41b768b`, `b1a71709e`), which have their own batches. The guard on nested
  shader layers from `d7efd3934` is in; see
  [community map rendering](xbox-fidelity.md#community-map-rendering).
- Voice chat (`f97b33391`), which needs OpenCE's online services, and a menu
  screen for the resampler (`5a1b8a409`), which is a PC menu. The resampler
  itself is in, as the setting `audio.resampler`.
- Online co-op, if the owner reverses the decision above. Its core is CC0
  (`8194c5a00` and 26 follow-ups, about 4,700 lines as new files and 3,200
  merged by hand). OpenCE made 39 further co-op fixes after its licence
  change, about half of them to faults already present in the CC0 snapshot.
  Taken after Halo OG's licence change, the core and those fixes can come
  together. The study is kept with the plan's research notes.

CC0 code stays CC0 whenever it is taken. What the order decides is how
complete Halo OG's last CC0 version is, not what can be had later.

#### What 0.7.1 took, by licence era

Halo OG 0.7.1 is CC0. `LICENSE.md` has not changed, and no licence commit has
been made. Checked on November 30: every OpenCE commit that a Halo OG commit
since 0.7.0 names, tested with the command in rule 4.

- 102 are from before OpenCE's licence change. Their code is what was taken.
- Seventeen fixes follow what a later OpenCE commit does. Each was written
  for Halo OG from a description of the behaviour, without OpenCE's code, and
  its commit message says "Written for Halo OG after the behaviour of".
- One extends an adaptation Halo OG already had. Android's lens flare slots
  (`09709c811`) carry to OpenGL ES the fix Windows and Linux have had since
  0.6.0 (`42256112`), one of the earlier adaptations named under
  [Licence](#licence). OpenCE's two commits for it (`6f1a31d6`, `cdd43c65`)
  are from November, after its licence change. The message of `09709c811`
  calls them CC0-era, which is wrong; a merged commit's message is not
  rewritten, so it is corrected here.

## Batches

### 1. Small fixes

Done for 0.7: eleven CC0-era fixes, listed in
[the fidelity policy](xbox-fidelity.md#november-24-adoption-for-07).

Still open:

| Item | Source | Why it waits |
| --- | --- | --- |
| Bounds checks on network and map input | `761210d4`, `76addf66`, `54abd344` (CC0) | Large, with 26 files to merge by hand. Do it with the map import, which is what exposes the game to untrusted maps. |
| Pregame keep-alive width, held buttons after an input stall, a name ending in `\|`, Running Riot at zero kills, Team Oddball setup | `904fbbfc`, `9ed134a5`, `2dea8f6c`, `2223f945`, `8453be8d` (AGPL) | After the licence change. |

### 2. MCC maps

The converter already accepts MCC maps, and it is where the original weapons
and the Xbox HUD are installed. A review of OpenCE's runtime fix-ups against
the converter found these gaps. The first group affects every MCC-sourced map,
including the published Digsite maps; the second affects weapons a map keeps
that are not Halo 1 originals.

| # | Defect in converted maps | Converter change |
| --- | --- | --- |
| 1 | Radar blips sit at half their distance: the converter halves `motion_sensor_scale` (32 to 16), but the Xbox value and the MCC value are both 32 | Stop treating it as a 960-line pixel value in `normalize_mcc_hud.cpp` |
| 2 | The indicator over a teammate is twice the Xbox size (128x64 against 64x32) | Install the Xbox `hud_multiplayer` bitmap, as `hud_digits.py` does for digits |
| 3 | Button prompt icons shift one to three pixels: the MCC tag already holds the Xbox offsets and the converter halves them | Leave offsets that equal the Xbox value |
| 4 | A texture or sound is replaced or dropped when the 22 MiB texture cache or 4 MiB sound cache fills | Done in the engine: converted maps load with 64 MiB and 8 MiB, and the largest textures give up detail before the cache is full |
| 5 | Player armour and kept custom weapons shine and colour wrongly: their multipurpose maps are in Gearbox channel order (15 shaders in converted Chillout) | New bitmap stage that reorders the channels and sets the Xbox-order flag |
| 6 | A kept custom weapon's meter fills wrongly: HUD meter channels are in Gearbox order | Exchange colour and alpha in the meter bitmap in `normalize_mcc_hud.cpp` |
| 7 | Scope masks of kept custom zoom weapons are the wrong size | Treat `screen_effect` masks as fixed-size consumers |
| 8 | A tick at the loop point of kept looping sounds: sounds are padded with silence | Pad with the last sample in `convert_audio.cpp` |

Weapons the profile replaces with Halo 1 originals use Xbox tags, so their own
models, effects, sounds and HUD are not converted. Items 1 to 4 are what still
reaches them. Some MCC behavior needs the engine and cannot be converted:
first-person particle streams, camera-relative projectile origins, 3D damage
acceleration, and models above 42 nodes. The converter should report these.

Each converter change needs a profile version bump, a rebuilt helper, a
reconversion of the published maps and an in-game check before republishing.

Then, in order:

1. Convert 10 to 20 popular Workshop multiplayer maps and tally what stops each.
2. Teach the converter the Workshop folder layout and MCC's shared resource maps.
3. Add **Import MCC Map…** to the Mac app, running the bundled converter.
4. Add a map hash to the join handshake so imported maps can be played together.

Campaign, Firefight and UI maps stay out of scope: the profile omits scripts.

### 3. Menus

Done for 0.7: horizontal and vertical look sensitivity in Game Settings, from
the main menu and from Pause. Done for 0.7.1: a saved profile's
controls apply at once to the player using it (`ee1e169f9`), a deleted
profile's name can be used again (`412c5224e`), and text ending in a bar ends
where it should (`2dea8f6c7`, written for Halo OG). A menu walk, `tools/menu_layout_check.py`, now
fails on any text that does not fit its box; it covers the multiplayer and
Game Settings screens from the main menu and the one-player Pause pages of a
hosted game, and found the locked game type dialog and one Game Settings
description. Split-screen Pause is not in it: it presses one controller.

Done since (November 24, 2026): one Pause panel. The walk had shown the Pause
list mixing two font sizes because "PERFORMANCE OPTIONS" did not fit the
202-pixel button, Video's rows packed at a 20-pixel pitch and touching the
selection box, empty bands above the legend, two Performance Options rows
without spaces around their arrows, and titles in two sizes. Now every native
Pause page takes its row size, font, spacing and frame from one table
(`native_pause_styles`); [native settings](native-settings.md) describes the
layout. One player gets a panel 82 pixels wider with every row in the large
font at the original 27-pixel pitch. Split screen keeps a smaller panel with
one font on each page. A setting shows its name at the left of its row and
its value at the right. The frame and the selection box are drawn in pieces, so
they can be any size without stretching their corners. The walk now covers the
split-screen layouts too (`--tour pause-2p`, `--tour pause-4p`), by showing
player one's Pause in a half or a quarter of the screen. It also fails on rows
of a list whose boxes overlap: Video's packed rows had passed because each
text fitted its own box.

Still open:

- The menu kit covers Pause only. The main menu's Game Settings and the
  gametype editor still clone stock widgets with numbers typed into each page.
- Campaign's Pause list is still the authored one with **Game Settings** added
  as a fifth row at a 24-pixel pitch, so its 27-pixel rows overlap by three
  lines. The overlap check reports it when that menu is open; the walk has no
  campaign tour yet. Giving it the kit's rows means resizing the authored frame
  and the mission objectives panel beside it.
- The overflow rule, more options means a sub-page, is enforced for Pause
  (eight rows a page). The main menu pages have no such limit yet.
- One **Advanced** level under Game Settings and under the gametype editor,
  with a single **Reset to Original**.
- Upres text has been drawn in fonts rebuilt from the maps' own letters
  (`tools/og_font.py`) since 0.7.0. A letter-by-letter review is still owed:
  a few characters are rough.
- A linear look response curve as an option beside the Xbox curve.

### 4. Picture and sound

Done for 0.7: the new picture defaults on Mac, Windows and Linux, active
camouflage at screen resolution on both renderers, three Smooth Motion fixes,
and Detail Distance for model pop-in, shadows and particle culling
(`display.detail_distance`, following the resolution by default).

Done for 0.7.1: the scope's blur at high resolution, at the Xbox's
size and to every edge (`e6fdb07c3` and `5cd9bc79c`, written for Halo OG, in
place of `f815e1ccb`), campaign checkpoints and the delay after death counted
in game ticks instead of frames (`cd345aac7`, and `ce59b9316` written for
Halo OG), a one-frame flash to the fog colour (`521c8c8d5`, written), lens
flares out of view no longer tested (`744040c87`), the motion sensor wedge's
fade (`3ae09c3d2`), faster HUD picture decoding (`f38d526e8`), four Smooth
Motion fixes written for Halo OG (the CTF flag's cloth, `ced1e1f2d`; lightning
that changed shape every frame, `688eeb8a0`; a fast vehicle's shadow,
`0e7233f3b`; plasma impacts drawn as streaks, `900a4d3f0`), and two dozen
small fixes. Then, on November 30: the fuller Upres HUD (`9da2a45ff`,
`f8b3eecb3`, `c72962a73`, `775015e87`, `2e3841ff7`, `b9e393c00`), OpenCE's
audio mixer with a limiter and a cleaner resampler, room reverb and wall
muffling as settings that default to off (`audio.reverb`, `audio.muffling`),
and a Resolution setting on iPhone. [Xbox fidelity](xbox-fidelity.md) lists
every one with its commit.

Done in December 2026:

- **v0.7.2 (December 1, `29118390a..b8bf0e42a`):** Transitioned Halo OG to
  AGPL-3.0-or-later and selectively ported 127 AGPL-era fixes across gameplay,
  audio, Smooth Motion, HUD, networking, Android, and rendering
  (`research/opence-post-licence-2026-12-01/README.md`).
- **December 18–19 selective Tier 1 & Tier 2 passes:** Ported eight core bug
  fixes (`744fd1cd0..066244a37`) and seven performance/platform fixes
  (`d2cc178bf..cfe145c6b`), including `-DHALO_RELEASE` by default on Mac and
  iOS. See [Xbox fidelity](xbox-fidelity.md#selective-tier-1-upstream-bug-fixes-december-18-2026).

Still open: menu rows for Detail Distance and the three mixer settings (the
Video page is full on every desktop, so they wait for the Advanced page).
Measured Xbox spatial audio (`176b10c5`) is AGPL.

### 5. Competitive rules

Done for 0.7: the 32-player cap.

- **Bullet spread.** Precision Spread is already a game-type rule (Edit
  Gametypes → Performance), agreed by every player and locked for the match.
  It removes the first-shot spread of the pistol and the unscoped sniper rifle
  only; sustained fire still spreads and other weapons are unchanged. Players
  asked for no spread at all. That would be a third choice, Xbox / First Shot /
  None, with a new capability bit.
- **Sandbox toggles.** A host choosing which weapons, grenades, powerups and
  vehicles a game type places on the map, item by item. Xbox offers only
  preset weapon sets. This needs new storage in the saved game type and is the
  largest item here.
- **Lead.** Halo OG and OpenCE share the same hit model: the shooter's machine
  decides the hit and the host accepts it if the target was close enough.
  Measure before changing it.
- The 180-degree grenade behavior is original Xbox simulation. The fix exists
  as **Player Turning: Follow Aim**.

## Not taking

Online co-op and campaign sync, OpenCE's protocol versions and services, PC
menus, new modes and bots, the runtime Custom Edition and MCC loaders, vehicle
riding, the elevator timing change, client-reported fire origins, HDR and
per-pixel lighting, larger object pools, and reuse of a departed player's slot.
The antenna and flag two-unit jump threshold (`f2a0f91e4`) is an original Xbox
quirk and stays.
