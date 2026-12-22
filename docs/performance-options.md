# Performance Options

Performance Options provides explicitly selected multiplayer practice aids: an
elapsed match timer, spawn markers, timer announcements, and optional silent
movement or weapon equip sounds, plus optional **Precision Spread: Off / On** and
**Camo: Normal / Stronger**.
All optional rules and aids are **off by default**.
The host also selects **Input Delay: Off / 33ms** before the match. It is
independent of the practice aids and applies to every player.

## Game type editor and pause menu

In **Multiplayer → Edit Gametypes → select a game type**, **Performance** appears
below **Indicator Options**. The submenu is titled **Performance**.
Its native game widgets use the existing menu fonts, navigation and help text.
Choose a preset or change the options individually. Game-type selection cards
show **Performance: Pro** for the Pro preset, **Camo: Stronger** for stronger
camo, **Precision Spread: On** for precision spread, or **Performance options active**
when another saved aid is enabled. [Fiesta](fiesta.md) is selected separately
under **Item Options → Starting Equipment**; cards identify that choice too.

| Preset | Match Timer | Spawn Markers | Timer Sounds | Movement / Weapon Sounds |
| --- | --- | --- | --- | --- |
| Default | Off | Off | Off | Normal / Normal |
| Practice | On | On | On | Normal / Normal |
| Pro | On | Off | On | Just Me / Just Me |
| Custom | Individually selected | Individually selected | Individually selected | Individually selected |

**Pro** also sets Input Delay Off, Precision Spread On and Camo Stronger.
Its movement and equip/switch sounds remain audible to the acting player and
are suppressed for other listeners. Previously saved custom Silent rules stay
Silent; selecting Pro applies the new Just Me choices.
Default and Practice keep independently selected input-delay, precision and
camo rules; all of those rules start at their original defaults. Fiesta remains
independent of every preset. The preset name is derived from the saved options,
with no extra saved identifier. A complete Pro selection shows Pro; other aid
combinations show Default, Practice or Custom. Each option has a short field-note
description in the original help widget.

The five **Pro** cards appear first and stay visible alongside custom game
types. A blue check at the bottom right of the picture marks a leaderboard
preset. The lock at the bottom left means read-only.
Turn on **Default Game Types** in Game Settings to show the
original Xbox variants, including the unchanged retail Slayer Pro, CTF Pro and
King Pro. Those variants and editable copies stay outside the standings.

| Pro card | Goal | Respawn | Added suicide penalty |
| --- | --- | --- | --- |
| Team Slayer | 50 kills. Play two per side for the doubles board | 5 s | 5 s |
| Free-for-All | 25 kills | 5 s | 5 s |
| Team CTF | 3 captures with your own flag home | 10 s | 10 s |
| Team King | 5 minutes on a moving hill | 10 s | 10 s |
| Team Oddball | 5 minutes holding a single ball | 10 s | 10 s |

All five use the Halo OG Pro options above, normal weapons, generic starting
equipment, Warthogs, no player radar and no Team Split Screen. Team games
keep friendly indicators. Objective games keep their nav points. Slayer
disables the speed bonus on death and speed penalty on kills.

