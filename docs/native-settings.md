# Native game settings and Mac window controls

Open **Settings → Game Settings** from the main menu, or **Game Settings**
from Pause in multiplayer, campaign or cooperative play. **Profile Settings**
continues to open the original player-profile editor. Keyboard and mouse
preferences remain in `config.toml`.

The main Settings chooser uses the original Multiplayer menu's left-hand list
and right-hand picture/description panel. Profile Settings shows the original
Spartan artwork; Game Settings shows the controller artwork. Moving between
the rows updates the preview, with the original fonts, blue highlights and
button legend retained.

From the main menu, Game Settings uses the same two-column chooser for Audio,
Video, Controller, Multiplayer and Map Packs, with the
original controller-calibration and TV/Xbox illustrations. Its Audio and Video
pages clone the original Advanced Controls editor: blue option rows, separate
labels and values, the original arrow graphics, contextual help, and the native
Accept/Cancel legend. There are no replacement fonts or new artwork.

From Pause, Game Settings offers **Audio**, **Video** and **Controller**.
In-game menus use the resident pause artwork: the blue frame with its
Select/Back legend, the rounded selection box, and the original bitmap fonts at
the stock button's text position. Pause, Performance Options, Game Settings
and every Game Settings page are one panel, measured in one place
(`native_pause_styles` in `source/interface/native_pause_frame.inc`):

| | One player | Split screen |
| --- | --- | --- |
| Panel | 308 pixels wide (the original is 226), centred | 274 wide, centred in the half or quarter screen |
| Pause list, Game Settings list | Large font, the original 27-pixel rows | The same |
| Pages of settings | Large font, 27-pixel rows | Small font, 21-pixel rows, so that eight fit 240 lines |
| Help for the focused row | Beneath the frame | None |

- Every row of a page uses one font and one size, and the selection box is
  never taller than the space between rows.
- The frame's height follows its content: the same space above the title,
  between the title and the first row, and between the last row and the
  legend's divider on every page. Titles are the page's own font in white.
- A setting's row shows its name at the left end and its value, between
  arrows, at the right end, so names and values line up down the page. A link
  to a sub-page lines up with the names. Lists and actions are centred.
  Pause's values read as words (**On**, **Off**, **Xbox**); the main menu keeps
  its capitals.
- **Accept** and **Apply** stand half a row apart from the settings above them.
- A page shows at most eight rows, its Accept or Apply included. A page that
  needs more gets a sub-page, as Audio has **Timer Audio**; rows are never
  squeezed, and a ninth row on a page does not compile.
- The frame's corners and the selection box's rounded ends are drawn as
  authored. Only their middles stretch, so the art is the map's own at any size.

Multiplayer uses these layouts for one, two and four local players,
independent of a map's authored pause-menu children. Imported main-menu editor
tags do not switch in-game settings to the main-menu layout. Campaign and
cooperative play keep their authored Pause list, with **Game Settings** added
as a fifth row at a 24-pixel pitch; their Game Settings pages are the same
panels as multiplayer's. The main menu's Game Settings pages are separate and
unchanged.

`tools/menu_layout_check.py` walks these pages in a hosted game and fails on
text that does not fit its box and on rows that overlap: `--tour pause` for
one player, `--tour pause-2p` and `--tour pause-4p` for split screen. The walk presses one controller, so for
split screen `debug.pause_layout` (2 or 4) shows player one's Pause in a half
or a quarter of the screen. Campaign's pages were looked at once in a running
game (The Silent Cartographer, November 24, 2026). Split screen has not been
played with two controllers.

Audio, Video, Controller and Multiplayer preferences belong to the local installation. They are not
part of a player profile, map or network gametype. Performance Options remain saved
gametype options with host authority. Timer cue groups, volume, position and
size are local preferences; the host still controls whether the timer and
timer audio are enabled.

## Controller

**Horizontal Sensitivity** and **Vertical Sensitivity** set how fast the look
stick turns and how fast it looks up and down, each on its own. Both offer
**Profile** and 1 to 10. Profile is the default and the original behavior: each
player's profile has one Look Sensitivity that sets both. A number uses the
same scale as the profile setting, 80 to 260 degrees a second for turning and
40 to 130 for up and down, so Horizontal 5 with Vertical 5 equals a profile
sensitivity of 5. Like the rest of Game Settings, they can be changed from the
main menu or from Pause during a match, and take effect on Accept.

