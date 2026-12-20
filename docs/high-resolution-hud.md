# Optional Upres assets

Choose **Settings → Game Settings → Video → Asset Quality**, then select
**Original** or **Upres**. The same control is available through Game Settings in
Pause. Accept saves the choice and the game draws with it from the next frame;
Cancel discards it. Upres is the default since 0.7; Original keeps the maps'
own artwork.

The setting retains `display.high_res_hud` in `config.toml` as a legacy key, so
an existing enabled HUD preference becomes Upres without a migration write.
That one preference controls HUD redraws, controller buttons, scalable font
glyphs and menu title artwork together. Both ANGLE and native
Metal on Mac, plus Linux, Windows, Android and iOS, use the same embedded assets
and shared menu/save boundary. This
changes local presentation, without changing simulation, gameplay or networking.

Upres uses 71 embedded HUD sheets in `port/assets/hud`: 68 are eight times
their original dimensions and three are four times. They cover shield/health
and ammo meters, counters, panels, radar, reticles, waypoints, damage arrows and
scope artwork. The game retains the original tag-based size, position and
texture layout. Larger textures use linear filtering and mipmaps.

These assets are hand-drawn SVG reconstructions of Halo PC HUD artwork by
MrBruh, based on reference photos by Aerocatia, remapped and aligned to the
Xbox sheets by `tools/hud_assets.py`. They are authored redraws, rather than
recovered high-resolution Bungie originals.

Thirteen reticles are the PC HUD sheet's own drawing where it matches the Xbox
sprite, each fitted to that sprite's size and place (OpenCE `9da2a45ff`): the
assault rifle, pistol, shotgun, plasma pistol, plasma rifle, needler, rocket
launcher and Wraith, Banshee, Ghost, Shade, the reticle with no weapon, the
small chevron and the unused flamethrower's. The Warthog's and Scorpion's keep
the earlier redraw: the sheet has only variants of them.