These are Halo OG community rules. The doubles timing and target follow
[Beach LAN](https://beach-lan.com/tournament-details/) and
[Slayer’s Ball](https://slayersball.com/rules/), whose FFA final also uses
25 kills. An [Xbox-era event](https://forums.bungie.org/halo/archive23.pl?read=671821)
used five-minute Team King and Team Ball in 4v4. Halo OG uses one CTF target
on every map and keeps its own hosting, map selection and Pro options.
There are no tournament veto, host rotation or sudden-death procedures.

Pro game types with a blue check are locked against editing, renaming, saving and live
rule changes. A custom game with Pro selected remains editable. For
[opt-in stats](discord.md#match-stats), the game checks the exact built-in
ID and rules, including network options. The eleven-character network names
are only labels. The original Team Slayer Pro slot and `TeamSlayPro` name
remain in use.

For editable game types, changes on this page are staged. **Accept** puts them into the game type being
edited; finish the existing **Save Changes** flow to persist that variant.
The existing variant copy, rename and save-as paths retain the options. Editing
a saved variant does not immediately change a running match.

During multiplayer play, open the native pause menu and select **Performance Options**.
The host can stage a preset or individual changes and choose **Apply** to update
the session. Leaving without Apply discards that panel's draft. Joining players
see the host's current choices with the controls disabled. Session changes do
not write the saved game type back to disk; use Edit Gametypes to save a
preset for later.

Input Delay, Precision Spread, Camo and Player Turning are available only in Edit Gametypes, before starting
a match. The pause page omits their controls; Apply and every preset preserve
the match's existing rules, including Fiesta starting equipment. Other
practice aids remain adjustable during play.
The five locked Pro game types keep these controls read-only for hosts and clients.
When the page is read-only, **Return** starts selected so you can review
the host's choices and leave with one press.
Choosing Pro during play applies its timer and sound choices; if the fixed
match rules differ from Pro, the page shows Custom. Choose the full preset
before starting a match.

The editor and pause pages are native game widgets registered in the loaded
cache's runtime UI table. Retail map files are not rewritten. Performance Options uses
these menu entries; there is no separate overlay or Y-button shortcut.

## Input delay

**Input Delay: Off / 33ms** chooses whether player actions have an additional
fixed delay. Off is the default. The 33ms choice delays actions by one tick of
the fixed **30 Hz** simulation, approximately **33.3ms**. The host and joining
players use the same choice; it does not depend on rendering frame rate.

Save the choice in the game type and select it before starting the match. It
cannot be changed during a match. This option preserves the simulation rate,
weapon rules, and the separate local rendering and camera settings. Every
connected player must support the delay option before the host can start an
enabled match.

The delay covers the complete simulated action: aim, movement, firing, buttons,
and weapon/grenade/zoom choices. Direct Camera can still show current local aim
while shots use delayed actions. Buffered actions are cleared for a new unit,
pause, teleport, or clock resynchronization; a teleport retains the destination
facing.

## Player turning

In **Multiplayer → Edit Gametypes**, choose an editable game type, then
**Performance → Player Turning**. **Stock** uses the original Xbox turning
rules and is the default. **Follow Aim** lets a player-controlled `cyborg` or
`cyborg_mp` turn at the map’s moving turn speed during a grenade throw or the
airborne animation. An extremely fast spin can still outrun the body.
Choose **Accept**, save the game type, and host it. All machines must support
Follow Aim to join an enabled match. Presets preserve the choice.

Direct Camera follows current look input on foot in either mode. For an A/B
test on System Link, keep Direct Camera enabled and compare the same fast turn
on the ground, during a throw, and after a grenade knocks you into the air.

## Precision spread

**Precision Spread: Off / On** is a host-selected game-type rule, default Off. On sets
initial projectile spread to zero for the pistol and unscoped sniper rifle.
Sustained fire still builds toward the tag's original maximum spread; release
and recovery remain unchanged. The scoped sniper path, other weapons, secondary
triggers, AI and campaign use their original rules. The option identifies the
pistol/sniper roles in the map's globals weapon list, so reviewed replacements
in those roles inherit it. Battle rifles and other added precision weapons
need a reviewed role mapping before this rule applies to them.

Precision Spread also centers the original pistol aim reticle using the requested
PB beta 2.1 anchor offset `(1, 1)`. Pro includes both changes. The correction is
applied while drawing, so turning Precision Spread off restores the authored
placement without changing map tags. It recognizes the original pistol HUD and
reticle sheet, including private copies made by the map converter; already
corrected offsets, custom HUDs and zoom overlays retain their authored placement.

The change retains the original cone RNG call, including at zero spread.
Every player must support Hardcore before the host can enable or start it.
Saved settings from an older host cannot enable the rule without that host's
capability acknowledgement. It is fixed for each match; the pause menu and
console aid presets preserve it.

## Stronger camo

**Multiplayer → Edit Gametypes → select a game type → Performance → Camo**
offers **Normal / Stronger**. Normal is the default and retains the map's
original active-camouflage tint. Stronger removes the RGB tint, including
the blue tint on stock maps, so a camouflaged player is harder to spot.
The renderer uses a neutral white color multiplier to remove the tint.
It retains refraction, distortion, opacity, camo duration, firing reveal and
regrowth. Campaign camo retains its original behavior.

This choice is independent of Precision Spread and the
Default/Practice presets; Pro enables it. Accept and Save Changes persist it with the game
type. The host selects it before starting; every player must support it,
including players joining a running match. It is locked for the match.
The shared camo draw path applies it on OpenGL and native Metal.

## Match timer

The timer displays elapsed match time as `MM:SS` using the game's HUD font and
color. Under **Game Settings → Video**, choose Top Center (default), Bottom
Center or Bottom Right, and a size from 50% to 100% (default 100%). Placement is
relative to each local player's viewport, including split-screen. It is hidden during cinematics
and the postgame display. Enabling it partway through a match shows the time
already elapsed rather than starting a new clock.

The host uses its simulation tick count. A joining client uses the latest
received host tick, including after a late join; it does not substitute its
local clock before synchronization or during packet loss. A client without a
host tick yet does not show the timer. The display can therefore briefly hold
its last value while host updates are delayed.

The simulation remains **30 Hz**. This option adds a display; it does not change
tick rate, rendering rate, match duration, scoring, weapon behavior or player
movement. It does not execute the source maps' timer scripts or item timers.

## Timer sounds

**Timer Sounds** is independent of the visible clock. It uses the same host
simulation clock and the common NHE talking-timer schedule: beeps at `:20`,
`:30`, `:40` and the next `:00`; spoken warnings at `:30.5` and `:40.5`; the
countdown from ten at `:50` through one at `:59`; then the minute at `:00.5`.
The source recording sequence repeats after thirty minutes.

**Game Settings → Audio → Timer Audio** supplies separate local Countdown,
Beeps, Minute Announcements and Item Cues toggles, plus Timer Volume. These
preferences never enable audio when the host's Timer Sounds rule is Off.
Countdown, beeps and minute calls default On; Item Cues default Off.

Item Cues announces scheduled rocket, active-camouflage and overshield waves.
The runtime reads the map's actual spawn periods, game-type filters and active
weapon/powerup remaps. It skips mixed random collections. These are schedule
reminders, not pickup tracking or a promise of successful object allocation.
Upcoming item names are queued twenty seconds before the map's scheduled wave
(or half a spawn period for shorter periods), in rocket, camo, overshield order.
They play between common timer calls using the recordings' exact duration and
finish before the wave's ten-second countdown; short-period reminders expire
at the wave itself. Pending names are dropped when the common countdown begins
or when they cannot finish before their deadline, so they never follow the
countdown as stale spawn announcements. A missing optional item recording is
skipped. No scripts, gameplay
random values or new gameplay objects are involved.

Joining, enabling the option, clock reversal and long update gaps do not replay
old announcements. Changing local cue groups also clears pending calls without
backfilling. Repeated host ticks do not repeat cues. Turning the option
off or leaving the map stops an active announcement. Playback uses the existing
audio mixer, output device, audio-enabled setting and master volume.

All five platforms include the [timer recordings](timer-audio.md). They
work with stock maps without changing map files or checksums. The host
can enable Timer Sounds only when every peer supports them. The debug
console reports whether the recordings are available.

## Movement and weapon sounds

**Movement Sounds: Normal / Just Me / Silent** controls footsteps, shuffling,
sliding, jump and landing sound events.
**Weapon Sounds: Normal / Just Me / Silent** controls
equip, ready and switch sounds, including put-away when authored by the map.
Both are saved game-type rules and host-controlled live settings. Normal is
the default. These rules do not alter weapon draw time, firing, reloads, ammo,
movement physics or simulation rate.

| Choice | Acting player hears their sound | Other listeners hear it |
| --- | --- | --- |
| Normal | Yes, with original mixing | Yes, with original mixing |
| Just Me | Yes | No |
| Silent | No | No |

Just Me tracks the full player identifier that created an event, then compares
it with the audio listener. Ownership follows delayed effects and particles;
being nearby or on the same team does not grant audibility. Machines sharing
speakers for local split screen share their physical audio output: an audible
local player's own cue can still be heard by people in the same room.
Equipment pickup chimes, including overshield, retain their existing local-only
feedback in all three modes; these settings cover movement and weapon equip,
not a blanket mute of every player sound.

The implementation tracks the event that created each sound, including delayed
effects, particles, first-person animation frames and third-person ready or
put-away actions. It does not infer a role from a filename or a broad sound
class. A shared tag used for firing or reloading therefore keeps that occurrence
audible. Just Me and Silent change the final impulse gain while preserving sound creation,
effect visuals, random-number consumption, weapon state and fire-ready timing.
Normal restores the original gain, including for a still-playing sound.

The affected stock weapon inventory is assault rifle, pistol, shotgun, plasma
rifle, plasma pistol, rocket launcher, sniper rifle, needler, flamethrower,
oddball and flag. Map-authored ready and put-away sounds on custom weapons use
the same event policy; absent recordings remain absent. Offline event-policy
tests cover all three modes, ownership propagation and listener filtering.
Interactive gameplay and listening validation remain pending.

## Spawn Odds

Host Team Slayer alone or with two players on each team. Choose **Performance
Options → Spawn Odds** in Pause, then **Apply**, or save the choice in the
game type's Performance menu. Off is the default. Selecting any preset resets
it to Off. The five Pro game types with a blue check remain locked.

- **Allies** shows where your teammate would spawn now. Solo practice assumes
  a teammate is waiting to respawn. **Nearby** totals the chance of a start
  within 60 feet of you, including starts outside the top three.
- **Enemies** shows the opposing team's next spawn in 2v2. With both opponents
  alive, each is equally likely to be the hypothetical casualty. Once either
  dies, only the surviving players influence the forecast.
- **Both** shows each side in its team color. The forecasts each assume that
  side spawns next. A first respawn changes the second player's odds.

Move around to see the effect. At 10 feet a start gets the strongest
teammate bonus. Standing directly on it blocks it. Enemies within 20 feet
block a start and the penalty fades out by 50 feet. Height counts even
through floors. A vehicle on a start can rule it out.

Each living player's HUD shows up to three likely starts per side, with
rounded percentages. Overlapping labels and ties extending beyond the third
place are suppressed. A uniform spread can leave no favored arrow. The
calculation uses each machine's latest positions, so latency and movement
can change the outcome. It never rolls the game's random seed. Since even
ally odds can reveal an enemy blocking a spawn through a wall, use this
host-controlled aid for practice. Static Spawn Markers are independent.

## Spawn markers and supported maps

The original scenery-marker audits and runtime checks cover these converted
Xbox v5 caches:

| Map | Cache name | Reviewed marker placements |
| --- | --- | --- |
| NHE Prisoner | `h1pb_prisoner` | 24 |
| Downrush | `downrush` | 19 |

The engine evaluates marker eligibility per placement. A supported marker must
have a scenario object name beginning with `spawn_marker`, refer consistently
to a scenery placement and its palette, and use the reviewed
`scenery\spawn_marker_nhe\spawn_marker_nhe` tag. That tag must be a static scenery
model with no physics, collision model, animation graph, creation effect,
attachments, widgets, runtime functions or active function modes. A similar
name alone is insufficient.

For maps without eligible NHE scenery, including retail Chill Out, the engine
draws green arrows from the map's existing player-start positions and facing
directions. It filters starts using the game's normal game-type matching and
renders only the active BSP. Arrow geometry is part of the engine code; no
per-map metadata pack, replacement map or object tag is needed. It uses the
existing depth-tested drawing path and creates no gameplay objects.
These arrows are hidden while native menus are open to keep menu text clear.

The imported maps retain their initial training-object cleanup. After map
scripts run, each peer creates eligible missing markers locally when the host
enables the option. Scenery is not part of the distributed object transport.
Marker creation preserves the gameplay random seed, and the created objects
are non-colliding and immune to damage. Disabling the option deletes only
objects owned by this feature, checked by full datum identifier, definition
and name. It does not adopt or delete unrelated scenery, and it never restores
the source maps' `randoms` training objects.

These results apply to the converted v5 maps. Performance Options does not add support
for the original PC v7 caches, import the Performance Build engine, or enable
additional Performance Build game mechanics.

## Saved variant format

[`performance_variant.h`](../source/game/performance_variant.h) encodes the
options in six existing padding bytes of `universal_variant`. The variant
remains 104 bytes and uses the existing signed save format and editor dirty
comparison. The extension is part of normal whole-variant copies and network
settings; no application environment variable or separate preferences file is
introduced.

| Field | Enabled extension value |
| --- | --- |
| `pad0`, `pad1`, `pad2` | ASCII `P`, `F`, `O` |
| `pad4` | Format `1`, `2` with stronger camo, or low bits `3` with audience/camo bits below |
| `pad5` | Low flags: timer `1`, spawn markers `2`, timer sounds `4`, silent movement `8`, silent weapons `16`, input delay `32`, precision Hardcore `64`, Fiesta `128` |
| `pad6` | Low flags XOR `0xA5` for version 1; XOR `0xA4` for version 2; XOR `0xA5` XOR `pad4` for version 3 |

Version 2 implies Hardcore camo flag `256`; the other flags retain their
original positions. Normal camo keeps the exact version-1 encoding, so
existing game types need no conversion. Earlier builds reject version 2
as all options off; host capability confirmation prevents newer clients
from applying an unsupported saved camo rule.

Version 3 stores Just Me sounds, Follow Aim and Spawn Odds. In `pad4`, bit `4` implies camo flag
`256`, bit `8` implies Just Me movement flag `4096`, and bit `16` implies Just Me
weapon flag `8192`. Bit `32` encodes Follow Aim (flag `16384`). Bits `64` and `128` encode allied and enemy spawn odds. The low two bits are `3`. The low sound flags retain their
Silent meaning. Selecting both Silent and Just Me for the same category is
invalid. Existing version-1/2 saves keep their exact bytes and choices. Earlier
builds reject version 3 as all options off, so Just Me requires acknowledged
support from the host and every participating machine.

All flags off writes all six bytes as zero. Old padding, an unknown format version,
unknown flag bits or a damaged check byte decode as all options off. The check
byte detects malformed extension data; the existing save signature mechanism
still handles the saved variant. `game_variant.flags` is not repurposed.

## Host authority and v11 compatibility

The client's reliable connection announces supported subsets before its normal
join request: the original timer/marker mask, the timer-audio generation, the
sound-rule generation (mask 31), input-delay generation (mask 63), then the
precision generation (mask 127), Fiesta generation (mask 255), and camo
generation (mask 511), followed by expanded weapons, arsenal, download wait,
the Just Me sound generation (mask 16383), Follow Aim (mask 32767), static damage (65535) and Spawn Odds (262143).
The version 9 control uses byte 4 for the two high bits, keeping the 16-byte
frame size. Enabled odds require support from every peer. Earlier hosts retain the newest subset they
understand. An unextended v11 host ignores those unknown data messages.
The updated host keeps capabilities per connection slot and clears them when
the slot is removed or reused.

All options off advertises Halo OG's stock network version, 20007. When any
option is enabled, the host advertises that version with bit 15 set (`0xCE27`)
alongside capability flag `0x04`. A client without practice options displays its
update-required explanation. The host also checks capability at admission, so
a stale advertisement or direct join cannot bypass the requirement.

The v11 settings record adds 28 bytes; v10 and PB-v10 (`0x800A`) must update.
Capability flag `0x02` is now upstream's in-progress flag, so PB uses `0x04`.
The saved variant keeps the same six-byte extension. Delay-aware peers announce
support for the input-delay flag; older PB peers cannot join an enabled-delay
match. A shared protocol number does not establish matching behavior for other
upstream gametype rules; see the
[protocol compatibility policy](xbox-fidelity.md#protocol-compatibility).

Enabling an option, selecting an enabled saved variant, and starting the match
check the connected peers. An unsupported existing peer causes the host's
change to be refused with an explanation. Joining clients cannot change the
host's option state.

Input Delay, Hardcore precision spread, Fiesta, Hardcore camo and Player Turning are locked at match start.
The host refuses a request to change these flags during play, including a debug-console request. Clients
retain the active rules while applying other live aid changes. Presets and edits
to the other aids preserve the current match rules.

The host confirms its match-rule capability on the reliable connection before
the settings record, using a mask the recipient can decode. A client enables
the saved match rules only after this confirmation. If an older host loads a
newer saved variant containing an unsupported delay, Hardcore precision,
Fiesta, Hardcore camo or Follow Aim
flag, the client treats that extension as off, matching the older host.

The normal reliable settings record carries the variant before begin-game,
both for lobby starts and late joins. Live host changes use a separate reliable
control, also sent to clients that are loading. Clients accept it only from the
established host's reliable stream; UDP controls do not change options. Local
host state remains authoritative across lobby transitions, and leaving a
client session clears the effective options.

## Debug controls and device settings

Press **F2** for the existing developer console. `pb` shows settings and help;
`pb default` disables the practice aids (`pb stock` remains an alias),
`pb practice` enables the original three aids, and `pb pro` applies Pro's
live timer/sound aids. All three preserve the fixed Input Delay, Precision
Spread, Fiesta, Camo and Player Turning rules. Select the complete Pro rules before play. Use
`pb timer on`, `pb markers off`, or `pb audio toggle` for individual controls.
Those accept `on`, `off` or `toggle`. Use `pb movement self` or
`pb weapons normal` for sound rules; these accept `normal`, `self` (Just Me),
`silent` or `toggle`. Sound toggles cycle Normal, Just Me, Silent.
Use `pb odds off`, `allies`, `enemies` or `both` for spawn predictions.
Tab completion is available. Host authority
and peer capability checks are identical to the pause menu. These are session
changes; save a game type in Edit Gametypes for future matches.

The diagnostic `performance_options [flags]` is available, with flags timer `1`,
markers `2`, audio `4`, silent movement `8`, silent weapons `16` and input delay
`32`, precision spread `64`, Fiesta `128`, stronger camo `256`, Just Me movement
`4096`, Just Me weapons `8192`, Follow Aim `16384`, allied odds `65536` and enemy odds `131072`. Unknown or conflicting sound-mode bits are
refused; the complete valid-bit mask is `225791`.
A request to change a match rule during play is refused. Status also
reports per-map sound provenance, muted dispatch counts, timer cue preferences
and successful cue dispatch counts; these are diagnostic
counters and do not by themselves prove the audible output.

**Settings** on the main menu opens **Profile Settings** (the original
profile picker) and **Game Settings**, with native Audio and Video pages.
Audio includes master, music, effects and dialogue volumes, Menu Music, and a
Timer Audio submenu. Video includes Fullscreen, VSync, Smooth Motion, Timer
Position and Timer Size. Accept saves and applies the parent page; Cancel
discards its draft. Accept inside Timer Audio keeps its changes in the Audio
draft; Audio Accept persists them, while parent Cancel discards them. The pages preserve unrelated
configuration and report save failures. See
[`native-settings.md`](native-settings.md) for controls and persistence details.

## Validation

[`test_performance_variants.py`](../tools/test_performance_variants.py) exercises
saved formats, malformed extensions, dirty detection and variant save/copy flows.
[`performance_network.c`](../port/macos/tests/performance_network.c) checks wire
validation and admission/version combinations. Runtime probes are
[`macos_performance_smoke.py`](../tools/macos_performance_smoke.py) and
[`macos_performance_compatibility.py`](../tools/macos_performance_compatibility.py).
Run probes sequentially with isolated saves because the game uses fixed ports.

[`test_performance_camo.py`](../tools/test_performance_camo.py) compiles the
production vertex-constant upload and pixel-combiner setup. It checks exact
Normal/campaign values, unchanged refraction and reveal parameters, and that
neutral-white tint preserves the refracted scene RGB and alpha. The editor,
save and network fixtures cover all 512 flag combinations, Normal/Hardcore
selection, preset preservation, version-1 compatibility and older-host gating.

Check host/client option changes, admission with incompatible peers, late joins,
marker filtering, timer schedules, audio and persistence. Fixtures and same-Mac
runs do not establish physical cross-platform networking, controller navigation,
long-session stability or reference-Xbox fidelity.

The native editor, pause, and mouse fixtures cover Off/33ms selection, Accept
and Cancel, preset preservation, unchanged pause controls, and all 512 flag
combinations. Their tag and widget fixtures do not measure real gameplay input
timing or rendered camera response.