They save locally as `input.look_sensitivity_horizontal` and
`input.look_sensitivity_vertical` (0 is Profile) and apply to every local
controller, so split-screen players who want different speeds should leave
them on Profile and use their own profiles. Mouse aiming is unaffected. Aim is
local input, so the options need no agreement from the host or other players.

Controller has separate **Left Stick Deadzone** and **Right Stick Deadzone**
controls. Each offers 0%, 10%, 20%, Xbox, 30%, 40% and 49% presets. **Xbox** is
the default and restores the original raw dead-zone value of 9000, approximately
27.5% of the stick's range. Lower values respond to smaller stick movements but
can expose drift; the same original axial filter rescales the remaining range.

The settings save locally as `input.left_stick_deadzone` and
`input.right_stick_deadzone`, integer values from 0 to 16000. They apply to every
connected local controller, including touch sticks on iOS, rather than being
stored in player profiles. Control layout retains its original profile
control. Left/right stick labels also fit Southpaw and Legacy layouts.

Accept saves and applies the draft; Cancel leaves the current preferences in
place. Mouse sensitivity and keyboard movement are separate. Controller use
after mouse aiming follows the chosen dead zones and the active profile's
look-stick layout.

**Look Acceleration** offers **Xbox** and **Off**, saving locally as
`input.look_acceleration` (default `true`). Xbox retains the original
map-authored turning boost when the horizontal look stick stays near full
deflection. Off removes that timed boost and clears its accumulated time.
Profile sensitivity, the underlying stick-response curve, vertical turning,
zoom scaling and direct mouse aiming retain their existing behavior.

On Mac the page also has **Direct Camera: Off / On**, saved as
`display.direct_camera` (default `false`). With Smooth Motion, each frame draws
a blend of the last two game ticks, so a first-person view can trail the mouse
or stick by up to two ticks (66 ms). On points the view where the player aims
in that frame; Off keeps the blended view. It applies on Accept and changes
only what is drawn: aim, shots and the 30 Hz simulation are the same either
way, and a vehicle seat or a cinematic keeps its own view. The row is on this
page because the Mac's Video page is full. Windows and Linux set the same key
in `config.toml`; the iPhone has the row in Video.

Menu navigation uses one immediate movement, a 500 ms hold delay, then 100 ms
repeats for held arrow keys, D-pad directions and sticks, including the
on-screen name-entry keyboard. Release or stick neutral resets the hold.
This fixed behavior has no settings row or saved preference; an older
`input.fast_menu_repeat` value is ignored. Gameplay input and simulation timing
remain separate. See [menu repeat](menu-repeat.md).

## Map Packs

Open **Game Settings → Map Packs** from the main menu. Toggle each
pack independently and choose **Accept**. The next multiplayer or Forge map
picker uses the saved selection. **B** discards the draft.

