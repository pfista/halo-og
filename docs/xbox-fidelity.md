# Original Xbox fidelity

Halo OG targets original Xbox Halo: Combat Evolved NTSC gameplay, presentation
and LAN feel across native platforms. Community maps and optional competitive
features extend that baseline without replacing its rules.

## Upstream integration

After 0.7.1, the CC0 vehicle light fix (`767a4edb0`) uses two spare state
flags to recover the host’s lights after a missed toggle. Local drivers keep
control. The receiver fixture covers older hosts and local input. A live
mixed-version match remains to be checked.

The full cybersecurity baseline is `c55e4e2b` (build 64), integrated as
`aabe44417431c36e46aaa385a69a89a3c9d685c0`. Selective protocol additions are
v10 (`d1c7243cb20eab4488efa1266e259b1f4d5240f6`, local
`ea4dec3c28fcb4975ad36718c344bf5205b4c5eb`) and v11
(`c9ee319ab5f2964a32372fffdc7756111e39727d`, local
`694cc79d48654d862d3ecda51e71ea559f93bd2d`). These are focused ports, not merges
of intervening upstream changes.

**Detailed integration checkpoint:** OpenCE
`685bf260a0a648a1d898928a99b17428a2549b92` (October 4, 2026 review).
The November 17 catch-up inventoried merged history through
`307a42ee04ba58ccafbc231353629e67476af5cd` and reviewed selected production
diffs. The November 23 review inventoried the `testing` branch through
`40d3a1f71f70e1bd955d5ed9b88e8b8a410de28e` (1,083 commits since the fork
point) and set [the adoption plan](opence-adoption.md). Review subsequent
candidates individually.

The following decisions still constrain integration. Excluded/deferred changes
were diff-reviewed and remain unintegrated; their runtime behavior is unvalidated.