The sniper rifle's sheet is OpenCE's as well. It holds a rounded reticle of
OpenCE's own drawing and the scope's 2x and 10x labels. No redraw has those
labels (the PC's say 2x and 8x), so OpenCE set them in Overpass 900. The owner
compared them with labels outlined from the map's own texels and chose
OpenCE's. They are the one place Upres text is not drawn in Halo OG's own
fonts; Overpass's licence is in `port/assets/fonts`.

## Controller buttons and sheets without a redraw

`port/assets/buttons` holds eight more textures, made by
`tools/button_assets.py` from redraws by saulob (OpenCE `c72962a73`,
`775015e87`): the A, B, X and Y beside the menus' key labels, the smaller A and
B of the dialogs, Pause and the settings pages, and the buttons of the two
message icon sheets. The letters are drawn shapes fitted to the map's own
letters, not a typeface's.

In a game the Xbox draws a prompt's button from one white oval with the letter
cut out, tinted with the colour the map gives that button. The Upres button is
that same stencil redrawn inside the sheet the game already draws, so its tint,
size and place stay the map's. OpenCE's separate coloured button pictures, its
three button styles and its trigger and thumbstick pictures are not used.

The message icon sheets also hold pictures and words that have no redraw. A
texture drawn for only some of a sheet's sprites is laid over the sheet's own
art, which the game enlarges when it first draws the sheet. Ten sheets have no
redraw at all and are drawn from their own art enlarged four times with
Catmull-Rom interpolation (adapted from OpenCE `f8b3eecb3`): the five campaign
vehicle labels, the warnings under the reticle and the remaining message
pictures. This straightens edges a little; it adds no detail. None of the
maps' art is stored in the game's files, and each of these textures is still
made only for a bitmap with the expected pixel checksum.

Before and after, from a live game on Metal at 1440 lines:

![Reticles in Original, Upres before and Upres now](images/upres-hud-reticles.png)

![Buttons in a prompt and in the menus, before and now](images/upres-hud-buttons.png)

What was taken from OpenCE, what was left out and why, and what was checked
are in [the fidelity policy](xbox-fidelity.md#upres-hud).

## Fonts and menu artwork

The font/menu extension selectively ports upstream commit
`0182da817285b67eee8264663ca79f7c32d66b5e` for the text machinery and the
title pictures. The text fonts themselves are Halo OG's own since 0.7:
`OGMenuLarge.ttf` for `ui\\large_ui`, `OGMessage.ttf` for `ui\\interstate` and
`OGMenuSmall.ttf` for `ui\\small_ui`, each rebuilt from its tag's own letters
by `tools/og_font.py`, with no other typeface. Glyphs are rasterized at the
renderer's pixel scale while the game's original font tags still control
character advances, wrapping, colors, shadows and clipping.

A font rebuilt from its tag has that tag's pixel as its unit (`units_per_pixel`
in `fonts.json`), so each glyph is drawn from the pen on the baseline, where
its outline lies, and falls where the original letter does. A font without
that mark is a substitute typeface, as Overpass was through 0.6: it is sized
by the tag's capital height, and each glyph is drawn into the rectangle the
original glyph's ink occupies, measured to a part of a pixel, so letter sizes,
letter spacing and line widths are the original's. Either way a glyph's drop
shadow is drawn at half the darkness of the original's: the original glyph's
soft edge shows about half of its shadow, and a sharp glyph would show all of
it. Unsupported fonts/characters or atlas failures use original bitmap text
for the entire string. Original mode creates no replacement glyph atlas.

How the fonts are rebuilt: the maps store a letter's pixels in 16 levels that
are evenly spaced shares of a pixel, kept through a curve that lifts the faint
ones (one fifteenth of a pixel is stored as 104 of 255). Read as brightness,
every stroke comes out about a third of a pixel too heavy and small counters
close. Decoded, the smoothest shape that every pixel would store the same way
is the letter's outline; pixels on straight level or upright edges and their
corners are filled exactly, so stems and bar ends stay straight and square.
The version label on the main menu is the console's font,
`old tags\\internal system plain`, rebuilt the same way (`OGConsole.ttf`) and
drawn at three quarters of its size through a font tag the game makes for it,
`ui\\og_build_label`; with Original assets the label is the console font as the
maps have it. The fonts are under review letter by letter. `tools/font_lab.py` writes the
pages for that: the original text above each candidate, with a measured
difference, and `--review` for only our own font's weight and letters.

The 34 menu title images in `port/assets/titles` replace text already authored
as bitmaps: 33 are 4× and one is 2×, capped at 2048 pixels. Their manifests retain
the English text, original bitmap dimensions, per-letter positions and pixel
checksums. Original backgrounds/glows are enlarged where possible. The titles
use Newtown-derived OpenCE glyphs; that font name does not rebrand the game.
These are substitutes with similar outlines, not recovered Bungie
high-resolution originals; rebuilding the title lettering from the pictures
themselves is planned. Asset provenance and license notices are in
`port/assets/fonts` and packaged with every platform.

No upstream menu definitions, navigation, PC menu layout or postgame report
redraws are imported. The postgame report retains its original panel and layout;
its text follows the same optional font substitution as other text using the
supported tags. The game takes up an accepted choice between frames, so every
replacement in a frame belongs to one choice: each renderer then asks again
which bitmaps have a texture, and keeps the textures it has already made
(adapted from OpenCE `b9e393c00`).

Only a bitmap with the expected original dimensions and pixel checksum can use
its replacement. Modified or localized bitmaps retain their own artwork. A
decode failure also retains the original bitmap. Native Metal caches each
replacement, uploads a full RGBA mip chain, and preserves the
original meter thresholds while using the redraw's edge-coverage channel.

On iPhone with Upres enabled, the first gameplay map prepares the matching
full-screen pistol and sniper scopes, range markings and ammo sheets during
loading. Standalone textures are ready before zooming, but the renderer
still checks each map bitmap before using them. The pickup prompt combines
the map's own artwork with controller icons, so it goes through the normal
bitmap loader and checksum check. Other replacements load on demand.

The shared GLES path also forces unbiased linear mip filtering for redraws.
On drivers without native border clamp, it corrects each selected mip's border
footprint before trilinear interpolation. Original texture filtering and border
behavior remain unchanged.

## Render resolution

Asset resolution and framebuffer resolution are separate. Native Metal uses
the selected physical render size. Linux/Windows fullscreen OpenGL uses the
display resolution, while their windowed mode uses the original 640×480 target.
On iPhone the Native setting renders the world and HUD at the drawable's
resolution while keeping the original 480-line logical coordinates.
Mac ANGLE and Android currently render the world and HUD into a 480-line
target, then enlarge it to the drawable. Redraws improve outlines/filtering in
those targets, but cannot provide the same display-resolution detail as native
Metal. This option does not raise their world-rendering resolution. A separate
HUD presentation pass would need to preserve world-dependent blending,
split-screen viewports and overlay order before removing that limit.

For artwork review, `tools/hud_assets.py check` creates original / reduced redraw
/ full-resolution redraw comparisons from a user-supplied Xbox map. Compare
reticle centers, silhouettes, line thickness, transparency, meter fill and scope
alignment at both original and higher resolutions. A successful upload or smoke
test does not establish Xbox artwork parity. Keep Original available for those
comparisons.

## Local validation

October 5, 2026 checks on Apple M5 Max passed both renderer builds, menu
save/cancel/rollback and layout checks, and exact decoding of all 69 PNGs.
The Metal GPU fixture passed 269 meter, alpha-test, blend and authored-border
cases, including fractional mip levels. The CPU draw packer also retained all
126 original captured draw outputs byte-for-byte.

Separate nine-second Blood Gulch runs passed Metal API validation in Original
and High Resolution at 1440×1080. Original uploaded no replacement textures;
High Resolution uploaded 16 sheets once each. A further High Resolution run
passed at the actual 3600×2338 native fullscreen drawable. All runs exited
normally and produced five captures. Counter, meter, radar and reticle artwork
was inspected; this is bounded local coverage, not a complete weapon/scope,
split-screen, campaign or retail Xbox appearance certification.

Local evidence is retained under `build/hud-hires-20261005-runtime-attempt3`,
`build/hud-hires-20261005-native-runtime-attempt1` and
`build/metal-poc/hud-hires-validation-20261005-border`. Captures, game data and
binaries stay outside source control.

The cross-platform follow-up passes 25 asset/menu/settings tests, including all
five menu platform variants and six build graphs (the two Mac renderers).
The portable decoder fixture uses the game's bundled zlib and compares all 69
sheets against Pillow. It needs no host zlib library or shared-library exports.

Mac ANGLE passes 279 production GLSL/sampler GPU cases: 192 meter cases, 77
forced border-fallback mip cases, eight point/linear controls and two mip-bias
controls. The earlier 36,504 original border comparisons also pass. Two isolated
nine-second Blood Gulch runs exit normally with five captures each: Original
uploads no replacement sheets, High Resolution uploads 16 sheets once each,
with no GL or Metal API validation errors. Captured ANGLE targets are 640×480,
presented to a 2560×1920 window drawable. The iOS shared game image compiles and
embeds successfully; no iOS device was played in this validation.

Evidence: `build/hud-cross-platform-20261005-angle-runtime`,
`build/hud-glsl-validation-20261005` and
`build/hud-cross-platform-20261005-metal-gpu`. CI now checks asset decoding and
menu/build wiring on Linux, Windows, Android and Apple, runs the GLES pixel
fixture on Linux and Mac, and compiles the iOS guest. The Linux/Windows/Android
full builds already run in their respective jobs. These new CI changes have
not been run remotely; other-platform GPU/device playtests remain unverified.

### Font/menu extension validation

The separate font/menu extension passes 19 compiled text tests using the real
parser, glyph rasterizer and submission callbacks: styles/highlights, original
advances and wrapping, tabs/paragraph clipping, colors, shadows, whole-string
fallback, allocation failures, atlas exhaustion and GL disposal/recreation.
Seven native adapter tests verify ordered immutable payloads, independent
dirty-row revisions and unchanged-string reuse. A 32-row update of a 2048² atlas
uses 256 KiB after its initial 16 MiB upload, and fits a 1 MiB packet budget.

The asset fixtures decode all 103 PNGs exactly against Pillow, verify embedded
font bytes and deduplication, and cover all six platform build graphs. All 34
title dimensions, formats and CRCs match the local Xbox `ui.map`; its SHA-256 is
recorded in `port/assets/titles/README.md`. Shared menu save/cancel/rollback tests
pass with Asset Quality labels and preserve the existing saved HUD preference.

Native Metal passes 299 GPU cases, including 30 stock-text coverage, tint,
shadow and blend probes. Mac ANGLE passes 333 cases, including 24 probes using
real committed-font glyph coverage. Both Mac renderers compile and the iOS
shared guest compiles/embeds. These checks do not certify other-platform devices
or a renderer-wide context-loss recovery path.

Four isolated nine-second main-menu runs (Original and Upres in each Mac
renderer) exit normally with five captures each and no API validation errors.
Upres uploads the menu title replacements and glyph atlas; Original uploads
neither. Captures retain the original menu placement and show sharper titles and
version text in Metal. Two additional Metal Blood Gulch runs in Original/Upres
exit normally with three/five captures and no API validation errors.

Evidence is retained under `build/asset-quality-menu-20261006-attempt2`,
`build/asset-quality-game-20261006`, `build/hud-glsl-text-validation-20261006`
and `/private/tmp/halo-native-text-validation`. Runtime captures, map data and
binaries stay outside source control. The first menu smoke attempt used an
invalid validation-layer environment value; it failed before rendering, and
the corrected attempt above supplies the runtime evidence.

The standalone Mac GLES probe prepares ANGLE's sibling GLES library link before
loading EGL, matching the app builder. Its RGBA8 pixel checks propagate a half
code of filtering precision only where fractional coverage enters the meter,
text or linear-filter equations. Original point sampling, exact authored-code
samples and discard controls retain the original float tolerance. This accounts
for the Linux CI sampler rounding green coverage from .25 to 64/255; the
resulting meter-alpha difference matches the independent reference equation.
Four focused tests and all 333 Mac ANGLE GPU cases pass with these controls.
The updated Linux GPU run remains a separate CI requirement.