| Pack | Config key | Default | Maps |
| --- | --- | --- | --- |
| Original Xbox | `maps.show_og` | On | The 13 Xbox multiplayer maps |
| Community | `maps.show_community` | On | Other installed maps, including earlier catalog imports |
| Digsite MP | `maps.show_digsite` | On | Maps whose [`.ogmap`](community-maps.md#one-file-per-map-ogmap) names the pack Digsite MP |

Forge lists only the 66 Digsite MP maps with a single structure BSP. All 75
can appear in the multiplayer picker. The editor checks the actual map again
when opening a layout.

Leave one pack enabled. If no selected maps are available in a picker, the list
falls back to the original maps. Hiding a pack leaves its files, approved
downloads and the ability to join games unchanged.

## Multiplayer

| Menu control | Config key | Default | Meaning |
| --- | --- | --- | --- |
| Join In Progress | `network.join_in_progress` | On | Permit new players to join a running hosted match |
| Default Game Types | `game.show_default_game_types` | Off | Show the original built-in game types in game-type menus |
| Link Discord | Session only | Off | Open the browser to link player one for [match stats](discord.md#match-stats) on Mac, Windows or Linux |

Multiplayer is available from the main menu. Link Discord acts immediately
and is independent of **Accept**. Check that the six characters match,
then approve the connection in your browser. The help panel shows the
linked Discord `@username`.
Select the same row to cancel a pending link or disconnect a linked game.

Default Game Types controls the local game-type lists. The original built-in
types are hidden by default; turn it On to show them. Custom game types and
the five locked [Pro presets with a blue check](performance-options.md)
remain visible with either choice. Accept saves this
preference for later launches; Cancel keeps the previous choice.

Join In Progress is a local host preference. Off closes admission and reports
a running match as closed in discovery/invites; pregame lobby joining remains
available. Queue consumption rechecks it too, preventing extra split-screen
seats or queued additions after closing the match. Applying it does not remove
existing players.

## Audio

From Pause, Audio shows **Master**, **Effects** and **Timer Audio**.
The main menu also offers Music, Dialogue and Menu Music.

| Menu control | Config key | Meaning |
| --- | --- | --- |
| Master volume | `audio.volume` | All output, including timer announcements |
| Music volume | `audio.music_volume` | The engine's music sound class |
| Effects volume | `audio.effects_volume` | Effects and ambience, including the multiplayer announcer |
| Dialogue volume | `audio.dialogue_volume` | Unit dialogue and the three scripted dialogue classes |
| Timer Audio → Volume | `audio.timer_volume` | Optional PB timer recordings |
| Timer Audio → Countdown | `audio.timer_countdown` | Spoken warnings and ten-to-one countdown; default On |
| Timer Audio → Beeps | `audio.timer_beeps` | Common timer beeps; default On |
| Timer Audio → Minute Announcements | `audio.timer_minutes` | Elapsed minute calls; default On |
| Timer Audio → Item Cues | `audio.timer_items` | Deterministic map rocket/powerup wave reminders; default Off |
| Menu music | `audio.menu_music` | Main-menu title music on/off |

Timer Audio is a child page of Audio. Its Accept retains changes in the parent
draft; its Cancel restores the values present when entering that child page.
Accept on Audio writes the complete audio draft. Cancel on Audio discards all
pending child changes. The footer explains that the host must enable Timer Sounds.

All builds include the [timer recordings](timer-audio.md). The host chooses
whether to enable Timer Sounds. No separate download or restart is needed.

Volumes range from 0 to 100 percent. Left/right or clicking either arrow changes
the selection; compact pause controls also respond to either side of their row.
An untouched value from the config, such as 15 percent,
is preserved exactly. The first volume edit moves to the next or previous
10-percent step. Master zero mutes the output; the startup-only `audio.enabled`
device switch remains a file setting.

Three mixer options have no menu row yet and are set in `config.toml`. They
are read when the game starts and again whenever an audio page is accepted.

| Config key | Default | Meaning |
| --- | --- | --- |
| `audio.buffer_frames` | `512` | Desktop playback buffer in frames, applied at startup. Increase it if audio cuts out. Range 64–8192. |
| `audio.resampler` | `"sinc"` | How voices are converted to the output rate. `"sinc"` uses band-limited interpolation. `"xbox"` uses the filter measured from console recordings. `"linear"` retains the brighter conversion from 0.7.0. Xbox spatial audio uses a separate filter for the reverb send. |
| `audio.reverb` | `false` | Reverberate sounds in the world as the map's sound environment says. The Xbox ran such a reverb; this one is a model, not a measurement of it. |
| `audio.muffling` | `false` | Dull a sound that is behind a wall as well as making it quieter. Off, it is only quieter, as up to 0.7.0. |

Loud moments are held under full scale by a look-ahead limiter. It has no
setting.

In the main-menu editors, press **A** or **Start**, or click **Accept** in the
button legend, to save the page and apply it to the running game. In the compact
pause editors, select the **Accept** row. **B**, Back or Escape discards the draft.
Existing music fades, sound-class script gains and
dialogue ducking still apply; user volumes multiply those gains. Master and
timer changes reach the mixer under its lock, including a timer clip already
playing.

## Video

New installations use **Native** resolution, **Upres** assets, **Smooth
Motion** and a **60 FPS** limit. Desktop starts windowed with VSync on.
Mac also starts with FXAA. Mobile fills the screen. Existing video choices
are preserved. For the original Xbox picture choose **480p**, **Original**
assets and **Smooth Motion Off**. On Mac also turn off **Anti-Aliasing**
and relaunch. The simulation runs at 30 Hz with either picture.

A settings file from 0.6 or earlier moves to these defaults once, and only if
it never changed Resolution, Asset Quality, Smooth Motion or the Mac frame
limit. A file that changed any of them keeps all of them. The game records
the offer as `display.defaults_revision`, so choosing the original picture
afterwards is kept.

Video includes **Asset Quality: Original / Upres**, with Upres as the default.
Accept saves `display.high_res_hud` and the game draws with the choice from the
next frame, without a relaunch.
The legacy key retains existing high-resolution HUD preferences and now controls
HUD redraws, controller buttons, scalable font glyphs and faithful menu title
replacements together.
Both Mac renderers and the Linux, Windows, Android and iOS ports support it.
The replacements preserve tag-based placement, text advances and menu structure.
Postgame panel artwork remains original. Unsupported text and localized/modified
bitmap artwork fall back to the maps' own assets. See
[optional Upres assets](high-resolution-hud.md) for provenance and coverage.

Desktop Video offers **Fullscreen**, **VSync**, **Smooth Motion**, **Asset
Quality**, **Resolution** and **FPS Limit** (Uncapped, 30, 60 or 120).
Mac also offers **Anti-Aliasing**. Desktop timer position and size are under
**Audio → Timer Audio**. On Android, Video includes VSync and the two timer
controls and omits Fullscreen. Desktop and Android support Native, 480p,
720p, 1080p, 1440p and 2160p. Lower presets reduce rendered pixels while
keeping the game's 480-line coordinates, assets and 30 Hz simulation.
Smooth Motion enables render interpolation while simulation remains
30 Hz. Switching interpolation resets its old snapshots before rendering with
the new setting.

The iPhone's Video page lists what a phone can change: **Smooth Motion**,
**Direct Camera**, **FPS Limit** (Uncapped, 30, 60 or 120), **Resolution**
(480p, 720p, 1080p or Native), **Asset Quality**, **Timer Position** and
**Timer Size**. It has no Fullscreen or VSync rows, because iOS always fills
the screen and presents with the display. Direct Camera points a first-person
view where the player aims in each frame instead of blending it between ticks;
it is `display.direct_camera`, on by default on the iPhone and off by default
on desktops (a [Controller](#controller) row on Mac, `config.toml` on Windows
and Linux). Changes apply on Accept.

**Detail Distance** has no menu row yet; it is `display.detail_distance` in
`config.toml`. The Xbox chooses a model's level of detail, whether to draw the
model and its shadow, and whether to draw a particle from their size on a
480-line screen. At a higher resolution those changes become visible: models
lose detail and particles vanish in view. The setting multiplies the distance
at which they happen.

| Value | Meaning |
| --- | --- |
| `0` (default) | Follows the resolution: the lines drawn for each of the Xbox's 480, up to 3 times. At 1080p that is 2.25, at 1440p and above 3, and at 480p exactly the Xbox's distances. |
| `1` | The Xbox's distances at any resolution |
| `2`, `3` | Fixed |

Only what is drawn changes. Footstep and impact effects keep the Xbox's range,
because they carry sounds.

Timer Position is Top Center, Bottom Center or Bottom Right
(`display.timer_position`, default 0). Timer Size is 50–100%
(`display.timer_scale`, default 1); editing moves in 5% steps and untouched
fractional values remain exact. Both apply to each local viewport using the
stock HUD font, colors and shadow. They only appear when the host enables Match Timer.

Fullscreen shares the existing native Mac preference in `macos-settings.json`;
Linux and Windows save it as `display.fullscreen` in `config.toml`.
VSync and Smooth Motion use `display.vsync` and `display.interpolation` in
`config.toml`. These presentation settings apply on Accept without restarting.

| Renderer/platform | Resolution behavior | Default |
| --- | --- | --- |
| Mac Native Metal | Resolution applies between frames after Accept, in fullscreen or a window. Native fits the current Retina drawable; the game's logical aspect stays fixed at startup. | Native |
| Windows/Linux OpenGL | Resolution applies between frames after Accept, in fullscreen or a window. Native fits the current drawable while retaining the game's logical aspect. | Native |
| Android OpenGL ES | Native fits the surface. Fixed heights keep the same logical coordinates. | Native |
| iOS Metal | Native fits the drawable. Fixed heights are available up to 1080p. | Native |

Windows and Linux also provide **Auto**, their default before 0.7: native
pixels in fullscreen and the Xbox's 640x480 in a window. The setting is `display.render_height`: -1 is Auto on
Windows/Linux, 0 is Native, and the preset values are their heights in pixels.
Window size remains independent: drag the window edge or change
`display.window_scale` for its initial size. Native follows drawable size changes;
fixed presets keep a stable render size while the window scales the picture.
An unsupported value falls back to 480p on Mac and Auto on Windows and Linux.

On Windows and Linux, `display.frames_in_flight` limits queued OpenGL frames.
The default is three. Values from one through eight set the limit, and zero
leaves pacing to the driver. `display.shader_cache` defaults to true and saves
up to 64 MiB of linked programs per graphics driver under `shader_cache/` in
the save directory. The renderer links from source if a cached program cannot
be loaded. With `debug.gpu_stats` enabled, the log reports cache hits and links.
The OpenGL renderer
limits physical target sizes to the GPU's supported texture dimensions and
releases obsolete screen targets and framebuffers when resolution changes.

On Mac Native Metal, changing Resolution preserves the game's logical width,
480-line coordinates and startup aspect. Renderer and Anti-Aliasing still
require relaunching Halo. Aspect selection and Direct Camera behavior are
unchanged.

Metal commits the accepted backing size after the current Present completes.
It recreates all screen-size color/depth aliases, initializes depth and stencil,
and retains the completed previous-frame image until the first resized Present
replaces it. Fixed-size water targets, authored textures and shader caches stay
allocated. Native defers a change while the drawable is minimized or invalid.

The CPU live-resolution fixture covers Accept/frame ordering, stable logical
headers and query state, history pixels, primary-copy aliases, Native resizing,
and bounded target counts under 20 changes. An isolated 40-second B30 session
also accepted eight changes through the production settings API in one process:
720, 1080, 480, Native, 1440, 2160, 720 and 480. Readbacks matched every new
physical size; the logical canvas remained 738x480 and the guest exited cleanly.
That diagnostic driver is separate from the production menu; actual menu event
fixtures cover Accept, Cancel, save failure and ANGLE visibility. Windows/Linux
live GL rendering still needs platform playtesting.

## Mac input and window behavior

- Escape opens Pause during gameplay and releases the cursor. Within menus it
  goes back; inside the developer console it closes the console.
- F and Backspace retain Halo's B button behavior. Escape is consumed by the
  native behavior even when an older config includes it in the B binding.
- F12 remains the mouse release/recapture shortcut. Menus keep the cursor free.
- Resume captures after Pause closes. Clicking released gameplay also captures,
  and that first click is consumed so it cannot fire a weapon.
- Changing focus, opening native panels and choosing Show Game leave the cursor
  free. Releasing clears held and queued gameplay input.
- The game window retains the native resizable frame, with the title and
  traffic-light buttons hidden. Its top strip can be dragged while the cursor
  is free. Control-Command-F and the View menu still change fullscreen;
  Command-Q quits normally.

Multiplayer networking continues while the local cursor is released.
While an in-game menu is open, its player's movement, aiming and gameplay
buttons are disabled, including actions waiting in the input delay buffer.
The controller continues to navigate Pause and nested settings. Other local
players in split-screen keep their controls unless a shared dialog is open.
The input that closes the menu is consumed before gameplay controls resume.
Campaign and co-op settings inherit the original pause menu's pause flag, so
opening Audio, Video or nested Timer Audio keeps game time and game audio paused.
Closing the menu releases that pause. Multiplayer settings retain the original
unpaused behavior.

## Persistence and verification

The shared settings boundary validates changed rows, preserves unrelated TOML
text, and replaces the config atomically. A failed save keeps the menu open.
On Mac, fullscreen and TOML preferences use separate stores. On Linux and
Windows, fullscreen joins the same config transaction as other preferences.
If storage or the display backend also refuses restoration after an error,
the menu reloads current values and reports that restoration was incomplete.

The Mac Native Metal renderer retains the startup aspect when resizing; dynamic aspect
changes are a separate improvement. Physical-controller split-screen, subjective
audio and cross-platform gameplay need separate runtime checks. See
[building and validation](building.md#validation-and-contribution) for test entry points.