| Upstream commit | Decision and current boundary |
| --- | --- |
| `0182da817285b67eee8264663ca79f7c32d66b5e` | Selectively adopt fonts and 34 faithful menu title replacements at the user's explicit request, behind Asset Quality: Original / Upres (Original default). Preserve tag-based layout/navigation and original postgame panel. Add a backend-neutral glyph atlas and Native Metal adapter; retain unsupported-font/character and bitmap-CRC fallbacks. See [Upres scope and validation](high-resolution-hud.md). |
| `f2ba71d9af4c6fc65d7419cc22e8f4899b16da88` | Exclude overhead player names. |
| `9f3e8c92de7569a577c3044d05288dbd6590c5bf` | Exclude replacement postgame title/panel. |
| `f0dfb58c94fa1a8f0f46cbd7df97dfda91a3dcb3`, `ab96597321eb50ccb499e5cec540cfdd5aca2d84` | Defer the desktop frame limiter and build fix pending a deliberate platform adaptation. |
| `634b4197f91534625bf99cb9ef0abe88975a7213`, `b438cea47946b2e6471ccc41c7d3da3542fca7f6` | Exclude refinements of overhead labels. |
| `fd3d62f9602870b209b8e0e5cd38d9f90ced6029` | Defer name/ban policy; broader keyboard/profile changes need separate review. |
| `d1c7243cb20eab4488efa1266e259b1f4d5240f6` | Adopt ping protocol only; retain original scoreboard. Integrated as `ea4dec3c`; protocol fixtures cover layout, roles and malformed/stale packets. |
| `80d30410c8db28f4008b92f4e012a1b046ece14e` | Defer Intel/Mesa memory barriers pending GPU comparison and configuration review. |
| `c9ee319ab5f2964a32372fffdc7756111e39727d` | Adopt v11 wire record, original defaults, advertisement metadata and received action-only input. Exclude PC menus, added modes, bindings/save format and associated dependencies. Integrated as `694cc79d`; network fixtures cover wire layout and admission before precache. The client-only host-team attachment correction was selected separately on October 4 and integrated as `6de3e8d221208e85c9340a8b58c70ddcddcbe044`; production-function fixtures cover both teams, invalid team values and free-for-all. The upstream host rebalance algorithm remains unintegrated. |
| `2b0103a0ef2f46f3713d7e045436c5283668f9a6`, `383355381c3f92ae8ce6c9c79cbe84924856aa2f` | Exclude expanded score menus. |
| `e8e0c2215ab6871bbe6f855f67b3459d94817b35` | Defer compiler include-path changes required only by the excluded PC menus. |
| `62b630a2610e7c0df88ffa43d6f03914cb35345e` | Exclude new weapon/loadout policy. |
| `23b542601f2ca505c7a0143703e92fbda6075e18` | Exclude altered infinite-grenade and unarmed-loadout rules; retain existing Xbox behavior. October 4 compatibility changes deliberately remove the v11 gametype-options gate for best-effort mixed-host tests; protocol, PB capability, packet and map checks remain enforced. This admission change does not implement the excluded rules. |
| `133d6a5dc1ea65a00ff6369c16d58d167fcd96f7` | Defer departed-player slot reuse. Unit/death/statistics packets identify players by absolute slot without a generation fence; delayed traffic can affect the replacement occupant. No slot-reuse code is adopted. |
| `601a4c1f506662dcd93d79105e3fe69410397a87` | Adopt loaded-map cleanup before the next network game. A stopped menu clock still leaves a loaded map and texture cache. Committed locally; validation is recorded below. |
| `809408c6635a1434fe4dbe3b64195211ddcbe8cf` | Adopt only invalid full-datum killer/assist guards, retaining valid-player scoring. Defer queue replacement coupled to the excluded slot reuse; guards do not make slot-only packets generation-safe. Committed locally; validation is recorded below. |
| `933aac61754eb5de2c8496dbe9b8278f033e4c1f` | Exclude no-map-weapons and unarmed-grenade rules. |
| `c04765d7f49f49bda706a258826134ef41c566ca` | Defer upstream service/browser adapter as separate discovery work; do not import PC menus or listing dependencies. |
| `3304965653692fc2f4cbea84f1bea2bb7d0f2bdd` | Exclude test-harness repair for the deferred upstream lobby feature. |
| `c3adcfe5bf917922d732f2551341b1ad00977867` | Exclude unrelated release-ZIP compression change from this core-fix port. |
| `46edf53657227837bee89a98d5e25f265f929922` | Exclude PC pause menu/settings artwork and workflow. |
| `2e3841ff7d7fe32647fe71014da51e2566f37f8e` | Excluded in October as optional replacement shotgun-meter artwork. Adopted on November 30, with Upres the default: see [Upres HUD](#upres-hud). |
| `1a15a171ac7e030f108352c88b81d32ba6cccf9b` | Exclude vehicle-seat repair for unadopted unarmed-action rules; its failure mechanism is absent locally. |
| `39350fb81fda3bdf08693961d4ff2cece603e7f3` | Exclude overhead-label/motion-sensor relationship changes. |
| `ce77db8404ba8cbaa102da79c45462edfbfec697` | Exclude cryotube crash repair for unadopted unarmed-melee borrowing; the added helper is absent locally. |
| `c05864b3fc9b6333a071fcb23e186a0dc833e148` | Defer removing departed players from the scoreboard; presentation/ranking behavior is separate from reference safety. |
| `812ffeea3353d748fc4afc801c5758f76416eed4` | Exclude focused-row artwork for the unadopted PC browser. |
| `a227872ccbe4c897f970c0d14648a15287562f3f` | Merge of `ce77db84`; no additional independent fix. |
| `d3fc997fdc2513ee641dba96a5485ecc3d0e0c6a` | Exclude multiplayer second-weapon auto-pickup. Defer selected-slot swap and delayed client readiness pending Xbox timing and manual-selection evidence. |
| `d578f88bd0ef447b9039353a3f04affea55295a5` | Defer name sanitation for the unadopted upstream browser and name-policy helper. |
| `193cbf59c7e483386538fa34e28fb2503ab79a4b` | Defer PC-menu split-screen co-op workflow/controller routing; separate port adaptation. |
| `e3389991ac334ee9772dc04aa2f25d3c6631c629` | Defer PC-menu online split-screen/controller reassignment; separate port adaptation. |
| `88a7c07ec781fde6fe00467b89507918b629d2bb` | Defer MQTT broker-file configuration with the upstream discovery adapter. |
| `ffc1512dcbdc1ec6a3ea1dac400c99cc8ee9f132` | Exclude Android repair for the unadopted broker-file addition. |
| `7e00135d31bf55250c477295279f6625e3e45983` | Adopt null-client connection recovery before frame idle, mirroring the existing end-frame recovery. Committed locally; validation is recorded below. |
| `c115f5292db6d700ad84e8d712d9ae977de3bb3f` | Defer multiple local joiners in the PC preview/lobby workflow. |
| `933ed2b7b8e5a7dc560102bc1d1d13ddaeda0d60` | Exclude updater destination change; Halo OG keeps its own update source. |
| `685bf260a0a648a1d898928a99b17428a2549b92` | Defer either-player co-op menu selection routing with the unadopted PC menu workflow. |

The October 4 safe-fix port leaves the integrated build-64 and selective v11
baselines intact. It changes map/client resource lifetime and invalid full-datum
reference handling, with no wire-layout/version, simulation, weapon-pickup,
movement, balance, scoreboard or platform-renderer change. These are native port
reliability corrections rather than claims that original Xbox quirks are fixed.

Slot reuse remains deferred because `distributed_handle_unit_state` can apply a
dead state to the current occupant of an absolute slot, and the statistics
receiver can overwrite that occupant's counts. `distributed_message_stale`
tracks times per sender/message kind, not identity turnover. The paired upstream
changes provide no generation fence. Full-datum null guards cannot solve this
separate protocol identity problem.

The separate decompilation review reached `bnunu/halo-1`
`1b25ea9a37a4977ee138bd26d6ef441a8c3650f6` (all 11 outstanding commits) and
screened `punpckhdq/halo` through
`acd34e7d6b15e4a51d11b29d790ab058c8793a57` (60 commits after the common
ancestor, with targeted function comparisons). No confirmed missing gameplay
correction was adopted. Helper/codegen/source-storage gains still need native
ABI/floating-point validation, and the spectator fallback needs reference
executable evidence before changing original behavior.

Prioritize verified matching corrections, correctness, stability, performance
and renderer/platform fixes that preserve the baseline. Assess netcode for
simulation timing, input, authority, fairness, compatibility and service
requirements. Split cosmetic or gameplay changes from useful fixes; defer
uncertain effects. The glyph-padding correction preserves original font pixels
and is a renderer fix, not authorization to replace fonts.

## Forge prototype

Forge is a host-selected extension. The [editor and controls](playtesting.md#forge-prototype)
use Halo OG's own Pause artwork, camera and input. Chupa Thingy's
[`122e04c46`](https://github.com/FractumSeraph/OpenCE/tree/122e04c46836f7afa28bd30cfccde1c6ebcd42b6)
informed the compact placement format. OpenCE's AGPL-era playback work
(`c4e95fdfb`, `700946197`, `dc36235d3`, `2946923ed`), local editor
(`0f9d5c90a`) and networking branch (`98750b505`) were design references.
No upstream source or menu assets were imported. Halo OG uses its own
versioned layout, placement checks and reliable join message. The host
requires support only when a nonempty layout is active. Stock sessions
retain their protocol version.

## Community map rendering

Converted maps reach original engine paths that the shipped maps never do.
These corrections came out of two-player matches on the 75 Digsite maps. The
Xbox's own maps keep their 22 MiB texture and 4 MiB sound budgets and draw as
before.

- **Layered shaders.** A chicago shader's extra layers never advanced past the
  first, and a layer without a shader was drawn. The January code has the same
  loop; no shipped map uses it. The battle rifle's ammunition counter, in all 75
  Digsite maps, does: the first one in view filled the GPU's memory and ended
  the game. The loop now advances, a missing layer is skipped and nesting stops
  at four. Ported from OpenCE `d7efd3934` (MrBruh, October 7, 2026, before the
  AGPL licence change of October 19).
- **Room for textures and sounds.** Community maps load with 64 MiB of textures
  and 8 MiB of sounds. Before a frame outgrows that, the largest textures give up
  their top mipmap level ([details](community-maps.md#runtime-support-for-compatible-v5-maps)).
  Halo OG's own; OpenCE enlarges its memory window instead, which the Mac,
  iPhone and Android layout has no address space for.
- **Textures that are not there yet.** A light volume waits for its texture, as
  lens flares already do, instead of drawing with the previous pass's. A volume
  texture without room falls back to the volume default that the Xbox creates
  but never uses, instead of the flat one. Both had stopped the Metal renderer.
- **Draws of the wrong shape.** The NV2A samples whatever is bound. A Metal
  function is compiled for a flat, volume or cube texture, so the Metal renderer
  leaves out a draw that holds another shape and logs it once, where it used to
  end the game. Every other unsupported state still does.
- **Pictures in the map list.** The Xbox shows a question mark for a map it has
  no picture of. A community map shows a photograph of itself, taken in the game
  and drawn in the Xbox's frame at the Xbox's size. The 13 original pictures are
  untouched.
- **King of the Hill with one hill.** Choosing the next hill read an unset value
  when a map had no second one. The hill now stays.

## November 17 fog and audio fixes

Halo OG v0.5.2 includes these selected OpenCE changes. The local commits
are `9cd6a3bc` (fog), `f062d349` (ADPCM), `fca61064`, `6a6c0118` and
`0ee9010b` (looping sounds), and `b12d8a92` (Windows lighting).

| Area | Decision and evidence |
| --- | --- |
| Split-screen fog (`5a56e3d1`) | Use each pane's own previous camera matrix in the shared fog pass. A four-pane sanitizer probe reproduced an out-of-bounds write in the previous code. |
| Xbox ADPCM (`56b2a0e8`) | Decode the predictor as frame zero and ignore the final padding nibble in the mixer and timer importer. Independent mono and stereo vectors caught both old decoders. Existing timer WAVs retain their original bytes. |
| Looping sounds (`91021ae4`, `c94e7053`, `88eb3e3c`) | Preserve listener obstruction as emitters refresh, retire tracks as soon as their owner disappears, and release detached channels before the audio device flushes on map unload. Checks covered new and existing loops, two updates in one millisecond, and mixed playing and queued samples. |
| Windows lighting (`d635d837`) | Keep the dynamic-light partition allocation in `object_lights.c`. A 32-bit Windows link probe verified a single owner. The current Halo OG partition fits in 12 bytes. |

Fourteen focused audio tests passed. The installed Mac build completed two
55-second offline map changes with muted output. Native Metal went from Chill
Out to Prisoner with 12 effect commands. ANGLE went from Halo to The Silent
Cartographer with 11. Both exited cleanly. Comparing
playback with an Xbox, seeing fog with four players and testing Windows in-game
remain playtest checks.

The networking review covered OpenCE agreements 12 through 44. Halo OG retains
base v11. The 43-to-44 change covers automated MCC package offers and dedicated
MCC hosting. For v11, the earlier pregame keep-alive width correction
(`904fbbfc`) merits independent verification against existing lobby traffic.

## November 24 adoption for 0.7

After the November 23 player meeting the user chose to take OpenCE engine work
more permissively, in the batches of [the adoption plan](opence-adoption.md).
Every upstream commit below is from OpenCE's CC0 era (before `4b09168e`).

| Area | Upstream | Halo OG | Decision |
| --- | --- | --- | --- |
| Joining | `ab3c388c` | `e10e543fb` | Adopt. Connecting clears the closed mark a write made before the socket existed. |
| Joining | `ff8fc7a6` | `07922fbed` | Adopt. A connect wait that times out is still connecting. |
| Grenades | `1f87b4ff` | `958472823` | Adopt. A joiner's copy of a unit has no grenades until the host's inventory arrives. Upstream measured 2 of 41 throws unseen by the host before and none after. |
| Motion sensor | `1ac8186d6` | `832e5f3e8` | Adopt. Three or four local players overran two stack arrays. |
| Split screen | `cf17201ec` | `2b90d9b30` | Adopt. Dividers follow the screen width. |
| Help text | `626c42df6` | `97104e2ea` | Adopt. A custom icon in help text read the button icon list at index -1. |
| String lists | `5ec67a8db` | `665276ed5` | Adopt. |
| Map text as a format | `c1694f607`, `40bb5ea4a`, `65cd4c29d` | `2b3483c1f` | Adopt as one change. The upstream hunks for its co-op scoreboard are left out. |
| Items | `d084721f` | `6a030ef0c` | Adopt. Changes behavior only on maps with more than 32,767 collision surfaces. |
| Active camouflage | `43dc11f22` | `ece84ed2e` | Adopt. |
| 3D sound distance | `991ab4101` | `783e0ebd4` | Adopt. DirectSound's distance factor converts units for Doppler; the rolloff is a ratio of distances in the same units. This raises distant 3D sounds by up to 10 dB and should be compared with an Xbox. |
| Camouflage and reflection target | `c92b9defc` | `2ef502d70` | Adopt for OpenGL and write the Metal counterpart. Unchanged at 480 lines. |
| Smooth Motion pose changes | `e44619818` | `8246f48df` | Adopt. Smooth Motion off is unchanged. |
| Smooth Motion cinematic camera | `33c2baa28` | `c4c5ca4aa` | Adopt. Smooth Motion off is unchanged. |
| Antennas and attached effects | `39ece781e` | `acee506b8` | Adopt with a change: upstream steps antennas in the tick at every frame rate, Halo OG only with Smooth Motion on, so the original path is kept when it is off. |
| Antenna and flag jump threshold | `f2a0f91e4` | — | Exclude. It corrects an original Xbox quirk in stock behavior. |
| Lens flares out of view | `744040c87` | — | Defer. It changes when a flare fades and needs a comparison on both renderers. |
| Hardening rounds | `761210d4`, `76addf66`, `54abd344` | — | Defer to the map import work. |

New in the same release, not from upstream: native resolution in a window on
Windows and Linux, Detail Distance, the picture defaults and their
one-time move (`e024d3c72`, `9906611cc`), the 32-player host cap (`f592733cf`),
separate look sensitivity (`c5314ab4e`) and the 0.7 release line (`eceb73d38`).

Validation on November 24: the Mac guest builds; `d3d8_gl.c` compiles in the
guest-only OpenGL configuration; focused fixtures pass for settings and their
migration, device settings, the settings menu on five platform configurations,
render scale, the Metal texture cache, desktop resolution, render
interpolation, solo start, the performance network gate and the v11 wire
layout. Isolated Mac sessions with the player cloaked rendered correctly on
Metal at 480 lines, at the 1080p preset and at a native 2560x1920 drawable,
and Blood Gulch ran with Smooth Motion on and off. Not done: Windows, Linux,
Android and iPhone builds, a two-machine game, a controller in hand, a vehicle
antenna on screen, and any comparison with an Xbox.

## November 26 adoption for 0.7.1

0.7.1 continues the adoption as a patch: it must play with 0.7.0, so nothing
here changes what machines send each other or how the simulation behaves.

OpenCE is CC0 up to `4b09168e` (October 19, 2026) and AGPL after it. A CC0
commit is adopted as code. For a later commit only the behaviour is taken: the
fix is written for Halo OG from a description of what was wrong, and no
upstream code from after the licence change is copied. The table's **How**
column says which.

### Picture

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Scope and cinematic blur | `e6fdb07c3`, `5cd9bc79c` | `62d9a8d30` | Written | The Xbox's passes are drawn unchanged and two passes are added, each at a third of the radius of the one before, so the blur keeps the Xbox's size and its copies merge. Each pass's quad is moved back by the half pixel the native renderers add, so the left and top edges are covered. This replaces `86c3cff15` (from `f815e1ccb`), which divided the radius by the screen's scale: smoother than nothing, but a narrower blur at up to six times the passes. Unchanged at 480 lines. |
| Scripted blur in split screen | `f4b7462a7` | `a20d4fca1` | Written | The Xbox's fatal error becomes the effect without its blur and video parts. Only scripts reach it. |
| One-frame flash to the fog colour | `521c8c8d5` | `5cb674c2d` | Written | A portal corner exactly on a clip line no longer becomes a value that is not a number. An original fault, kept until now. |
| Lens flares out of view | `744040c87` | `c3ff7f002` | Adopted | Reverses the deferral above. A flare is still tested once a sphere three times its test radius reaches the view. Not yet compared at the edge of the screen on either renderer. |
| OpenGL vertex constants | `b449c43e2` | `b2e6737ca` | Adopted | Windows, Linux and Android: a model's vertices no longer fly across the screen for a frame after long play at a high frame rate. Metal has no constant serials. |
| Particles | `1f7c5c9d5`, `84dd8a2c3` | `660dbe86e`, `fa104ec15` | Adopted | A missing bitmap sequence draws nothing instead of dividing by zero; a fully culled group stores no invalid radius. |
| Bitmap sampling | `794cbb92c` | `55becbe24` | Adopted | A format that cannot be sampled returns a defined colour to object lighting. |
| Chapter titles on a wide screen | `516db98ee` | `1fc362951` | Written | A title's box is moved by the edge its text is justified to. Unchanged at 640 columns. |
| Motion sensor wedge | `3ae09c3d2` | `94ea0ec7d` | Adopted | Upres artwork only. |
| HUD picture decoding | `f38d526e8` | `389f998de` | Adopted | Same pixels, decoded faster. |
| Nav point arrow | `36ea3fb80` | `3743ce01f` | Written | A point not yet looked at is classified when drawn instead of drawn with no arrow type. |
| Teammate marker | `430e922ca` | `c8c234647` | Written | Not drawn on a map without the multiplayer HUD bitmap. |
| Contrail buffers | `f1f33b05d` | `3eff334a2` | Written | A contrail of an unsupported type releases its buffers. An original fault; no stock contrail has such a type. |
| Buffer creation | `e0cf4f880` | `b65e2223e` | Written | A failed vertex or index buffer creation is seen as a failure. An original fault. |

### Timing with Smooth Motion

The Xbox drew one frame for each 30 Hz game tick, so code that counted frames
counted ticks. Halo OG draws several frames a tick.

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Delay after death | `cd345aac7` | `296549844` | Adopted | The revert after death and the co-op respawn wait 92 ticks, about three seconds, at any frame rate. |
| Checkpoint wait | `ce59b9316` | `88863e321` | Written | A checkpoint looks for a safe moment every 10 ticks and gives up after 240, eight seconds, at any frame rate. At 120 frames a second it had given up after two. |
| Scripted first-person camera | `073baa3c6` | `8fd5ffdb2` | Adopted | Blended between ticks again. |
| Antenna shape record | `2853a4225` | `38eb0ea5a` | Adopted | A new antenna no longer blends from a deleted one's shape. |
| Frame throttle | `e799d0814` | `64309294b` | Adopted | With Smooth Motion off the loop sleeps between looks at the clock. Frame pacing at 30 frames a second on a Mac is not yet measured. |
| CTF flag cloth | `ced1e1f2d`, `eb0c7f543` | `302036cba` | Written | The cloth is stepped once a tick with the frames' time added up, so it is as loose as on the Xbox at any frame rate, and the drawn cloth follows its pole between steps. |
| Lightning | `688eeb8a0` | `497a4a396` | Written | A bolt keeps one shape for a whole tick in each window instead of a new one every frame. |
| New particles | `900a4d3f0` | `cac8c18bd` | Written | A particle is first drawn a tick old, as the Xbox's whole-tick update showed it, so one that lasts less than a tick is not drawn flying along its path: plasma impacts no longer show tall streaks. |
| Moving object's shadow | `0e7233f3b` | `6e1fa5a12` | Written | The shadow map is centred on the object as drawn, so a fast vehicle's shadow no longer flickers along its trailing side. |

### Menus, text and saves

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Saved profile | `ee1e169f9` | `cbb6afc76` | Adopted | A profile saved from Pause applies at once. Local to the machine that saves it. |
| Deleted profile's name | `412c5224e` | `d212cdb08` | Adopted | The name can be used again and a neighbour is not overwritten. |
| Text ending in a bar | `2dea8f6c7` | `7a623b87d` | Written | In names and chat, a bar is a line break only before an n. The Xbox swallowed the character after any bar and drew on past the end of text ending in one. No original text has a bar followed by anything else. |
| Virtual keyboard after a map change | `572c674e4` | `6195b531e` | Written | The keyboard's tag pointer is cleared with the menu map. |
| Wide printf | `99257442f` | `6290feb03` | Adopted | Bounds on a conversion's width digits. |
| Last multiplayer map name | `22bb651e6` | `885473af1` | Adopted | Written from a buffer of the right size. |
| Map header and tag names | `acb71c2f8`, `ea7911199` | `1700eba74`, `a99d8f970` | Adopted by hand | Bounds on reading a map's name and copying its tag names. |

### Camera, sound and the rest

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Dead camera | `fb1abedd8` | `399861e3b` | Adopted | With no living player the camera keeps its target instead of following a pointer value. An original fault. |
| Following camera | `8fccabed2` | `6ca063c0f` | Adopted | Valid on a track of fewer than four points. |
| Unheard sound's listener | `b0ff22553` | `757c477ba` | Written | Split screen: a sound nobody hears no longer keeps a listener that has left. |
| Sound permutation mask | `f7ea5db0e` | `48b1b3160` | Adopted | No audible change. |
| Download chunk size | `2b89960b0` | `43798a7e5` | Adopted | A size that is not a number fails the download instead of ending it short. |
| Profiler buffer | `e97030572` | `9ea98861f` | Adopted | Diagnostics. |
| Datum index in messages | `76ade8653` | `4853fd973` | Written | Error messages name the right objects. |
| Script results | `953b0298d` | `0a63db13c` | Adopted | Boolean and short script results are whole values. Readers took only the low byte or word, so no script changes; saved games no longer carry uninitialised bytes. |
| Rotational particles | `d5dedf19e` | `b6ea15a0e` | Adopted | A bitmap without the edge-on sequence draws the face-on picture instead of reading past its sequences. Community maps. |
| Terminal printf | `7ac597815` | `babb48f71` | Adopted | Its arguments are a `va_list`. |
| UPnP error | `89f83cf08` | `bad9681ad` | Adopted | The router's address is no longer printed. |
| SMBIOS read on Windows | `a0761c4fd` | `0439f40e4` | Adopted | Each structure is read only within the firmware table. |
| Environment switches | `cc820fd84` | `9e43edae9` | Adopted | `HALO_NO_VSYNC=0` and its like leave their setting off; before, any value turned it on. |
| Frame throttle, camera track and profile comments | `691532327`, `8fca9ef42`, `b5a4870d0` | `f76b7d869`, `1f2433226`, `691b467bd` | Adopted | Follow-ups to fixes already taken. No behaviour changes. |

Validation on November 26: the Mac guest builds and runs hosted Slayer and
CTF matches on Metal with these changes, and the Pause and settings menu walks
pass. The portable fixtures pass, with new ones for the checkpoint wait and
death timers (`tools/test_campaign_timers.py`), the blur's passes and quad
(`tools/test_screen_effect_scale.py`), the portal clip
(`tools/test_portal_clip.py`), the bar in wide text
(`tools/test_unicode_text_bar.py`), the lightning seed
(`tools/test_lightning_tick_shape.py`), the flag's step
(`tools/test_flag_cloth_step.py`) and a new particle's first draw
(`tools/test_particle_first_drawn.py`). Those written with a fix fail on the
code before it.

The blur was photographed on the pistol's scope at 1080 lines, with the fix
switched off and on in one run so that the view is the same: without it the
surround is a woven pattern of sharp copies with a bright band down the left
and top edges, and with it a smooth blur to every edge. A cinematic blur and
warp started from the script console (`cinematic_screen_effect_set_convolution`)
were compared the same way against the earlier fix, which gave a narrower
blur. At 480 lines the Xbox's passes and quad are drawn unchanged.

Not yet watched in play: the flag's cloth, lightning, plasma impacts and a
fast vehicle's shadow at a high frame rate, a campaign mission (checkpoints, death, chapter
titles), split screen, and the OpenGL change. These rest on fixtures or on
reading the code.

### Fixes reviewed on November 30

Before Halo OG's licence changes, every commit OpenCE made while it was CC0
is either taken or decided. Eighteen had only been judged from their subject
line. Each was read on November 30. Nine are in, one of them as three changes:

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Bodies on System Link clients | `e791cf9ae` | `f69fe1ab0` | Adapted | A body the host moves is no longer drawn twisted, in the air or in a wall on a client: its pose is freed before the client puts it somewhere, and a body the host's word puts at rest is on the ground. Placed to fit Halo OG's own handling of object states. Nothing sent changes. |
| Host leaving its game | `3a6e146fd` | `5c232f9ca` | Adopted | The Xbox slept a second so its network stack could send the last messages. Halo OG sends them as it closes each connection, so the sleep is gone and backing out of Create Game no longer freezes. |
| Frame scratch memory | `d9c43e347` | `50279af87` | Adopted | The pool a frame draws from was the Xbox's size, for 1,024 particles. It grows with Halo OG's limit of 8,192. A frame that still runs out is logged once. |
| Overlong error line | `d9c43e347` | `9fe5e1640` | Adopted | A line longer than the console's buffer is cut instead of halting the game inside the error printer, and the log file is written first. |
| Surface break without an effect | `d9c43e347` | `2b5493053` | Adopted | A break whose damage names no effect tag no longer reads the scenario as one. Unchanged for every break that has an effect. |
| Score text | `bcb0e5e63` | `553bfc696` | Adapted | Copies of a map's score headings and the end-of-game title are bounded and terminated. Halo OG's own scoreboard rows already were. Community maps. |
| Console and Escape | `6694d6180`, `d518f54a6` | `c0e3b1f4f`, `5d0d42749`, `bdfed6f49` | Adapted | With the console open in the campaign, Escape restarted the level: the main loop read the Xbox debug keyboard's End and Escape as restart hotkeys, and that keyboard reaches the game only through the console. The main loop no longer reads them, Escape closes the console, and keys held as it opens or closes count as released until let go of. The held-key mask is Halo OG's own, for its keyboard handling. |
| Log messages | `65e690321` | `fb164b8e2` | Adopted | Messages that passed fewer values than their formats read, or the wrong ones, pass the right ones. A saved game's name is printed through `%s`. Original faults; only the log changes. |
| Unset locals | `7df9be778` | `6e2187142` | Adapted | Variables left unset on paths that only assert start with a value, since a release build's assertions return. A map whose header gives a type no cache file is for is refused instead of copied to cache file -1. |
| Halt screen | `48342f528` | `9c06baa4b` | Adapted | The halt screen starts with the release, platform and engine build, says where the log is, and lists the last eight errors newest first. The Xbox's line named only the January 2002 build. The console's `version` prints the same label. |
| Guest memcmp | `b34e56fa0` | `44c9e5842` | Adopted | Mac, iPhone and Android compare eight bytes at a time. The renderer compares cached shader keys with it on every draw. |

Nine are not taken:

| Upstream | Subject | Why not |
| --- | --- | --- |
| `aa7b10757` | Camera snapshot after a long frame | Halo OG's catch-up frames already draw the camera and the world at the current tick, so the previous snapshot is never more than a tick old (`tools/test_render_interpolation.py`, tracking case). |
| `f2aec7bee` | Reflection at the display's pixel density | Superseded upstream by `c92b9defc`, which Halo OG has for OpenGL and Metal (`2ef502d70`). |
| `712d1ebe3` | Projectile trail bitmaps read before the first shot | OpenCE took this from Halo OG (`4e66af914`). |
| `22fe5628b` | A remote player the host teleported stays put | Halo OG's own fix restores the teleporter latch (`4e66af914`, `tools/test_teleporter_network.py`). |
| `2598dbe8b` | Overshield drain, and a second weapon readied while firing | The drain is Halo OG's own fix (`174fc7fcb`). Readying a pickup while the trigger is held changes what the Xbox does and what machines agree on. |
| `7e0750632` | A joiner starts at zero, not with the slot's last score | Halo OG does not reuse a departed player's slot within a game, so a joiner's slot has no earlier score. |
| `1e7946659` | config.toml with a section twice | OpenCE's settings table listed `[display]` twice. Halo OG's lists each section once. |
| `5f1abf161`, `051b3aa69` | Broken lights array; held Enter across typing modes | Each builds on OpenCE code Halo OG does not have: its checkpoint image checks, and its keyboard menu handling. |

The plan's three OpenGL fixes went in the same day. They reach Windows, Linux
and Android; Metal is unchanged.

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Vertices at the camera plane | `3d2c04d67` | `542a03f44` | Adapted | Desktop OpenGL rebuilt a vertex's position by multiplying by w again, which is lossy near the camera plane and leaves a vertex with no w at the clip-space origin: a streak from the first-person weapon to the middle of the screen. It now computes the position from the clip-space one, as Android and Metal did, and a vertex whose w is zero or not a number goes behind the camera, where the clipper takes its triangle as the Xbox's did. Metal's shaders are byte for byte the same. |
| Vertex and index uploads | `764044d4f` | `cedd96907` | Adapted | An upload read its size rounded up to 16 bytes from the caller's data, past the end of it for most draws. Only the data's own bytes are read. |
| Refused vertex shader | `577b45d50` | `b0ed78e6c` | Adapted | A vertex program the driver refuses is compiled once, not at every draw with its source logged each time. |

### Sound, taken on November 30

The mixer is OpenCE's, merged as a whole file with Halo OG's own parts kept.
What a player hears by default changes in two ways: loud moments are held
under full scale by a look-ahead limiter in place of a soft clipper, and every
sound is brought to the output's rate by a band-limited filter in place of a
straight line between samples. Neither is measured against an Xbox, and
nobody has listened yet.

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Limiter and resampler | `5f388f781`, `d80590c93`, `5f9748d73`, `b115a4126`, `9ec3d47ce`, `544ee497b`, `81b198b88`, `0f3ceb9ea` | `e3f8796b4` | Adapted | On by default. `audio.resampler = "linear"` brings the earlier conversion back. |
| Streams that recover | `17b63c8ac`, `56db20924`, `78566f5bf` | `e3f8796b4` | Adapted | A stream that ran dry during a hitch plays again once it has data, a flushed stream's next packet plays from its start, and a retired voice's packets are cancelled. |
| Android audio buffer | `423677a14`, `d0b9049e2` | `e3f8796b4` | Adapted | 1,024 frames a callback on Android, where 512 broke up the menu music. Mac, iPhone, Windows and Linux keep 512. |
| Room reverb | `8a8e70599` | `e3f8796b4` | Adapted | An option, `audio.reverb`, off by default. The Xbox ran a reverb; this one is modelled, not measured against it. |
| Duller sound through walls | `8a8e70599` | `e3f8796b4` | Adapted | Its own option, `audio.muffling`, off by default. OpenCE dulled every obstructed sound whether or not the reverb was on. With it off a sound behind a wall is quieter and no duller, as before. |
| Positioned stereo sounds | `a14401ac7`, `2d2348cd7`, `73dc01d09`, `0e220b883` | none | Not taken | The Xbox did not pan stereo sounds. The mixer's code for it came with the file and nothing calls it. |
| Looping voice retired by its own change | `78566f5bf` | `0d22846bb` | Adopted | The game no longer writes to the channel of a voice it has just stopped to make room. |
| Looping sound restarted or stopped | `3174d332f`, `f6c7f93f9` | `927a7710f` | Adopted | Every voice the loop's track owns fades out, not only its primary one. |
| Linear resampler setting | `39fcfdafa` | `e3f8796b4` | Adapted | In place of `4afb59660`, which tied it to the reverb switch. |

Left out of the merge: voice chat, OpenCE's output device menu and its
platform macros. The volumes and the three options are read by Halo OG's own
settings hook.

OpenCE's test harness came with it (`tools/harness`, `8ebca844a`): the game's
real functions compiled against a small fake world, each with negative
controls. Four of its tests are in: the mixer on known signals
(`c916c1c83`), a looping sound's voices at 30 to 240 frames a second, a voice
retired by its own change, and a flushed stream. The harness built only 32-bit
code; it now builds native code where that is unavailable, so its 83 cases run
on an Apple silicon Mac as well as in the Linux job. Measured through it at
22 kHz and 44 kHz, the resampler's gain is flat to within 0.001 dB in its
band and what it adds is about 90 dB down.

### Second pass over the unread commits

Three reviews read the 72 commits that were still judged from their subject
alone. None of the sixteen described as decompilation bookkeeping is wanted:
nine change nothing, and three (`38fdd8cb2`, `606d0a245`, `5e55d8f83`) regroup
floating-point arithmetic in a way that is byte-identical under the 2002
Microsoft compiler but changes last-bit results under clang, away from the
retail executable's order.

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Telnet console | `0fb9b5760` | `08ff85b63` | Adapted | A client that sends an HTTP request is dropped at its first line. A web page can make a browser send one to a local port, and the console ran every line as a script. Only with `debug.telnet_console` on. |
| Device names as map names | `5aad51ac1`, `db9be6a00` | `a0d7092a4` | Written | A client refuses a host's map name whose last part is `con`, `nul`, `com1` or the like, which Windows opens as a device. |
| Game speed | `eb0f6e07a` | `4bb361024` | Adopted | A speed that is not a number from 0 to 100 is ignored. One that was not a number stopped the clock for good. |
| AI profiler, debug camera, AI activation check | `234d4c229`, `90f3fdf25`, `42cfa397f` | `9cf2b44b7`, `a2ea9fd5d`, `fa9950e81` | Adopted | Original faults in debug displays and messages only. |
| Windows 7 | `8fd4f06a9` | `5f533d3d6` | Adopted | The game no longer imports a function Windows 7 lacks. |
| Windows console window | `f148dbd6d`, `cd747c23c` | `058b55e69` | Adopted | Release builds open no console window, and the port's log goes to `halo.log` next to `halo.exe`. |
| Gamepad log | `988786d2c` | `d84f3c29d` | Adopted | Windows and Linux log each gamepad they open. |
| Variables read unset | `60cd1254d` | `25a010942` | Adapted | AI vehicle entry points, escape direction, grenade aim from a vehicle and the point an AI speaks about start with values; the editor's squad and platoon records move whole; a console `cond` clause without a result is refused. Gameplay the Xbox has is kept: the emotion scan that starts one element early, squad and platoon references compared crosswise, the swarm walked from the wrong actor, and the minor pain timer counted twice. Twenty of its 25 files; the rest are comments or already covered. |
| Shader key compare, debug vertices | `1068da0c3`, `eea1c3641` | `0a476d59d`, `022785473` | Adapted, adopted | Two of the plan's seven OpenGL speed-ups: the two that change no OpenGL state. |

Read and left open that morning, because each needed a machine or a match
this work could not give it. Each was settled later on November 30:

| Upstream | What | Outcome |
| --- | --- | --- |
| `1d3b8184c`, `9c6ed2481`, `bf4d5d8fa`, `ef6ea26fd`, `f876a526d` | OpenGL vertex array objects, sampler objects, one-call texture binds, the water's mip texture rebuilt only when it changed | Taken, on fixtures and compile checks: [How OpenGL state is kept](#how-opengl-state-is-kept). Still not run on Windows or Linux. |
| `3ddec6392`, `76b1898ee`, `81be9a5df`, `a27c205c3`, `dc9b842ce` | Lens flare counts read without waiting for the GPU; base vertex draws on OpenGL ES | Taken, with Halo OG's flare ownership fix extended to Android first: [Visibility tests and OpenGL ES drawing](#visibility-tests-and-opengl-es-drawing). Still not run on a device. |
| `db44dba83`, `7809af086` | SteamOS's GPU driver kept from writing kernel trace markers | Declined by the owner: it helps only a Steam Frame, and Mac and Windows come first. Built and kept on the branch `t3/opence-platform-fixes`. |
| `20861c06d`, `98a791a7d`, `d2256722c` | gamescope fullscreen, write tracking under x86 Android emulation, plain names in disc image setup | Declined by the owner with the row above. The fullscreen change and the plain names are on the same branch; the emulator change was not built. |
| `de5206064`, `792711ca5` | The host takes grenade damage reports only for grenades actually thrown | Taken, wider than OpenCE's check so that it refuses no fair hit, and played between two Macs: [Network checks](#network-checks). |
| `0a5a235f5`, `2db317436` | Internet play recovers after the machine sleeps; a banned machine is told it is banned | Taken: [Network checks](#network-checks). |
| `767a4edb0` | Units' flashlights carried in the object states | Not taken: [Network checks](#network-checks) says what it would reach. |

The rest were read and are not applicable: they fix co-op clients, map
sharing between machines, slot reuse, vehicle respawn homes, OpenCE's chat,
its settings table, its field of view option or tests of those.

Validation on November 30: the fixtures pass, with new ones for the body's
pose (`tools/test_limp_body_moves.py`), the console's Escape
(`tools/test_console_escape.py`, adapted from OpenCE's), the halt screen
(`tools/test_halt_screen.py`) and the guest's memcmp
(`tools/test_guest_memcmp.py`), then the telnet console
(`tools/test_telnet_http.py`) and device names (`tools/test_map_name_devices.py`);
each fails with its fix taken out. The
controller settings fixture caught a fault in the first version of the
held-key mask, which ignored a key held as the game started. The Mac app
builds, the Pause walk passes, and a two-instance System Link match on one Mac
(`tools/macos_multiplayer_smoke.py`) ends cleanly with both machines playing.
The OpenGL changes have a fixture (`tools/test_gl_upload_bounds.py`) in which
OpenGL is a stub that copies exactly the bytes it is told to, so the old
over-read is an address sanitizer fault. The OpenGL renderer compiles in the
Android configuration on a Mac, and the new vertex shader text passes the
Khronos reference validator for desktop and ES
(`tools/test_metal_vertex_shader.py`, when `glslangValidator` is installed).

Running every test module, not only those in CI, showed that 108 of the 227
are in no CI job. Two of them had stopped compiling on November 26, when
fixes in this batch changed code they take from the game: the interpolation
fixture and the Just Me sound fixture. Both are repaired and now run in CI,
the first with a new case for the scripted first-person camera. Sixteen other
modules fail the same way on `main`, mostly Metal fixtures that need captured
frames, and are untouched.

The second campaign level, a30 (Halo), was loaded from the console in a test
game after the AI changes: the Pelican ride plays, the marines and the HUD are
there, and the log has no halt. Nobody played it.

Not watched or heard: the new mixer by ear, bodies after a grenade on a second
machine's screen, the halt screen itself, which needs a forced halt, and the
OpenGL and Windows changes on a Windows, Linux or Android machine.

### Upres HUD

Taken on November 30 from the last group of OpenCE's CC0-era HUD work. Every
row changes only what Asset Quality: Upres draws. Original draws the maps' own
art as before, the game still sizes and places everything from its tags, and
nothing is sent to other machines. The owner chose each visual question from a
sheet showing the Xbox original beside every candidate; the sheets are kept
with the adoption research notes (`opence-upres-hud-2026-11-30`).

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Reticles | `9da2a45ff` | `9a311c146`, `5c1b1a1b8` | Adopted | Thirteen reticles are the PC HUD sheet's own drawing, fitted to the Xbox sprite: the assault rifle's arcs were about twice as heavy as the Xbox's, and the rocket launcher's reticle had no Upres art. The owner chose the sheet's drawing for all thirteen, the Shade's and the small chevron included, where it is a little heavier than the Xbox's. |
| Sniper reticle and zoom labels | `9da2a45ff`, part of `f8b3eecb3` | `df88e767a`, `64792842e` | Adopted | OpenCE's sheet as it is: its rounded reticle, and the 2x and 10x labels it set in Overpass 900. A sheet with the PC sheet's circle and labels outlined from the map's texels was built first; the owner compared the two and chose OpenCE's. These two labels are the one exception to Upres text being in Halo OG's own fonts. |
| Shotgun shell meter | `2e3841ff7` | `29bd67ff9` | Adopted | The Upres shells sat 8 Xbox pixels right of the Xbox's. Reverses the October exclusion. |
| Buttons in game prompts and menu text | `c72962a73`, `775015e87`, part of `f8b3eecb3` | `042f8f4b7` | Adopted in another form | The Xbox tints one white oval with a cut-out letter. That stencil is redrawn inside the two message icon sheets, so tint, size and place stay the map's. A texture may now be drawn for only some of a sheet's sprites, over the sheet's own art enlarged by the game; OpenCE's placeholder bitmap and its new drawing code are not used. |
| Button styles and their setting | `4773c351d`, `f80bd1521`, `c794406c2`, `e7d334c66` | — | Exclude | Separate coloured button pictures in three styles depart from the Xbox's tinted stencil, and the Gems pictures came as supplied artwork with no stated author. The row above covers what they were for. |
| Trigger and thumbstick pictures | `5f4beed53` | — | Exclude | Supplied artwork with no stated author, lettered in a typeface that could not be identified. Those sprites are the map's own art, enlarged. |
| Menu button keys | `c72962a73`, `775015e87` | `c7cb4913d` | Adopted | Redraws by saulob of the A, B, X and Y beside the menus' key labels and the smaller A and B. Their letters are drawn shapes placed where the map's are, not a typeface's. |
| Labels, warnings and message pictures | `f8b3eecb3` | `67cdf51a7` | Adopted in another form | Ten sheets with no redraw are drawn from their own art enlarged four times with Catmull-Rom interpolation. Each is listed with its pixel checksum like any redraw, made once by a function both renderers share, and no picture of it is stored. |
| Vehicle wrench and health outlines | `f8b3eecb3` | — | Defer | A sharp outline in place of the icon on the five campaign vehicle labels. It is a different shape from the Xbox icon and has not been seen in a campaign game here. |
| Flashlight meter fill | `f8b3eecb3` | — | Exclude | OpenCE's fill is thinner and shorter than the Xbox's; Halo OG's matches the Xbox sheet. |
| Health segment and bullet thresholds | `c40d7b22f`, `a56488379`, `be69b5abc`, `ebe691792`, part of `f8b3eecb3` | — | Defer | Halo OG's Upres health bar lights the right segments at every value tried, at 480 and 1440 lines on Metal; what remains is a faint speck or two beside the bar at some values. The fix reads thresholds unfiltered from a new texture channel and needs shader text for both OpenGL and Metal, so it waits for a change of its own. |
| Asset Quality without a relaunch | `b9e393c00` | `e4896b00a` | Adopted in another form | The choice is taken up between frames, so one frame is drawn with one choice, and each renderer then asks again which bitmaps have a texture. On Metal a bitmap first drawn through its HUD texture now has its own pixels uploaded when it is next drawn as itself. |

Validation on November 30, on an Apple M5 Max: the Mac guest builds, and
`d3d8_gl.c`, `xbox_textures.c`, `hud_hires.c` and `port_config.c` compile in
the guest-only OpenGL configuration. Forty-one of the 45 test modules that
name a changed file pass; the other four (`test_metal_hud_hires_fixtures`,
`test_metal_live_build_proof`, `test_metal_live_resolution` and
`test_metal_native_draw_state`) fail the same way without these changes. New
checks cover textures made with a bitmap's own art, the first mip level both
renderers read it from, the frame boundary of Asset Quality, Metal uploading a
bitmap's own pixels after its HUD texture stops standing for it, and the
checksum and size of every listed bitmap against local English maps.

Isolated Metal sessions on Blood Gulch CTF at 1440 and 480 lines showed the
assault rifle's and pistol's reticles, the health bar at nine values, a
vehicle prompt's button, and the reticle warnings sheet drawn from its
enlarged art. Original uploaded no replacement picture. The menu walk passed
on its five tours (35 screens) with the reworded help text, and Asset Quality
was switched to Original and back in one session with the buttons and text
following each time.

Not done: the sniper rifle's and rocket launcher's reticles and the scope
labels in a live game (the test player cannot be handed those weapons), the
campaign vehicle labels and the other enlarged sheets on screen, any OpenGL
run (Windows, Linux, Android), iPhone, split screen, and a comparison with an
Xbox. The one PNG drawn here, `hud_msg_icons__0`, used resvg-py; OpenCE's
were drawn with rsvg-convert and are kept byte for byte.

### 0.7.1 as a whole

Checked on November 30 on `main` at `b848f1734`, which holds everything
above, the OpenGL renderer work and the network checks, on an Apple M5 Max:

- **It plays with 0.7.0.** The published 0.7.0 Mac build (`f983e0e1c`) and
  this one played a match by invite twice, each hosting once
  (`tools/macos_multiplayer_smoke.py` with `--client-executable` and
  `--client-guest`). Both ended cleanly with both machines moving players
  and receiving the other's updates. The network version is unchanged, 20007.
- **Two copies of this build** played the same match by invite.
- **Menus.** The menu walk passes on its five tours, 35 screens, with no text
  outside its box and no overlapping rows.
- **Fixtures.** All 233 `tools/test_*.py` modules were run, 1,917 tests. Seven
  modules are scripts with no unittest cases. Fifteen fail, each the same way
  on the 0.7.0 tag: they want captured frames that are not in the repository,
  a Python package this Mac lacks, or have not compiled since before 0.7.0.
  One had been broken since 0.7.0 by a test-only function its fixture did not
  stub (`tools/test_pb_sound_smoke.py`) and is repaired. OpenCE's sound
  harness passes its 83 cases.
- **The Mac app** builds, its signature verifies, and CI's DMG from this
  commit asks for macOS 26.0.

Not done for 0.7.1: any run on Windows, Linux, Android or iPhone (CI compiles
the first three; nothing in CI compiles the iPhone app since November 30), a build
opened on a macOS 26 machine, a campaign played through, a listen to the new
mixer by ear, a match between machines on two networks, and a comparison
with an Xbox.

### Post-licence adoption for 0.7.2 (December 1, 2026)

Halo OG transitioned to AGPL-3.0-or-later in `29118390a`, followed by the
December 1 adoption batch (`29118390a..b8bf0e42a`, tagged `v0.7.2`), which
audited the union of OpenCE `main` (`d3c46cb50`) and `testing` (`b36c7ac3b`)
after `4b09168e` and ported 127 selected AGPL-era fixes across gameplay, audio,
Smooth Motion, HUD, networking, Android, and rendering while excluding 453
non-OG commits (menus, online co-op, bots, directory services, non-OG rendering
features). See `research/opence-post-licence-2026-12-01/README.md` for the
per-commit audit ledger.

### Selective Tier 1 upstream bug fixes (December 18, 2026)

Reviewed `upstream/main` at `1d9600b96` (December 18, 2026) against Halo OG's
Xbox fidelity boundaries and selectively ported eight engine, save, input,
rendering, and build-safety fixes. Menu UI replacements, non-OG rendering
features, co-op/new game modes, and community map converter changes remain
unintegrated; the full upstream history is not marked reviewed-through.

| Area | Upstream | Licence era | Halo OG | How | Decision |
| --- | --- | --- | --- | --- | --- |
| Menu widget teardown & mouse target UAF | `2fd06579d`, `8ee839d8b` | AGPL | `744fd1cd0` | Adapted | Guard `ui_widget_delete_children_recursive` against child-first deletion replacing a parent (`delete_recursion_lock`), and forget deleted widgets in the UI mouse hit-test table (`_ui_mouse_target_deleted`). Adapted to Halo OG's `ui_mouse_target` layout. |
| Aborted map precache header corruption | `d8fafaf85`, `5b8eaec9a` | AGPL | `f49ddd499` | Adapted | Blank cache slot header at file offset 0 before precaching begins, invalidate closed/failed slots, and skip `INVALID_HANDLE_VALUE` slots in `cached_map_files_find_free_map` while preserving Halo OG's slot size comparison. |
| Read-only campaign save probing | `b626e9910` | AGPL | `ed253acd6` | Adopted | Open campaign persistent storage read-only (`GENERIC_READ`, `OPEN_EXISTING`) when reading headers/saves and stop deleting saves on failed reads so inspecting a profile cannot wipe an incompatible save. |
| Memory, handle, gamepad & GL leaks | `7124534a4` | CC0 | `ce216ac32` | Adapted | Close handles on `cached_map_file_invalidate`, release D3D backbuffer surfaces in `progress_bar_render` and `_rasterizer_present`, close accepted sockets on OOM in `accept_endpoint`, release failed thread/mutex pool slots in `thread_win32.c`, free `texture_page` on allocation failure, guard `realloc` OOM in `xgpu_text.c` and `d3d8_gl.c`, invalidate `mip_composites` and run `screen_render_targets_retire` on `HALO_ANDROID`, close removed gamepads (`SDL_EVENT_GAMEPAD_REMOVED` / `host_sdl_close_gamepad`) across Android/macOS/iOS hosts, and clean up failed `host_sdl_open_audio_stream` allocations. |
| Uninitialized weapon HUD state | `f7301fcd0` | CC0 | `38a180ba7` | Adopted | Zero `struct weapon_interface_state` in `weapon_build_weapon_interface_state` before populating magazines so unused magazine slots and padding do not leak caller stack bytes. (`hud_weapon.c` secondary-magazine guards were already present.) |
| Keyboard crouch-walking | `f50226885`, `66d34b9e6` | CC0 | `546fd6bb2` | Adapted | Scale crouched keyboard movement in `port/linux/src/xinput_sdl.c` (`keyboard_gamepad`) to land at 0.97 throttle magnitude on both cardinals and diagonals after `input_xbox.c`'s 9000 dead zone and `input_abstraction.c`'s diagonal square-projection (`sqrt(2)`), keeping grounded keyboard movement below `player_control.c`'s 0.98 uncrouch cutoff while leaving standing movement and menu navigation unchanged. |
| Smooth Motion vehicle headlights | `4f2ac5447` | AGPL | `6092009c9` | Adapted | When `halo_interpolation_enabled()` is on, submit attached vehicle dynamic lights from `object_get_marker_by_name` (`light_get_attachment_pose`, guarded on `> 0`) so beams align with interpolated vehicle models and flares when reversing. Smooth Motion off keeps stock 30 Hz poses. |
| Duplicate weak fallbacks & link check | `2c95a523c` | AGPL | `c5693a61f` | Adopted | Remove all 52 already-defined weak fallbacks and unused `platform.h`/`stdlib.h` includes from `port/linux/src/halo_linker_common.c` (verified 56 -> 0 overlaps across all 1,465 Mac guest objects), and enforce zero overlap in `tools/linux_link_check.py`. |

Validation on December 18 on branch `pfista/review-opence-upstream-fixes`
(Apple Silicon Mac, local and unreleased):

- **Targeted fixtures (70/70 passed):** seven new ASan+UBSan regression modules
  with negative controls (`tools/test_widget_delete.py`,
  `tools/test_cache_copy_header.py`, `tools/test_persistent_storage.py`,
  `tools/test_resource_leaks.py`, `tools/test_weapon_interface_state.py`,
  `tools/test_keyboard_crouch.py`,
  `tools/test_vehicle_headlight_interpolation.py`), `tools/test_linux_link_check.py`,
  plus existing cache, save-migration, controller-settings, GL target-retire,
  Mac renderer-build, and Mac/iOS service-import tests.
- **Native builds and compile checks:** full native Metal Mac guest and host
  build (`tools/macos_build.py --build-only`, 1,477 guest steps + host link),
  zero `halo_linker_common.o` symbol overlaps across the 1,465 freshly built
  guest objects, `port/macos/tests/audio_bridge.c` runtime pass against the
  updated `port/macos/host/host_sdl.c`, `d3d8_gl.o` compile check under the
  Android OpenGL ES guest configuration, and `-Wall -Wextra -Werror` syntax
  check on `port/android/host/host_sdl.c`.

Not tested in this pass: live builds or runs on Windows, Linux, Android, or
iOS; live macOS app launch/playtest of reversing vehicle headlights, controller
hot-unplug, or campaign save browsing; and retail Xbox comparisons.

### Selective Tier 2 performance and platform fixes (December 19, 2026)

Continued selective adoption from `upstream/main` (`1d9600b96`, December 18,
2026), focusing on low-risk release-build performance, OpenGL particle fragment
work, Android driver/display fixes, and Windows test-harness hygiene while
preserving Xbox visuals, gameplay, and the 260-byte native Metal pixel-shader
key ABI.

| Area | Upstream | Licence era | Halo OG | How | Decision |
| --- | --- | --- | --- | --- | --- |
| Release build debug heap bypass | `d48272bcd` | AGPL | `d2cc178bf` | Adapted | Under `HALO_RELEASE`, forward `debug_malloc`/`debug_realloc`/`debug_free` straight to `system_malloc`/`system_realloc`/`system_free` (preserving zero-fill on alloc and zero-size-to-free on realloc) instead of maintaining the debug tracking linked list, guard bands, and canary fills. |
| Idle frame profiler short-circuit | `84e059828` | AGPL | `e8a7bc978` | Adopted | Return early in `profile_frame_begin`/`profile_frame_end` while profiling is inactive (`!profiling_enabled && !profiling_active`) instead of running a full section sweep every frame. |
| Mac & iOS release guest builds | — | Halo OG | `ccf7f8cff` | Written | Pass `--release` (`-DHALO_RELEASE`) by default in `tools/macos_build.py` and `tools/ios_build.py` (with `--debug-guest` opt-out) so Apple builds receive the same release fast paths as Windows, Linux, and Android release builds. |
| OpenGL black additive z-sprite discard | `c69962708` | AGPL | `f6a0ea3b5` | Adapted | For RGB-only additive z-sprite draws using the stock 1- or 2-stage particle tint on OpenGL/GLES, take `dFdx`/`dFdy` before discarding `t0.rgb == vec3(0.0)` and sample `tex1` with `textureGrad`. Packed into bit 1 of `coverage_alpha` (`XGPU_PS_ADDITIVE_ZSPRITE_BIT`) after `metal_capture_draw()` to keep `sizeof(struct nv2a_pixel_shader_key) == 260`, restricted to GLSL/GLES (`language != _shader_msl`), and additionally guarded on `!key->border_axes[1]` and `!debug.gpu_debug_texture0`. |
| Android Tegra GLES vertex negation | `8f7ce7315` | AGPL | `fe38a967d` | Adapted | Under `#ifdef HALO_ANDROID` and `!metal` in `nv2a_vsh.c`, emit negated vertex operands as `(vec4(0.0) - operand)` so Nvidia Shield TV / Tegra GLES drivers do not drop unary minus on swizzled skinning weights (`-v6.xxxx`). Desktop GLSL and native Metal MSL remain unchanged. (`android_chip.c` is absent locally.) |
| Android pre-15 system bars & cutout | `608412016`, `f05757209` | AGPL | `0211cd8fb` | Adopted | Call `setAttributes()` after updating `layoutInDisplayCutoutMode` and hide system bars via `WindowInsetsController` (plus legacy immersive flags) in `HaloActivity.onCreate` and `onWindowFocusChanged`. |
| Windows C harness executable naming | `7c18219e4` | AGPL | `cfe145c6b` | Adopted | Name compiled C harness binaries `case.exe`/`case` in `tools/harness/__init__.py` so test names containing `update`, `setup`, or `install` do not trigger Windows UAC elevation. |

Deferred or excluded from this Tier 2 pass:

- `f21ec642c` (drop `source/memory/zlib/`): **Excluded** — Halo OG actively uses `source/memory/zlib/zlib.h` in `expanded_cache.c`, `hud_hires.c`, and `update_install.c`.
- `03aa35e14`, `254fe4127` (batch desktop GL lens-flare visibility draws): **Deferred** — depends on OpenCE's fenced GPU visibility readback rewrite, which Halo OG does not use (`halo_flare_visibility.h`).
- `a3277d94d` (fewer draws and GL calls, ~890 lines across `d3d8_gl.c`, decals, widgets, and structure render): **Deferred** — requires a dedicated Metal + GL pass and visual verification.
- `21fcf49c7`, `6d4b02e14` (Android physical mouse capture): **Deferred** — Halo OG's plain Android build does not include menu pointer release (`platform_ui_pointer_set_active` / `touch_input.c`), so startup capture would trap cursors.
- `c2b8f4efa` (Android `clock_gettime` via bionic vDSO): **Deferred** — upstream carries an unmerged `revert-833-pr/clock-gettime` branch and Android hardware testing is unavailable here.

Validation on December 19 on branch `pfista/tier2-perf-platform` (Apple Silicon
Mac, local and unreleased):

- **Targeted fixtures:** `tools/test_release_build.py` (ASan+UBSan debug & release
  subtests for `debug_memory.c` and `profile.c`),
  `tools/test_additive_zsprite_shader.py` (ASan+UBSan desktop GLSL, Android GLES,
  19 fallback guards, ABI layout, and unchanged Metal MSL),
  `tools/test_metal_vertex_shader.py` (10/10 including native Metal compile,
  golden GLSL digests, and Android GLES subtraction negation),
  `tools/test_metal_pixel_shader.py` (15/15), `tools/test_metal_native_draw_state.py`
  (30/30 non-capture checks; 231 capture-gated subtests skipped without local
  captures), `tools/test_macos_renderer_build.py` (4/4),
  `tools/test_macos_service_imports.py` (2/2), `tools/test_linux_link_check.py`,
  and `tools.harness` execution on `fmod_fraction` (`case`).
- **Native builds and compile checks:** full native Metal Mac guest + host build
  with `-DHALO_RELEASE` (`tools/macos_build.py --build-only`, 1,468 guest steps +
  host link), `tools/test_macos_runtime.py --standalone` pass against the newly
  built release guest, Android GLES + `-DHALO_RELEASE` compile checks on
  `d3d8_gl.o`, `nv2a_psh.o`, `nv2a_vsh.o`, `debug_memory.o`, and `profile.o`,
  and local `/Applications/Halo OG.app` install verified with `codesign --verify --deep --strict`,
  `BuildInfo.txt`, and `GameDataPath.txt`.

Not tested in this pass: live builds or runs on Windows, Linux, Android (including
`HaloActivity.java` Gradle compilation and Tegra/pre-15 device checks), or iOS;
live in-game Metal/GL visual verification of additive z-sprite particles; and
retail Xbox comparisons.

### Codebase audit stability, matchmaking, rendering, and performance pass (December 19, 2026)

Halo OG-native bug fixes and performance improvements across six parallel
workstreams (`9d51086af..HEAD`), preserving original Xbox visuals, 30 Hz
simulation, stock defaults (`port_config.c` untouched), the 260-byte Metal
pixel-shader key ABI, and 0.7.x wire compatibility (`HALO_PORT_NETWORK_VERSION`
unchanged):

- **Apple / Native Metal stability, color fidelity & speed:** async-signal-safe
  16 KB write-watch fault state machine (`port/macos/host/host_memory.c`);
  transient missing/0×0 drawable skips without poisoning (`host_metal.mm`);
  synchronous iOS background Metal pause/drain (`host_main.m`, `host_controls.m`,
  `host_metal.mm`); `CAMetalLayer.colorspace = sRGB` to fix Display P3
  oversaturation; HUD/text/texture/program leak prevention + 4,096 visibility
  query cap fix (`d3d8_metal.c`); per-packet delta `validate()` overlay,
  copy-on-write backbuffer history aliasing, cached clear depth-stencil states,
  `framebufferOnly = YES`, live `async_submit` interpolation toggle, and vblank
  post-sleep clamp; Sparkle `didFinishUpdateCycleForUpdateCheck` quit-wait fix
  (`host_menu.m`); automatic `"Halo OG Local Dev"` self-signed local cert
  support (`tools/macos_build.py`).
- **Multiplayer P2P reliability, Tailscale candidates & Game Directory:**
  async DNS pool off `p2p_thread`, 1024-bit tunnel anti-replay window,
  immediate `ikcp_flush()` + `ikcp_check()` sleep bounding, overlapped
  STUN/MQTT startup with fast `ECONNREFUSED` detection, invite rotation on host
  exit/public-to-private switch, UPnP/STUN failure invalidation, Tailscale
  (`100.64.0.0/10`) & secondary LAN candidate advertising within the existing
  4-candidate wire cap, `xnet.c` port cache, Darwin loopback TCP buffer sizing,
  clean-quit listing withdrawal & persistent HTTP sessions, malformed directory
  entry skipping + version-filter-before-truncate, and Cloudflare Worker IPv6
  `/64` quotas, invite dedup, rate limits, and 2–3s edge cache headers (worker
  not yet deployed).
- **Split-screen UI & System Link scrolling:** fixed split-screen pause
  frame/text/spinner clipping across 1P/2P/4P 4:3 and 16:9 panes (`ui_widget.c`,
  `rasterizer_text.c`) and made the original 9-row Xbox System Link game list
  scrollable up to 73 games using existing 2-byte struct padding (`ui_widget.c`,
  `ui_widget_game_data_input_functions.c`).
- **OpenGL/GLES parity, Smooth Motion pacing & Windows CPU spin:** fixed
  desktop GL startup resize stuck at 480p (`d3d8_gl.c`, `sdl_platform.c`),
  Android GLES `copy_image` extension resolution and `early_fragment_tests`
  guards, Metal `nv2a_lit`/clip `w==0` NaN guards, GLSL `_mode_dot_zw`
  out-of-range discard, `xbox_textures.c` 1–3 byte OOB read, GL fence/UI
  minimize/64-bit serial/HUD eviction/program-cache flush cleanups, Smooth
  Motion post-load catch-up burst & duplicate `render_interpolation_frame_begin`
  fixes, vblank sleep clamp, and Windows `CREATE_WAITABLE_TIMER_HIGH_RESOLUTION`
  idle spin reduction (`win32_posix.c`).
- **Runtime, audio, map distribution & updaters:** removed Linux global
  `download_lock` across HTTPS transfers and hardened `posix_update.c`; fixed
  Windows relaunch `.old` cleanup race, folder writability check, cancel
  handling, and automatic proxy discovery (`update_install.c`,
  `release_discovery.c`, `win32_update.c`); fixed macOS launch map double-rehash,
  main-thread WAV stall, 128 MiB cap, and failed-download lobby hang; 256 KiB
  SHA-256 hashing, `xbox_files.c` exact-case fast path + bounce pool,
  symlink-ancestor download fix + FAT32 `rename` fallback, Timer Audio retry,
  XISO v5 header validation (`xiso.c`, `XisoExtractor.java`); main-thread SDL
  rumble deduplication, refcounted `host_sdl.c` handle reuse, `guest_thread.c`
  leak fix, ARM64 atomic sync fixes, bit-exact reverb onset/modulo speedup,
  `memory_watch` range coalescing, and `memset_pattern` word writes.
- **Documentation:** added player-facing `docs/setup-ios.md` and linked it from
  `README.md` (paired with `oghalo-website` iOS setup instructions).

Validation on December 19 (Apple Silicon Mac): 279/279 combined CI +
6-workstream unit/ASan+UBSan/Metal GPU tests passed, 13/13 Game Directory
Cloudflare Worker Miniflare tests passed, full native Metal Mac `-DHALO_RELEASE`
build (1,468 guest steps + host link) and `tools/test_macos_runtime.py --standalone`
passed, 13 modified C files compiled cleanly under Android GLES `-DHALO_RELEASE`,
and `/Applications/Halo OG.app` passed `codesign --verify --deep --strict`.
Not tested locally: live Windows, Linux, Android (including `XisoExtractor.java`),
and physical iPhone builds/runs, deployed Cloudflare Worker traffic, live
multi-machine playtest, and retail Xbox comparisons.

### Two-player online campaign prototype (December 21, 2026)

The requested [Online Co-op](online-coop.md) prototype is an exception to the
earlier decision to exclude online campaign play. It has a separate menu entry
and admission check. Stock local Cooperative Play, competitive System Link and
the 30 Hz simulation remain the baselines. The campaign uses the original pair
of starts, with one player on each machine. No campaign map edits were taken.

Review of OpenCE through `6761a8b30` for this feature only. The licence boundary
is `4b09168e`. Halo OG is AGPL-3.0-or-later.

| OpenCE commit | Era | Decision |
| --- | --- | --- |
| `8194c5a00` | CC0 | Partial. Adapt host script and AI ownership, distributed actor and object updates, campaign presentation, device events and engine hooks. Exclude the upstream menus, expanded party and vehicle rules, respawn changes for extra players and service or protocol rollout. |
| `8610b2837` | CC0 | Take authoritative moving door and elevator positions. |
| `087ca8a87` | CC0 | Take reliable structure BSP changes and readiness reporting so a guest loads the host’s section before receiving its world updates. |
| `8dad0c759` | CC0 | Take the horizontal rider correction on moving lifts. The host controls vertical movement. |
| `9d7436bd6` | AGPL-3.0-or-later | Defer gravity-lift logic for additional players. Verify the original pair on the lift. |
| `cdce33647` | AGPL-3.0-or-later | Defer the Pillar of Autumn blast-door workaround until a two-player reproduction warrants a change. |
| `d1fd2e25a` | AGPL-3.0-or-later | Exclude the configurable wipe policy. Use the local host checkpoint and refresh guest objects after the revert. |
| `508d75c6f` | AGPL-3.0-or-later | Exclude the upstream lobby flow. Return both players to the existing Halo OG pregame with the next mission selected on a win. |

## Desktop OpenGL lens flare visibility

Since `42256112`, Windows and Linux use the latest completed visibility test for each light and
split-screen view. Previously, reordering the lights or recycling a query slot
could give a hidden flare the sample count from a different light. The OpenGL
port now tracks which flare owns a slot and which GPU submission produced its
count. The original brightness and fade calculations still use that pixel count.
This adapts OpenCE commits
[`6f1a31d6`](https://github.com/cybersecurity/halo-ce-universal/commit/6f1a31d6f3ae15b0dbffa911839263b147ebb118)
and [`cdd43c65`](https://github.com/cybersecurity/halo-ce-universal/commit/cdd43c65feae9f13a3204917e083cc807941cfaa).

The regression fixtures exercise reordered lights, split-screen views, map
changes, and delayed query completion. Mac and iPhone read their own native
Metal visibility results. The iPhone's fractional occlusion correction
(`77a6e9b3`) handles a light partly covered by foreground geometry.

## OpenGL renderer

OpenCE's remaining OpenGL work from its CC0 era, taken on November 30, 2026:
the ten commits listed as open under
[Second pass over the unread commits](#second-pass-over-the-unread-commits),
which this section replaces for them. It reaches Windows, Linux and Android.
Mac and iPhone draw with Metal and do not compile `d3d8_gl.c`.

**None of it has been run on Windows, Linux or Android.** A Mac cannot run the
OpenGL renderer. What stands in for a run is described under each table.

### How OpenGL state is kept

Five speed-ups and one fix they are built on. Each draw still gets the
textures, samplers and vertex data it asked for; what changes is how many
OpenGL calls it takes to get there.

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| A stage's texture replaced by a later stage's | `61623e68d` | `c04dd9c09` | Adapted | A texture uploaded while a draw's four stages were being bound landed on whichever unit OpenGL had selected. If that was a stage already bound, that stage drew with the wrong texture for one draw, each time a texture was first used or uploaded again. The stages are now bound after all four are found. Not on the list of five; the one-call bind is built on it. |
| Sampler objects | `bf4d5d8fa` | `7cd6c5874` | Adapted | A sampler object for each sampler state, made once and bound, in place of up to nine parameter changes whenever a stage's state differs from the draw before. Past 384 states a stage's own sampler is set as before. Windows, Linux and Android. |
| Vertex array objects | `9c6ed2481`, with the formats and bindings of `197c19947` | `612a2bdb8` | Adapted | Windows and Linux: a vertex array object for each vertex layout, with the attributes of a stream sharing one binding. A draw binds its layout's object and repoints only the streams that moved. Android keeps pointing each attribute. |
| A declaration's vertex array | `1d3b8184c` | `aecd00232` | Adapted | Windows and Linux: each vertex declaration keeps the vertex array its draws last used, so the layout is not hashed at every draw. |
| Textures bound in one call | `ef6ea26fd` | `bb47e56bd` | Adapted | Windows and Linux: a draw's changed texture units are bound with one `glBindTextures`, and a draw with the textures of the one before binds nothing. That call refuses a texture name that was never bound, so the desktop texture cache binds a texture when it makes it. |
| The water's mip texture | `f876a526d` | `6bc720d59` | Adapted | The texture the water's ripple map is copied into is put together again only when one of its levels has been drawn into or cleared since. It was rebuilt at every draw of the water. The count that says so is kept in the OpenGL renderer, not in `xgpu.h` as OpenCE has it, so no file shared with Metal changes for it. |

Two things differ from before, neither a change to stock play:

- The texture fix corrects one wrong draw. It is a fault of the port, not of
  the Xbox.
- A vertex stream given with a stride of zero now gives every vertex the same
  element, as the NV2A did, where the earlier call read elements packed end to
  end. The game sets every stream with its vertex size, so this does not occur.

The water's texture could be stale only if a level's surface changed without
the renderer noting it. Every draw and every clear binds its targets in one
function, which stamps the color target; nothing else in the renderer writes
to a render target.

Validation: `tools/test_gl_state_cache.py` takes the production functions out
of `d3d8_gl.c` and runs them against an OpenGL that only keeps state: texture
units, sampler objects, vertex arrays, buffers with their bytes, and textures
with contents. It runs as the desktop renderer and as the OpenGL ES one, under
the address and undefined-behaviour sanitizers, and checks OpenGL's state at
every draw of long sequences: the texture on every unit, each sampler against
what Direct3D's state means, the bytes each vertex attribute would fetch
against the game's vertex memory, and the water texture's levels against
their surfaces. It also requires each saving (no parameter change for a state
seen before, one call for a moved stream, no copy for an unchanged texture),
which the code before each change fails, and eight deliberately broken variants
are each reported. The renderer compiles in the Android configuration on a
Mac, its desktop branches pass a syntax and type check against SDL's OpenGL
headers there, and the HUD shader validator runs the new sampler objects on a
real OpenGL ES context (ANGLE). The Mac guest's 1,463 objects and its image
are byte for byte the same with and without these changes, and the Mac game's
Pause walk passes.

Only a Windows, Linux or Android run can show: that each driver accepts the
calls (`glBindTextures`, `glVertexAttribBinding`, `glBindVertexBuffer` and
sampler objects made in the hundreds), that the picture is unchanged on a
real GPU, and how much faster a frame is. OpenCE measured the layout hash at
3.8% of the main thread on a Steam Frame; nothing here was measured.

### Visibility tests and OpenGL ES drawing

The game tests each lens flare for visibility and asks for the count at the
start of the next frame. These change when and how the count is read, and
which entry point OpenGL ES draws with.

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Flare counts copied at the present | `a27c205c3`, with the copy by name of `197c19947` | `5457e5c7c` | Adapted | Windows and Linux asked the GPU to copy each flare's count into the result buffer right after its test, which makes the GPU wait for that test, hundreds of times a frame in a level of many lights. Each bank of the fenced ring now has query objects of its own, and a frame's copies are issued together at its present. OpenCE issues them one present later still; that is not taken, because it would make every flare follow a count a frame older than today's. Counts are published under the same fence as before, so what a flare is drawn with is unchanged. |
| A slot for each flare on Android | `6f1a31d6`, `cdd43c65` (from November, after OpenCE's licence change; Halo OG's own version has been in since `42256112` for Windows and Linux, and this extends that) | `09709c811` | Extended | Android now gives each flare its own test slot and says which test a count is from, as Windows and Linux do. The Xbox's scheme, a flare tested at its place in the frame's list, is right only while a count is read before the next list is made. Mac and iPhone keep it: Metal's counts are exact. |
| Flare counts on Android without a wait | `3ddec6392`, `81be9a5df`, `76b1898ee` | `9aa4d2193` | Adapted | Reading a count stopped the CPU until the GPU had caught up: a blocking read of the counter buffer on OpenGL ES 3.1, a spin on an unfinished query on 3.0. The GPU now copies the frame's counters into a snapshot at its present (after the barrier 3.1 asks for), or keeps a query for each of the frame's tests, and the CPU reads them two frames on, when that frame's fence has passed. `76b1898ee` is taken in another form: as written, a count on a GPU that is always a frame behind would never arrive. |
| Base vertex on OpenGL ES 3.0 and 3.1 | `dc9b842ce` | `aee87561e` | Adapted | Indexed draws use `glDrawElementsBaseVertex` through `GL_EXT_` or `GL_OES_draw_elements_base_vertex` where the context lists it, instead of rewriting and uploading their indices at every draw. Guarded by `HALO_ANDROID`; OpenCE's `HALO_GLES` does not exist here. |

One of these changes what is drawn, on Android only: **a lens flare's
brightness follows a count two frames older than before** (33 ms at 60 frames
a second). A flare coming into view starts to brighten two frames later, and
one going behind a wall starts to fade two frames later; the steps a tick are
the same. Before, the count was exact and current, and the price was a CPU
stopped every frame for the GPU, half the frame rate on drivers that queue
frames in OpenCE's measurement. Windows and Linux have drawn from the latest
finished count since `42256112`. Each flare still gets its own count: without
the slot for each flare, a late count lands on whichever flare has that place
in the list by then, which `tools/test_desktop_flare_visibility.py` shows on
the game's own code (a visible flare put out by a hidden one's count).

Validation: the flare fixtures (`tools/test_desktop_flare_visibility.py`, in
the Linux and Windows jobs) give every query its own count, refuse a copy
from a query a test is running on, and require that no flare's count is
copied before the present. `tools/test_visibility_queries.py` runs the
OpenGL ES code against a GPU that runs behind the CPU
(`tools/gles_visibility.c`): every result must be its slot's own count from
the frame the ring last let go of, with its test's number, the same whether
the GPU is behind or keeping up, and nothing may be read before the GPU has
finished it. `tools/test_gl_state_cache.py` follows every index of indexed
draws to the bytes of the game's vertex, with a base vertex and with
rewritten indices, and checks which entry point is chosen. Eight broken
variants are each reported. The Android host's file passes a syntax check
against the OpenGL ES headers; the NDK compiles it in CI. The Mac guest's
image is byte for byte the same with and without these changes, and the Mac
game's Pause walk passes.

Only a device can show: that the counts arrive (a flare that never brightens
would mean they do not), how much frame rate the missing wait gives back,
that an OpenGL ES 3.0 or 3.1 driver draws correctly through the extension
(the log line "OpenGL ES ... base vertex 1 (...)" says it is in use), and on
Windows and Linux whether lens flares still cost frame rate in a level of
many lights. If they do, issuing the copies a present later, as OpenCE does,
is the remaining step.

## Grenade and airborne turning

Halo OG selectively adapts the turn-during-throw condition from OpenCE
`abae0d09`, the airborne condition from `69863af7`, and the network agreement
rule from `fc247a81` in `d9043136`. These affect simulated aim. The host can enable both for
eligible player bipeds with **Player Turning → Follow Aim** before a match.
Stock uses the Xbox rules. Since `3ca81ef5`, the optional desktop Direct Camera follows current
player facing independently of the body’s animation limits. See
[Player turning](performance-options.md#player-turning) for testing.

## Experimental powerup replication

`network.experimental_powerup_sync` is an opt-in local experiment, default
false, for off-host camo/overshield rest-state reception and the host's periodic
resting-object refresh traversal. The previous behavior remains selectable.
It retains host gameplay authority and existing packet fields; multiplayer
validation and original Xbox comparison remain pending. See
[scope, testing and rollback](experimental-powerup-sync.md).

## Authored original weapons in converted community maps

The reviewed `og-multiplayer-v5` conversion profile can explicitly select
`weapon_placement_policy: authored-default`. A verified, compiled map capability
preserves authored original Halo 1 weapon placements in Normal, No Grenades,
Uncut and All weapon sets. This is a community compatibility departure from the
retail rule that substitutes a Rocket Launcher for a registered Flamethrower.
Every restricted weapon set retains the complete original remap behavior.
Retail maps and profiles selecting `engine-native` retain the original rule.

The inert `__native_policy/authored_weapon_placements_v1.string_list` marker is
rooted through the Xbox multiplayer Soul collection. The runtime validates its
exact version payload before enabling the capability and resets it on map
unload. The converter verifies original weapon lineage, unchanged placements
and registry, and compiled marker residency. It records substitutions and the
required runtime capability in the builder report. All participants using this
map policy need a Halo OG build supporting that capability.

Source and offline production-function fixtures cover map capability lifetime,
marker validation and weapon-set remapping. This does not establish gameplay
or mixed-build network validation.

## Optional sound audience

Movement and weapon equip/switch sounds offer Normal, Just Me and Silent.
Normal retains the original sound mix and is the default for custom rules;
Just Me retains the acting player's feedback while suppressing those events
for other audio listeners. Silent retains the earlier mute for all listeners.
These are explicit host-selected departures from original audibility rules.
The optional Pro preset selects Just Me. Sound occurrences keep their authored
samples, effects, RNG consumption and weapon timing. Pickup chimes retain their
existing local-only feedback. Offline ownership and listener fixtures do not
establish gameplay listening results or retail parity.

## Protocol compatibility

Halo OG is its own multiplayer network: Halo OG builds play with Halo OG
builds. Interoperability with OpenCE (formerly cybersecurity) clients and
discovery services was a goal until November 19, 2026 and no longer is. By
upstream `307a42ee` (November 16, 2026) OpenCE had moved from protocol 11 to 44,
adding co-op, new modes, dedicated-server and admission changes. The later
two-player campaign prototype uses an isolated discovery value and its own
join handshake. It leaves competitive discovery and gameplay on 20007.
Halo OG does not follow those versions. Its network version is its own:
20000 plus the release line of the product version, currently **20007** for
0.7. Versions 1 to 11 were shared with OpenCE, so Halo OG v0.5.2 and
earlier, and every OpenCE build, are a different version; a client names the
mismatch and does not join.

**The product version states which builds play together.** While the major
version is 0, builds with the same minor version do: every 0.7.x. From 1.0,
builds with the same major version do: every 1.x. The release line is the
minor version before 1.0 and 100 times the major version after it, and the
game refuses a host on another line, naming both releases. The rule for
changes follows from that:

| Change | Version to raise |
| --- | --- |
| Anything machines must agree on: what they send each other, or simulation behavior | Minor before 1.0, major after |
| A feature that works when only some machines have it, such as a host option an older client can join while it is off | Patch before 1.0, minor after |
| A fix that other machines cannot observe | Patch |

`HALO_PORT_NETWORK_VERSION` follows `HALO_OG_VERSION` and is never raised on
its own; `tools/test_network_v11.py` fails when the two disagree. A change of
the first kind waits for the next release line instead of shipping in a patch.

Review upstream networking fixes individually and
port one when it improves Halo OG's own protocol. Keep Halo OG hosting defaults
original. [The interoperability review](network-interoperability.md) is
retained as the historical protocol-11 audit.
Game-discovery UI requires a user check-in before implementation and should map
to original Xbox-style Multiplayer/System Link menus; upstream's PC-style
server browser UI is not adopted.

Versions 20006 and 20007 send what protocol 11 sent: host authority, 30 Hz
simulation and the 28-byte PC options record, with no new prediction or
transport algorithm. 0.7 is a new line because machines must agree on what it
changes in the simulation and in what a joiner assumes, not because the
messages changed: a joiner's copy of a unit starts without grenades, an item
keeps its resting surface on very large maps, and a host admits 32 players. Halo OG hosts original-rule defaults. A client refuses a settings
record carrying an option it does not implement (radar players, per-team
vehicle sets, custom loadouts, unknown weapon sets, or an invalid value) before
the record can precache a map or change state. Valid host-authoritative values,
such as a time limit or friendly-fire mode, are accepted. From October 4 to
November 19, 2026 that check was switched off for mixed-host testing with
upstream builds; it is enforced again. See
[host settings compatibility](host-time-limit-compatibility.md).

Protocol/version and PB capability checks, packet reassembly, machine/player
counts, difficulty, map-name and map compatibility checks remain enforced
before the received settings can change state or start precaching. Use matching
Halo OG builds and map revisions for the baseline playtest.

PB capability flag `0x04` is separate from the in-progress flag `0x02`.
Options-off games advertise the stock version, 20007; enabled PB games advertise
it with bit 15 set (`0xCE27`) and require supporting peers. Input Delay: 33ms also requires peers that confirm
the delay capability; older PB builds cannot join an enabled-delay match.
Builds on version 11 or earlier must update.
See [networking](../port/linux/NETCODE.md), [Performance Options](performance-options.md)
and [playtesting](playtesting.md) for implementation and player guidance.

### Overshield drain audio

The reconstructed local drain (`c8d001ee2`) lowers the shield and calls
`hud_tick_shield` with the same loss. This keeps passive decay out of the
original HUD's vitality-decrease damage cue. Distributed clients introduced
by `8fcfe9e65` skip that local shield update and previously replaced vitality
without its HUD compensation, causing harmless Overshield decay to play
`shield_hit`.

The correction restores that compensation for local client HUDs using the
existing host tick and packed vitality/damage values. It accepts only a
same-unit interval of at most one second whose loss matches the original
per-tick float drain within the existing packing interval. New damage markers,
explicit damage aftermaths, charging transitions, independent vitality changes
and ambiguous losses retain damage feedback. Packet contents, version, host
authority, damage amounts and the 30 Hz simulation are unchanged.

Production-function fixtures cover complete local/client drains, quantized
snapshot intervals, real and repeated hits, event ordering, final depletion,
split-screen isolation and reset/sentinel handling. Sub-quantum damage whose
aftermath is also lost cannot always be distinguished from decay with the
existing protocol. Host/solo decay is quiet in those fixtures; the reported
host/solo sound still needs a runtime reproduction and is not established as
fixed by the client correction.

### Network checks

Three OpenCE fixes to what a host checks and how internet play connects,
taken on November 30. They were listed above as read and still open; this is
where they stand now. None changes what machines send, so the network version
stays 20007 and every 0.7 build plays with them as host or as client.

| Area | Upstream | Halo OG | How | Decision |
| --- | --- | --- | --- | --- |
| Grenade damage reports | `de5206064`, `792711ca5` | `673885a16` | Adapted | A joined player's game reports what its grenades hit, and the host took those reports from anyone who held a grenade, as often as the rate limit allowed. A modified game could deal grenade explosions without end from one grenade it never threw. The host now pays for each explosion with a grenade: one it saw the player throw, or one its copy of the player still holds, which it then takes. |
| Internet play after a stop | `0a5a235f5` | `e7a7a2099` | Adapted | After the game was suspended or the Mac slept, each broker connection was closed as a failure and tried again 30 to 60 seconds later, so an invite reached nobody for that long. The game now notices a wait that lasted too long, asks for its public address again and reconnects every broker at once. |
| A banned machine's join | `2db317436` | `c51e49619` | Adapted | A machine in `bans.txt`, or dropped for cheating, that joined again was told the game had closed. It is refused with the code the host already used when it dropped the machine. OpenCE's vote kick hunk is left out. |

What a mixed game does:

| Change | A 0.7.0 game joining a host that has it | A game that has it joining a 0.7.0 host |
| --- | --- | --- |
| Grenade damage reports | Sends the reports it always sent. Each explosion is dealt once against a grenade the host knows of. | The 0.7.0 host checks as before. |
| Internet play after a stop | Nothing to see: the change is inside one machine. | The same. |
| A banned machine's join | Is sent code 6, kept out, which it already reads, and shows its general "could not join" message in place of "game closed". | Is sent code 5 as before. |

The grenade check is the one that could refuse a fair hit, so it differs from
OpenCE's in two ways. OpenCE takes grenade damage only from a throw the host
saw. A joined player's own throw is shown at once and reaches the host a
moment later, so the host sees none when it had the player killed first. In
the matches below that was 5 of 63 throws at a 300 ms round trip and 1 of 60
at 100 ms. A button press lost on the way, or a player staggered on the host
first, would do the same. Halo OG pays for such an explosion with a grenade
the host's copy of the player holds, or held when it died: the most a player
can deal is still the grenades the host gave them. OpenCE also remembers an
explosion for one tick. One reliable message holds 37 reports and a single
explosion made 32 in a two-player match, so a larger one arrives in two
messages, perhaps on two ticks. Halo OG remembers each explosion for three
seconds, with what it hit.

Each way a fair report reaches the host, and what pays for it:

| Case | What pays |
| --- | --- |
| Thrown, bounced, rolled | The throw the host saw, for ten seconds from the throw. |
| Stuck to a player | The same. The blow to what it sticks to comes after the explosion, at the same point, and belongs to it. |
| The thrower died before it went off | The throw, which the host keeps for a dead player. |
| The thrower died as they threw, was staggered on the host first, or the button press was lost | A grenade the host's copy holds, or held when it died. Seen in the matches below. |
| A plasma grenade's delay | Within the ten seconds. In 386 explosions a frag typically went off 1.7 seconds after its throw and a plasma grenade 2.9; the slowest took 3.4. |
| One explosion setting off another | Not in multiplayer: the game sets off grenades on the ground only in the campaign. Each thrown grenade is its own throw. |
| The thrower left the game | The host deals that grenade's damage itself, as before. No report is involved. |

Still refused, and judged right: a second explosion from one grenade (a
player whose missed throw gave them the grenade back and who threw it again),
and what a grenade hits at a point before it goes off when the host did not
see the throw. A grenade that goes off more than ten seconds after its throw
is refused unless the player still holds one, as it was before.

Validation. Each fix has a fixture built from the game's own functions, and
each fixture fails with its fix taken out or with a deliberate fault put in:
`tools/test_grenade_reports.py` (every row of the table above, and the cheat),
`tools/test_p2p_resume.py`, `tools/test_banned_join_refusal.py`. They run
locally ([validation routes](building.md#validation-and-contribution)), not
in CI, which keeps a short list.

Two copies of the game on one Mac, joined by invite, played 1v1 Slayer on
Wizard, five or six minutes a match. Bots threw a grenade every 1.6 to 3
seconds and changed grenade type, and the host killed the joined player
every 6 or 12 seconds. The logging that counted this is not in the tree. The
joined player's reports the host refused, of all it sent:

| Match | Without the fix | With it |
| --- | --- | --- |
| No added delay | 0 of 566 | 0 of 345 |
| 100 ms round trip | 1 of 446 | 0 of 335 |
| 200 ms round trip, 3% of datagrams lost | 0 of 367 | 4 of 496 |
| 300 ms round trip, a kill every six seconds | 2 of 705 | 4 of 664 |

Every refusal, with the fix and without, was of a target the host had already
removed when the report came: one blast each time, of two objects in the rows
with 4. That check is not changed here. None was for want of a grenade. An
earlier build of the same check played four more matches, with 1 refusal of
that kind in 1,738 reports. A held grenade paid for five explosions the host
saw no throw for, 77 reports that OpenCE's check would have refused. No
explosion's reports came on two ticks. A host with the fix and a joined game
without it, and the reverse, each played a match with nothing refused for
want of a grenade.

Internet play was checked on one Mac: a host stopped for 150 seconds
(`SIGSTOP`) loses its game, as before, and hosts again; a second copy of the
game then joined by the same invite 31.4 seconds after the host continued
without the fix and 10.1 seconds after with it. The fixed host logged the stop
and asked for its public address again. A banned machine's rejoin, also on one
Mac, was told code 5 by a host without the fix and code 6 by a host with it,
and a joining game without the fix read the 6.

Two Macs, an M5 Max and an M1 Max, then played six matches against each
other by invite, each hosting three, on the merged code with added logging:
on their network as it is, with 100 ms added to the round trip and 3% of
datagrams lost, and with 300 ms added and a kill every six seconds. The hosts
refused 8 of 2,159 reports, all for a target the host had already removed
when the report came, and none for want of a grenade. In the two harshest
matches the host never saw 13 of the joining player's 128 throws. Ten of
those explosions hit something and were paid for from held grenades: 112
reports that OpenCE's check would have refused. Both machines ended every
match with the same score, with no assertion or fault in either log. The
logs and scripts are kept with the adoption research notes
(`opence-netcode-checks-2026-11-30`).

Not done, and needing two networks or people:

- A grenade match between machines on two different networks, and one played
  by people. The Macs above shared a network and were played by bots. The
  host's `debug.txt` says when a grenade went off where it saw no throw, and
  when it refused a grenade's damage for want of a grenade. A playtest with
  no "is refused" line is the result wanted.
- A real sleep and wake, and an iPhone left in the background. On Linux the
  clock the game reads stops while the computer sleeps, so a sleep is not
  noticed there. On iPhone, iOS can take back the sockets of a suspended
  app: the brokers are connected anew, but the tunnel's own socket is not
  made again. OpenCE's author fixed that in a build of their own; no commit
  from OpenCE's CC0 era holds it, and it would have to be written and tested
  on a device.
- A host that is stopped for long loses its game on any build: its own
  connection to itself times out. That is not changed here.

Not taken: `767a4edb0`, which adds two flag bits to the object states so
that a vehicle's lights follow the host's. A 0.7.0 game ignores the bits, as
host or as client, so it breaks nothing in a patch, but it does add to what
machines send. In Halo OG it would reach only vehicles' lights, since a
living player's unit is not sent as an object state, and the game turns unit
lights off with more than four players or four or more vehicles on the map.

## Optional competitive features

The October 5 meeting-feedback implementation adds an explicit Hardcore
precision rule, default Off, independent of Stock/Practice aid presets. It
changes pistol/unscoped-sniper initial spread and retains maximum spread,
buildup, recovery and firing RNG calls. Precision Spread also applies the
requested PB beta 2.1 pistol aim-reticle offset `(1, 1)` while drawing the
original pistol HUD, including converter-owned stock copies. Stock placement
returns when the option is off; custom HUDs, authored nonzero offsets and zoom
overlays are preserved. This is an optional competitive correction, not a
change to the original Xbox baseline. Enabled matches require peer support
and a host acknowledgement; active match rules are locked. Local map filters
do not restrict joining, and Join In Progress defaults On to retain the prior
host behavior. These are requested options, not reference-Xbox corrections.

The original pistol reticle sprite is 28 by 28 texels, with aiming ticks at
`(13, 13)` and a draw center at `(14, 14)`, supporting the single-view `(1, 1)`
correction. Production draw fixtures cover both bitmap paths, rule gating,
converted tag identities and immutable map tags. In-game aiming still needs
validation; split screen halves reticle size while keeping integer HUD offsets,
so exact split-screen alignment is not established by these fixtures.

Camo: Normal / Hardcore is a separate requested gametype rule, default Normal.
Hardcore neutralizes the interpolated active-camouflage RGB tint in the shared
OpenGL and native Metal draw paths; refraction, visibility, duration, reveal and
regrowth retain their existing behavior. Campaign remains unchanged. Saved
variants use a version-2 extension only when Hardcore camo is selected, and
enabled matches require camo capability confirmation from every player.

The requested pistol hollow-metal effect and dirt-only overshield material
changes are intentional content refinements of retail quirks. Loaded native
tags are changed selectively; source caches and custom authored effects remain
intact. See [the meeting implementation record](meeting-fixes-2026-10-05.md)
for exact boundaries, evidence and remaining work.

Performance Options permits host-selected match timers, timer announcements,
spawn markers, silent movement/weapon-ready sounds, fixed 33ms input delay
and Hardcore precision spread and camo.
All modifications default off; sounds default Normal. Timer audio/display
preferences are local. These limited
options do not authorize other Performance Build mechanics, weapon changes or
a different tick rate. Original PC v7 caches remain unsupported.

## Defaults and comparison profile

At the user's request, native Split Screen and System Link hosts may explicitly
start a match with one joined local player, including a team game with only one
team occupied. The existing **START GAME** action begins the normal countdown.
This is an intentional extension to original Xbox lobby rules, selected by the
host's action each match. Waiting alone still leaves the countdown stopped;
normal automatic countdowns and two-team requirements for multiple players
remain in place. System Link uses the existing Join In Progress setting for
later arrivals. The lobby retains its original widgets, fonts and countdown,
with a short solo-start directions prompt.

The production-function fixture `tools/test_solo_multiplayer_start.py` checks
solo and team countdowns in both modes, host request authorization, readiness,
pause and precache gates, the start-message transition, and the unchanged
legacy two-player requirement; it does not establish native gameplay or Xbox parity.

Local Mac validation passes 42 focused network tests, the dual-renderer build
and strict app-signature verification. Isolated native UI playtests on Battle
Creek/Slayer observed one-player lobbies remaining idle, then the existing
START action beginning 10-second Split Screen and 30-second System Link
countdowns and spawning into gameplay. Both instances exited cleanly. Evidence
is in `build/macos/solo-multiplayer-validation/runtime/result.json`; physical
controllers, cross-platform late joining and reference-Xbox comparisons were
not exercised by these runs.

Controller settings offer **Menu Repeat: Original / Faster** as an intentional
local UI preference. Original retains the reconstructed 250 ms cadence and its
existing event-queue and stick-edge behavior. Faster moves once immediately,
waits for a 500 ms hold, then repeats every 100 ms for arrows, D-pad directions
and sticks in menus and the on-screen keyboard. Its separate keyboard edges
preserve discrete taps; release, stick neutral or a new stick direction resets
the hold timer. It defaults Original and applies only after Accept, with no
simulation, gameplay-button or network-rule change. See
[menu repeat](menu-repeat.md) for the option and validation boundaries.

Since 0.7, at the user's request after the November 2026 player meeting, a new
installation uses the enhanced picture: `display.interpolation` and
`display.high_res_hud` are `true`, and `display.render_height` is `0` on Mac,
Windows and Linux (the display's own resolution, in fullscreen or a window;
before 0.7 the Mac drew 480 lines and Windows and Linux drew 480 lines in a
window). This is the one deliberate exception to "options default to the
original": players compared the 480-line, 30 FPS default with other builds and
read it as a worse port. It changes only what is drawn. The original Xbox
picture remains selectable in Video and in
[the comparison profile](../port/macos/profiles/xbox-ntsc.toml);
`display.direct_camera` stays `false` on Mac, Windows and Linux (the Mac shows
it as a Controller row), and the simulation stays at 30 Hz. The iPhone starts
at Native resolution with a 60 FPS limit. Both iPhone and iPad enable
asynchronous Metal submission to overlap rendering with the next frame.
The Mac keeps synchronous submission by default. Video still offers 480p and the
original 30 FPS presentation. On the iPhone Direct Camera has a
Video row and defaults to on, at the project owner's request (November 26,
2026): with Smooth Motion the view otherwise trails the sticks by up to two
ticks. It changes only where the view points; Off restores the blended view.

`display.detail_distance` goes with the resolution. The Xbox's level-of-detail,
shadow and particle cutoffs are sizes in 480-line pixels, chosen so a change
happens where that picture cannot show it. By default the cutoffs now follow
the lines actually drawn, up to three times the Xbox's distance, so a native
picture hides the changes as the Xbox's did and a 480-line picture is exactly
the Xbox's. The ten-unit range of footstep and impact effects is unchanged
because those effects carry sounds.

The game writes every setting into `config.toml` at its default, so a changed
default alone would never reach an existing player. A file with no
`display.defaults_revision` that still holds the 0.6 value for every one of
those settings moves to the new defaults once. A file that changed any of them
keeps all of them, as does a tool profile that names only some.

At the user's explicit request, Video exposes optional replacements as
**Asset Quality: Original / Upres**, with Upres as the default since 0.7. Native Metal now
supports the same optional assets as ANGLE, including meter coverage blending.
These are hand-authored PC-derived reconstructions in Xbox layout, not a new
stock-artwork baseline. Upres also enables font substitutes and 34 menu title
images from the selectively ported upstream font work. Menu layout/navigation
and postgame panel artwork remain original. Original mode and unsupported-text
or localized/modified bitmap fallbacks remain available. See
[asset provenance and comparison](high-resolution-hud.md).

### Native Metal presentation experiment

Local commit `1dc7043f58b6a1d9a2be3fb02ae9bb7e66db88de` adds optional pre-HUD world
anti-aliasing. Decision: adopt for testing on `codex/metal-renderer-poc`, with
`display.anti_aliasing="off"` as the native default. The opt-in `"fxaa"` mode
intentionally changes world edge pixels and subsequent frame-history colors.
It preserves the authored textures, geometry, shaders and HUD assets, and the
original 30 Hz simulation. This permits a native-resolution smoothing comparison
without replacing original artwork.

Validation: 185 targeted CPU tests, 103 isolated GPU readbacks and 15 atomic
rejections pass. Off preserves all 378 ordered original replay checkpoints.
Eight bounded fullscreen profiles pass API validation and full-size captures;
timing observations range from 52.06 to 63.86 render FPS at 3600x2338, with
approximately 30 simulation Hz. The observations do not establish retail pixel
parity, a reliable isolated AA cost or sustained 120 FPS. See
[the experiment and evidence](metal-anti-aliasing.md).

Historical status at the AA checkpoint: experimental branch and draft PR #4,
pending review; the installed ANGLE app then retained its existing build. The
normal Mac app integration below supersedes that installation status. The
upstream reviewed-through and integrated baseline above remain separate.

### Native Metal in the normal Mac app

Mac and iPhone use native Metal. On Mac, old renderer preferences are ignored.
See [current renderer setup](metal-native-build.md) and
[GPU input validation and measurements](metal-performance.md#gpu-vertex-decoding).
The integration notes below describe the earlier ANGLE-default checkpoint.

Integration commit `b4f6ee72b85edaa11afb17647ce40b56398610be` bundles both Mac renderer pairs, with
ANGLE as the default and Native Metal as an experimental option. The original
**Settings → Game Settings → Video** menu and macOS **Settings…** share
`display.renderer` in the saves folder's `config.toml`. Native Metal reveals
resolution, FPS limit and anti-aliasing controls; VSync and Smooth Motion remain
available for both renderers. Renderer, resolution and anti-aliasing choices
apply on the next launch. Original assets, HUD and 30 Hz simulation remain
intact.

Validation: 124 focused CPU tests pass (the final run is recorded in
`build/macos/dual-renderer-tests-attempt1/execution.json`). Local dual build
`build/macos/dual-renderer-build-attempt1` and installation
`build/macos/dual-renderer-install-attempt1` both exited 0; strict codesign
verification passed. Native startup at 3600x2338, the four-row ANGLE and seven-row
Native Metal Video layouts, Cancel/Accept staging and saved choices, and macOS
pending-renderer status were visually checked. A focused isolated-copy check
confirmed macOS changes appear on reopening Video and restart switches in both
directions; the final native launch used a 3600x2338 drawable and exited 0.
`build/macos/dual-renderer-runtime-attempt1/result.json` binds those observations
and logs (SHA-256 `64d08cd250a28f3dab0b45a26839c4b366b77a66206096d2f0d0ffa4bace23cb`).
The test copy has its own app identity, isolated saves and no game URL handlers;
no unrelated multiplayer process was stopped. These functionality checks do not
establish full gameplay coverage, retail fidelity or sustained 60/120 FPS.
The prior AA GPU/replay proof remains a separate historical checkpoint.

Integration status: merged into main through [PR #4](https://github.com/pfista/halo-og/pull/4)
at commit `4dab1a0f6028e3ecd139d5a9be67c269011b7c65`, following user approval.
ANGLE remains the default; Native Metal remains selectable and experimental.
Release publication is pending separate authorization.

The merge preparation retains main's Controller and Multiplayer settings,
Original/Faster menu repeat, current invite handling and shared Apple service
imports alongside Mac renderer controls. Integration merge `b9ef6717` passes
166 focused renderer/settings checks (three platform-specific skips) and the
216-test desktop CI fixture suite (one platform-specific skip). Fixture fix
`24d3131f` removes the duplicate cursor enum that failed the previous Linux and
Windows jobs after their builds succeeded. These checks cover merge compatibility;
they do not resolve the newly reported tearing or establish new performance results.

After the merge, the delayed Windows CI build exposed a header omission already
present on main: shared input/menu sources could not find `controller_settings.h`.
Follow-up fix `4507185a` adds the existing-style Windows forwarding header and
extends the generated-search-path probe to every affected consumer. Both Windows
header tests pass, producing a real i686 MSVC COFF object and preserving Windows
CRT isolation. This build correction changes no gameplay or rendering behavior.

Windows URI registration follow-up `d5ea36de1e8cae23c16de5baf973da84de7c8c7d`
corrects a second compilation error: the production
`_CRT_NON_CONFORMING_SWPRINTFS` flag selects the older `swprintf` signature,
while the URI registration calls supplied a buffer size. The three calls now
use the explicitly bounded `swprintf_s` entry point and check formatting failure
before using registry paths or labels. The shared legacy CRT flag remains intact.
See [Microsoft's CRT signature documentation](https://learn.microsoft.com/en-us/cpp/c-runtime-library/reference/sprintf-sprintf-l-swprintf-swprintf-l-swprintf-l?view=msvc-170).

Validation: the 43-check invite, presence and Windows-header suite passes with
two native OS checks skipped on Mac. Both portable and native Windows URI fixtures
consume the actual build macro; the portable fixture models the old declaration
and exercises failures in all three formatting operations. A negative control
against the prior source reproduces all three size-to-format pointer errors.
The real Windows registry/launcher exercise remains in Windows CI. This correction
preserves URI names, Unicode executable paths and command quoting; it changes no
gameplay or Metal rendering behavior.

Use [xbox-ntsc.toml](../port/macos/profiles/xbox-ntsc.toml) with the existing
`HALO_SCREEN_WIDTH=640` override for an isolated 4:3 comparison. This 30 FPS
reference is separate from normal-play performance choices. Native maps can use
128 MiB disk caches; the original 22 MiB tag arena and Xbox build limits remain.

## Reconstruction target and validation

### Public System Link discovery

The October 4, 2026 integration adds Halo OG's own HTTPS directory in the existing
Xbox-style System Link list on all three desktop ports. It does not import an
upstream UI, alter simulation or gameplay packets, or add a gameplay relay.
LAN/private invites retain their original native paths. Public hosting is on
by default with a config opt-out; a different compatible HTTPS directory can
replace the default. Upstream-only MQTT discovery remains a separate adapter task.

The listing is display data. Joining uses the existing authenticated P2P peer,
matches its real advertisement by identity/address, then applies the existing
protocol and options checks. Fixtures cover those guards, expiry, deduplication,
timeout, and cancelled/stale events. A local Mac build and live host listing/
renewal passed. A two-instance invite match was not established; physical Mac,
Windows and Linux/NAT playtests remain necessary. See [discovery](system-link-directory.md).

### Native gameplay corrections

The native inventory receiver retains a spawn snapshot until its unit and
weapons exist. Weapon/slot/grenade changes use the existing reliable stream
after object creation; ammunition keeps its 10 Hz cadence. This corrects a
reproduced client ordering failure that otherwise waits for the next refresh.
It does not change loadouts or the original weapon-ready animation. A prolonged
host-side spawn delay has not yet been reproduced.

Teleports split native prediction history and clear pre-jump host prediction
anchors. Corrections following an actual scenario source/target pair restore
the original destination latch. Fixtures reproduce the doubled displacement
and immediate return trip, and preserve ordinary movement corrections plus
the original 0.5-unit trigger and 1-unit destination search.

Weapon creation and ready/equip request their projectile trail textures through
the existing nonblocking cache. A production-function fixture demonstrates
that a cold texture suppresses the first draw and that an early completed read
permits it. The reported first-shot visual symptom still needs physical
playtesting; an early request cannot guarantee immediate disk completion.

These are native integration corrections, with no wire-layout/version change
and no change to the 30 Hz simulation, trail tags/lifetimes, ammunition rules,
or original teleport cooldown. Regression fixtures run on Mac, Windows and
Linux; they do not establish reference-Xbox or cross-platform gameplay parity.

### Safe upstream reliability corrections (October 4, 2026)

The selective OpenCE port adopts loaded-map cleanup (`601a4c1f`), null-client
frame recovery (`7e00135d`) and only the invalid full-datum killer/assist guards
from `809408c6`. Valid-player credit, betrayal penalties and message behavior
remain covered by the existing production functions. Slot reuse, queue replacement
and weapon-pickup rule changes remain excluded.

Local commits: loaded-map cleanup `26654de7`; null-client recovery
`15fdbf00`; stale killer/assist guards are included in the commit
containing this ledger (`fix(game): ignore stale players in kill and assist scoring`).
The same 81 targeted tests pass again during October 5 commit preparation.

The three new production-function fixture suites pass 31 tests. They reproduce
the original stopped-map and missing-client failures with negative controls,
exercise deleted and generation-mismatched attacker references, and cover valid
scoring, load failures and consecutive transitions. Combined with the targeted
network, inventory, teleport and timing suites, 81 tests pass locally on macOS.
The new suites are also wired into Mac, Linux and Windows CI; those remote runs
have not been executed for this port.

In the October 4 pre-commit validation, the native Mac guest/app built successfully
and the installed app passed strict signature verification. The installed guest
hash matched the built guest and `BuildInfo.txt` identified the source as
containing local changes. An isolated 75-second native map-cycle smoke passed,
with one acknowledged transition from Prisoner to Chill Out, 3,660 rendered frames
and a clean exit. The two-instance LAN smoke exited cleanly without assertions,
but the client remained in discovery and no match started. Consecutive-match
network behavior is therefore unverified;
these fixtures and build results do not certify original-Xbox parity. Generated
evidence is under `build/macos/safe-upstream-*`.

### Native Metal packet-copy performance (October 5, 2026)

Decision: adopt on the local `codex/metal-performance-pass` branch. Payload
appends initialize alignment and trailing padding, then copy every payload byte,
avoiding the redundant full-payload zero write. Immediate packet ownership,
resource lifetimes, rejection behavior and all wire bytes remain unchanged.
The original assets and 30 Hz simulation are unaffected; ANGLE stays the default.

Validation: ten focused CPU tests pass. The actual ILP32 mocked-import fixture
passes 2,862 room/builder cases and 56 exact payload/padding cases. Its closure is
`build/metal-poc/payload-padding-ilp32-attempt1/closure.json`
(SHA256 `da8cab138eed341685b8140bfd157211a8f58525742556a540a5df4b2310d293`).
This verifies byte preservation and rejection boundaries, not achieved FPS.
Implementation commit: `08ef504a2f0e99289cd5d5ccdb6c324eccff3580`. It has not been
integrated into main or released. The upstream reviewed-through remains separate.

### Native Metal draw-pass performance (October 5, 2026)

Decision: adopt conservative reuse on `codex/metal-performance-pass`. Consecutive
blend-disabled draws share a pass only with identical attachments and no query.
Every original draw state is rebound; all non-draw operations, attachment
changes, queries, blended draws, packet end and failures close the pass. Full
atomic preflight, shader code and synchronous completion remain intact. Broader
reuse changed 384 captured color bytes and was rejected; blended draws retain
their original per-draw store boundaries.

Validation: the production ordered replay preserves all 378 color/depth/stencil/
query checkpoints and the coalesced 126-draw replay preserves all six final
outputs with Metal API validation. Proofs are
`build/metal-poc/performance-pass-ordered-frame-attempt2/comparison.json`
(SHA256 `4419afa815ed140d480dd192bede3a82d9e535272430ff7009fb5ee71db96c00`)
and `build/metal-poc/performance-pass-coalesced-frame-attempt2/result.json`
(SHA256 `4fbdb0c7661768bc9907df72ce894fed0f36c52736043d73ce8b0631eeafb313`).
The focused GPU fixture has 13,608 identical checkpoint bytes and reduces
32 passes to 25. The final union of targeted CPU suites passes 80 tests;
the production FXAA regression also passes all 103 readbacks with no failure.

The warmed headless A/B/B/A replay has 5.386 ms median host cost before and
4.006 ms after (25.6% lower), with exact final bytes in every run. This is one
captured 640x480 frame; baseline drift, gameplay packet building, presentation
and native-resolution performance remain separate. All ten subsequent
fullscreen comparisons passed in
`build/macos-metal/performance-pass-attempt1/matrix-attempt5/matrix.json`
(SHA256 `5ee5bb8bb61f94e81c4eba557da49575c7710551a91fc0527f616c86680b2395`).
At native 3600x2338, the stationary campaign opening averages 35.59 versus
38.98 FPS with VSync off and 34.48 versus 39.03 with it on. Solo Chill Out
averages 147.32 versus 153.71 uncapped/off and about 118.7 in both on runs.
The campaign reproduces long stalls; solo Chill Out does not reproduce the
multiplayer report. Both native hosts use the same new guest, so this measures
host pass reuse. ANGLE uses the much smaller original logical picture, and
stationary/audio-disabled runs exclude combat, traversal and input latency.
Earlier locked, launcher-identity and lost-focus attempts remain invalid. See
[measurement scope and reproducible commands](metal-performance.md).

The benchmark now freezes selected binaries inside a private app with a unique
bundle identifier, the selected executable name, no URL handlers and isolated
relaunch settings. This prevents activation from opening an extra primary Halo
copy. Host/guest bytes remain unchanged; whole-app signing is not claimed.
Launcher correction: `de52b60a7c5de19223de1ed5c2d4a74afe088b88`, with 16 focused
CPU tests. Later optional shader metrics preserve older log readers.

Implementation commit: `69deba4f697707d3ac36b6721e1629760d4fb6c0`. Integration remains
local and unreleased; ANGLE remains the default, and original assets, HUD and
30 Hz gameplay remain unchanged. This does not certify retail parity or sustained
60/120 FPS in the reported multiplayer/campaign scenes.

### Native Metal shader compilation reuse (October 5, 2026)

Decision: adopt on `codex/metal-performance-pass`. Reuse successfully compiled
functions only for identical source bytes, shader stage and math/invariance
contracts, within one Metal device/context. Packet-private candidates publish
after complete validation; ordinary rejection cannot publish them. Cache
allocation failure may change cache warmth, but not live resources, queries or
sequence state. Each cache is bounded by 256 entries and 8 MiB of source keys;
this is not a bound on driver code memory. Shared-stage cleanup retains other
live programs' warm pipelines. Shader text, draw order, resource validation and
synchronous completion remain unchanged.

Validation: the focused CPU/GPU proof passes with API validation and exact
controlled render bytes. The rebuilt real ILP32 ordered replay preserves all
378 attachment/query checkpoints, and the coalesced replay preserves all six
final outputs. Proofs:
`build/metal-poc/function-cache-ordered-frame-attempt1/comparison.json`
(SHA256 `9ff3b0db2d4e2b55eadda8e3119f912e2db1e458b9254ab51ee60ade6b76b42b`)
and `build/metal-poc/function-cache-coalesced-frame-attempt3/result.json`
(SHA256 `7a9c8bc41f6bef0c1162926557de06364245cc5beaf64cf4ddc18c5931e8bc15`).
A four-run campaign A/B/B/A avoids 316/400 and 356/440 reported compilation
requests. Run FPS is 30.52, 38.17, 42.69 and 43.92; substantial baseline drift
prevents a precise causal FPS claim. Long hitches and the 60 FPS goal remain.
See [contracts, proofs and timing scope](metal-function-compilation-cache.md).

Implementation commit: `fca76d55c8e3b7e576abc9d677a674d25ec9a845`. Local and
unreleased; ANGLE remains the default and original assets/gameplay are preserved.

### Coherent catch-up interpolation (October 5, 2026)

Decision: correct a shared ANGLE/Metal Smooth Motion timing mismatch. Object
snapshots are captured every simulation tick, while camera samples are captured
on rendered frames. After a frame advances several ticks, their endpoint pairs
span different durations. The current-tick fallback now applies to camera,
object nodes, first-person pose and shader time together, persists across
zero-tick frames, and resumes normal blending on the next tick. First/reset/
re-enabled frames seed current raw nodes without advancing gameplay. Internal
unsigned tick comparisons handle wrap. No camera cadence, assets, settings or
30 Hz simulation changes are introduced; Smooth Motion off keeps raw rendering.

Validation: 11 focused CPU tests compile the production interpolation unit and
object accessor with 32-bit-normalized counters and ASan/UBSan. A negative
control reproduces the camera/object separation. Tests cover tracking across
1/2/1/3-tick gaps, zero-tick frames, resets/toggles, cuts, teleports, direct
facing, network corrections and wrap. The final targeted CPU union passes 94
tests at the initial motion implementation, increasing to 95 after the
benchmark's explicit interpolation setting. Runtime confirmation of the
reported Pelican jump remains separate.
During fallback, a new camera cut may wait for the next advancing tick; see
[presentation tradeoff and test scope](render-interpolation-catch-up.md).

Implementation commit: `19743f0a33363c3db4d82e1f43cffde28f98bf62`. Local and
unreleased; this fixes the optional interpolation path rather than establishing
retail cinematic parity. Upstream reviewed-through is unchanged.

### Performance pass merged-main build (October 5, 2026)

Local source `7ad3151071a23565ae38d41b9de1ddda6519558e` merges main into
`codex/metal-performance-pass`; it does not merge these changes into main or
publish a release. The dual Mac build, all 95 targeted renderer/motion CPU tests
and 36 main compatibility tests pass. Installed signature, BuildInfo source and
ANGLE/native guest hashes match. The initial personal settings checksum changed
during installation; that comparison is retained as failed rather than claimed
unchanged. The isolated content tests leave the current personal settings intact.

All four installed original B30 content checks pass: each renderer with Smooth
Motion off/on, original map hashes, advancing native ticks/draws, API validation
and clean host/guest exits. Matrix:
`build/macos-metal/performance-pass-attempt1/final-motion-content-smoke-attempt1/motion-content-smoke.json`
(SHA256 `b1791f4ba8c8e2a42609b9c518e8873f8a26ae6f16bc738c3ba23238b6fb5edb`).
These are bounded loading checks with no foreground, FPS, visual-motion or
retail-parity gate. A preceding motion timing attempt lost foreground and remains
failed, with its timings discarded. Full-resolution campaign 60 FPS, reported
multiplayer Chill Out drops and visual resolution of the Pelican jump remain
unverified. ANGLE remains the default; the original assets and 30 Hz schedule
remain intact.

### System Link teammate split-screen prototype (October 6, 2026)

At the user's explicit request, a host-selected **Team Split Screen** option
appears in the authored gametype Rules menus when Team Play is enabled. It
defaults Off. The native presentation adds one camera-only, living, on-foot
remote teammate view for machines with one real local player. Input ownership,
30 Hz simulation, hit authority and network scheduling remain unchanged; it
uses already received unit state, including the existing 5 Hz scheduling tier.
The prototype adds no camera packets or network capability and carries the
host's setting in unused upper bits of the existing complete game variant.

This is an intentional presentation departure, not an Xbox fidelity correction.
The teammate pane omits weapon hands, HUD, zoom, camera effects, atmospheric fog
and weather. Audio remains the real player's audio, and distant effects remain
limited by the existing local visibility coverage. Off retains the ordinary
HUD count and rendering paths. Matching prototype builds are needed for every
participant to see teammate panes; older builds ignore the option.

Compiled fixtures validate target restrictions, stable player/controller
ownership, staged menu accept/cancel, rule-byte preservation and renderer
isolation, including GLES/Metal/retail defines with ASan/UBSan. A local ANGLE
four-process 2v2 enabled session and Off control passed, with all eight clean
exits and all role screenshots inspected. The final HUD build also passed an
enabled Native Metal four-process 2v2 session. This does not establish separate
machine LAN/WAN performance, smooth 5 Hz presentation or retail parity.
Local and unreleased. See [prototype behavior and validation](teammate-split-screen.md).
No upstream baseline or reviewed-through revision changes.

### Original target

The executable target is Xbox build **2342**, `cachebeta.exe`, SHA-256
`4cc87b45f721270392a96f1674ed2b5cd4a7bb4355faeab4531d1cf1884d9520`.
The original data baseline is USA NTSC cache v5 build **2276**,
`01.10.12.2276`. These are different identifiers.

Matching an Xbox executable and reproducing its feel on native ARM/x86 require
different evidence. Physical controllers, reference-Xbox comparisons,
campaign/save coverage, multiplayer timing and cross-platform play need runtime
validation. Compilation, cache hashes and short smoke runs alone do not certify
retail fidelity. Use repeatable timing measurements and isolated saves; keep
generated evidence outside the source tree.
