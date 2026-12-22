# Community maps

Halo OG imports community content into its Xbox-derived engine. The reviewed
JukkisP H1 Performance Build 2.0 Public Beta 3 collection contains 40 maps;
conversion targets Xbox NTSC v5 build `01.10.12.2276`. Follow the
[fidelity policy](xbox-fidelity.md) and [player setup](playtesting.md#community-maps).
Downloads supply complete playable maps: the first 45 as `.map`, the 75 of the
Digsite MP pack as `.ogmap`. The local package-reconstruction experiment has
been set aside.

## One file per map: .ogmap

An `.ogmap` is a whole map in one file. Players need nothing else for it: no
separate `.map`, no asset pack.

```text
map            the converted Xbox v5 .map, byte for byte
information    parts: 4-character name, u16 part version, u16 zero, u32 size, bytes
footer         48 bytes, below
```

| Part | Contents |
| --- | --- |
| `TEXT` 1 | `name=value` lines: `id`, `title`, `pack`, `author`, `sections` (structure BSPs) and `map_sha256` |
| `PICT` 1 | The map list's picture, a 41,088-byte `.dds` from `tools/map_pictures.py` |
| `PLAY` 1 | Reserved for the map's own Forge layouts |

| Footer offset | Contents |
| --- | --- |
| 0 | SHA-256 of the information |
| 32, 36 | Sizes of the map and of the information, 32 bits each |
| 40 | ASCII `OGMP` |
| 44 | The schema the file was written in, one byte |
| 45 | The oldest schema whose readers can play it, one byte |
| 46 | Zero, 16 bits |

Integers are little-endian. The title and the pack are up to 31 printable
ASCII characters, what the menu's font can draw. Files are named by the map's
`id`, the name inside the Xbox cache; players see the title.

The game knows a map by the SHA-256 of its map part alone. A new title,
picture or schema therefore leaves saved layouts, weapon caches and joins
working, and a host with the `.ogmap` can play a guest with the plain `.map`
of the same bytes. Plain `.map` files keep working; an `.ogmap` of the same
name in the same folder is taken first.

### Changing the schema

The file name stays `.ogmap` in every schema, and so do the footer and the way
parts are laid out. The rest can change:

- **A new part, or a new `TEXT` line:** older games skip what they do not know.
- **A part that has to change:** give it a new version. Older games skip that
  version; a file can carry both.
- **A change older games cannot play:** raise the footer's oldest-reader byte.
  They leave the map out of the list and say once that a newer version of the
  game is needed.

The current schema is 2 (`OGMAP_SCHEMA` in `port/linux/include/halo_ogmap.h`
and `SCHEMA` in `tools/ogmap.py`). A game reads every schema up to its own.
`python3 tools/ogmap.py migrate FOLDER` brings files to the newest one with the
steps in its `MIGRATIONS` table; it never touches the map part.

### Making the files

```sh
python3 tools/ogmap.py pack chillout_new.map --title "Chill Out" --author "Name" \
  --picture chillout_new.dds --output maps/
python3 tools/ogmap.py pack-all tools/map_packs/digsite-mp.json \
  --maps CONVERTED --pictures PICTURES --output maps/
python3 tools/ogmap.py show maps/chillout_new.ogmap      # also checks the map in it
python3 tools/ogmap.py unpack maps/chillout_new.ogmap --output chillout_new.map
```

A pack's names live in `tools/map_packs/`. Pictures come from the game itself:
`tools/map_pictures.py take` photographs maps from several places, `sheet` puts
them side by side, and `make` turns the chosen ones into `.dds` files.

Shared asset packs between maps are not supported. Each map carries its own
assets, as Xbox caches do, so an update to one map cannot break another.

## Forge layouts

A layout is what a player builds on a map in the [Forge editor](playtesting.md#forge-prototype).
It is a small private file of its own (schema 1, `OGMP` at the start), bound to
one exact map. Geometry, collision, textures, sounds, scripts and original
placements stay in the map; a layout carries only additions. Live joins send
the same bytes.

The map author chooses a location, team, game type and pickup interval.
An exact pickup stays pinned. A weapon role resolves to a definition the
map already contains, then goes through the host's native weapon-set rules.
Power roles start at 120 seconds, other pickups at 30. The countdown starts
when a pickup is taken or removed. Carrying an item never deletes it on respawn.
These timers apply only to Forge additions. Fiesta starting loadouts and
original item collections keep their own rules.

Flag stands, the ball, hills and Race checkpoints can be placed too. A mode
with any placed objective uses those instead of the map's own; the other modes
keep the map's. The editor lists what a mode still misses. Only playtesting can
establish fairness or scoring behavior. Changing the editor filter leaves match
rules alone. Saved layouts are listed after their map when hosting.

### Layout format

All integers are little-endian. The first 40 bytes contain ASCII `OGMP`,
version 1 as a 16-bit integer, the 16-bit placement count (0–128) and
the 32-byte SHA-256 of the map. Each placement takes 20 bytes.

| Offset | Contents |
| --- | --- |
| 0–11 | Signed 32-bit X, Y and Z in 1/256 world units, each within ±5,000 units |
| 12–13 | Approved map tag index or one of the reserved IDs below |
| 14 | 0 for all types, 1 CTF, 2 Slayer, 3 Oddball, 4 King, 5 Race |
| 15 | Pickup respawn in seconds, 0 for 30 or 15–180 in increments of 15 |
| 16–18 | Yaw, pitch and roll in 15° steps from 0 to 23 |
| 19 | A hill's size in half units, 0 for 4, or a teleporter's link number; zero for the rest |

IDs `fff0`–`fff3` select explosive power, precision power, close-range
specialist and standard automatic weapons. IDs `fffe` and `ffff` add red
and blue starts. `ffe0`–`ffe6` are the red
and blue flag stands, ball start, hill, Race checkpoint, teleporter entrance and
exit. Scenery applies to every mode. Only pickups have
timers. The last 32 bytes are the SHA-256 of the preceding bytes. The checksum
detects damage. Each peer still verifies the map, catalog, bounds, valid
placement space and budgets. Empty drafts save locally. Live transfers
require at least one placement. The local prototype's `.hogf` slots remain
readable.

### Import and distribution

Keep raw Custom Edition and MCC caches as inputs to the
[offline importer](map-conversion-pipeline.md). A converted map needs
validation before it is packed and distributed. A layout belongs to the exact
map it was made on: a different conversion is a different map, even under the
same name. A layout cannot supply a weapon the map lacks.

[Managed downloads](#managed-storage-and-downloads) carry both `.map` and
`.ogmap` files; [publishing](map-publishing.md#ogmap-files) explains how a file
gets there.

## Runtime support for compatible v5 maps

Place an `.ogmap`, or a compatible v5 `.map`, in the active data root's `maps/`
directory and restart. [Map Packs](native-settings.md#map-packs) filters the host and Forge lists.
Discovery keeps the original 13 maps in order, then appends Community and
Digsite MP, sorted by title within each pack, up to 256 entries total. Headers must have
a recognized regional build, multiplayer type and a name matching the filename,
ignoring case. Names are 1–31 ASCII letters, numbers, spaces, underscores or
hyphens; stock-name duplicates are skipped. Native disk caches are bounded at
512 MiB and the original tag arena remains 22 MiB.

A community map loads with a 64 MiB texture cache and an 8 MiB sound cache, as
full-arsenal Fiesta maps do; the Xbox's own maps, the menu and the campaign keep
the original 22 MiB and 4 MiB. The memory is set aside at the larger size from
the start and the caches keep to the budget of the map
(`port/linux/include/halo_port_capacity.h`). 64 MiB is what the 128 MiB Xbox
memory window has room for on every platform.

Converted maps carry textures of up to 2048x2048, 5.3 MiB each, and one frame of
a match can want more than 64 MiB of them. When a frame fills three quarters of
the cache, the largest textures give up their top mipmap level for the rest of
the map, then the next largest, until a quarter is free again
(`texture_cache_relieve_pressure`). Lightmaps, cube maps and textures without
levels are never reduced, and nothing is on the original budget.

A texture that still finds no room is drawn with a default for that frame. The
engine logs that as `YOU GOT STABBED` in `debug.txt` (`SOUND CACHE BLOWN` for a
sound) and writes `stabbed.txt`. Both Mac map smokes fail on either phrase:
treat it as a budget failure to fix in the map or the arena.

A v7 cache cannot be converted by renaming it or changing its version field.
Passing header checks does not establish support for every tag or game mode.

Replacing a map under the same name invalidates its persistent decompressed
copy. Native builds verify the physical source file's SHA-256 at startup and
each actual map-load request, alongside the cache header, before reusing a
slot. A successful copy records that digest in a small `z/cacheNNN.source`
sidecar; older slots without one are recopied automatically. This also handles
authoring tools that leave the Xbox checksum at `0xFFFFFFFF`, and revisions
whose header fields remain identical. Verification streams the file and can
add load time for large maps. It does not modify the source map or its checksum.

## Managed storage and downloads

Mac first launch accepts an original Xbox disc image or extracted maps folder.
Folder selection offers **Copy and Manage**, **Use This Folder**, or **Cancel**.
Copies/imports preserve their sources, earlier imports and existing destination
files; a failure preserves the previous selection. Data-root changes apply on
the next launch. Importing original data does not upload it.

```text
~/Library/Application Support/Halo OG/
  macos-settings.json
  config.toml
  Game Data/<import-id>/maps/
  Community Maps/maps/
```

Settings, profiles, saves, logs and verified community maps live outside the
app bundle and survive updates. Legacy `Halo CE Universal` data is copied
without deleting originals or replacing existing Halo OG files.
Windows saves use `%APPDATA%/Halo OG`; Linux uses `$XDG_DATA_HOME/halo-og`
or `~/.local/share/halo-og`. See [player setup](playtesting.md) for each build's
configuration, data location and download controls.

The `test-v0.3.0-net11-maps1` testing release and current main builds enable
background downloads on Mac, Windows and Linux with fresh settings. Once
compatible original NTSC game data is available, they queue all approved
community maps. Saved opt-outs remain off. Mac Settings controls
downloads; Windows/Linux use `community_maps.auto_download` in `config.toml`
beside the executable. The older `test-v0.3.0-net11-dmg2` Mac build requires
opt-in, and its Windows/Linux builds require manual community maps. Android
still installs matching maps manually.

The iPhone app downloads them too, over Wi-Fi while it is open, without asking
first. The switch in **Settings → Apps → Halo OG** turns that off; whoever
chose **Skip** in an earlier version stays off. The app stores verified maps in
`Library/Application Support/Halo/Community Maps/maps/`.

There are two catalogs. `catalogs/testing/current.json` lists the `.map` files;
released games refuse it whole if it says anything new, so its format stays as
it is. `catalogs/testing/ogmaps.json` lists the `.ogmap` files and can grow:

- Games skip entry fields they do not know, and maps whose `reader` is a later
  schema than theirs. The fields there now keep their meaning.
- `info_sha256`, the digest in the file's footer, names the edition of a map.
  When the catalog has a new edition under the same name, games that have one
  listed in `replaces` get it. On Mac and iPhone the old one plays until then.
  Any other file of that name is the player's own and stays.
- A map in both catalogs comes as its `.ogmap`. If one catalog cannot be read,
  the maps of the other still come.
- Mac and iPhone skip an `.ogmap` that is already in the game's own maps folder.

Mac stores downloads in `Community Maps/maps/` above; Windows/Linux store them
in the active game data root's `maps/` directory. Transfers run off the
simulation thread. Exact size, SHA-256 and Xbox v5 identity are verified before
exclusive publication; different same-name files are preserved. Verified maps
remain usable offline. Restart Windows/Linux after completion to refresh map
discovery; see [player setup](playtesting.md#community-maps) for progress,
controls and manual downloads.

Hosted community caches retain their required embedded Halo dependencies.
They exclude standalone disc images and separate stock, campaign and UI map
files; players supply original game data themselves. Downloads install directly
without tag extraction, Invader or a reconstruction toolchain.

The nonsecret Mac endpoint configuration is
[`map-downloads.json`](../port/macos/map-downloads.json). The publisher is
`https://dl.oghalo.com/`; the catalog is `catalogs/testing/current.json`.
Upload credentials stay outside the client in the approved 1Password environment.
See [publishing](map-publishing.md) for the operator workflow.

Uncut Fiesta and All Fiesta request a separate hidden weapon cache for the
selected logical map. These variants contain the whole map plus the shared
weapon dependencies because the engine reads one compiled map cache at a time.
The published generation-one library has 58 variants, about 2.18 GB; Prisoner
alone is 34 MiB. Mac, Windows and Linux download only requested variants through
`catalogs/testing/arsenals-v2.json`, under the same download preference as
community maps. Older clients keep using
the unchanged 54-entry `arsenals-v1.json` inventory. The v2 delivery endpoint
uses the same generation-one cache/manifest format and weapon pack. See the
[weapon-cache guide](weapon-pack-maps.md) for publication status and manual
installation. Ordinary modes keep using the original map files.

The downloader verifies the original-map SHA, catalog identity, cache and flat
manifest before reporting readiness. Mac installs pairs in
`Community Maps/maps/arsenal/v1/`; Windows/Linux use the active data root's
`maps/arsenal/v1/`. Different existing files are preserved. Selection waits for
the download and asks you to select the option again; a compatible joining
client waits automatically for the host's exact arsenal revision. Android
continues to install matching pairs manually. See the
[weapon-cache guide](weapon-pack-maps.md) for preparation and publication.

## Reproduce the imports

For new cache formats or custom weapon sets, use the separate
[conversion guide](community-map-conversion.md). Its authored-first workspace
and reviewed overlays differ from the stock-first H1PB policy below.

Run from the repository root and choose fresh output directories under `build/`.
Supply the source package's `maps/` and `tags/` and your own original NTSC caches
(`assets/maps` by default, or `--stock-maps`). Never run executables supplied by
the map package.

```sh
python3 tools/community_maps.py inventory \
  --package /path/to/H1PB-Beta-3 \
  --output build/community-maps/inventory-new

python3 tools/community_maps.py build \
  --package /path/to/H1PB-Beta-3 \
  --invader-bin /path/to/reviewed-toolchain/build \
  --invader-manifest /path/to/reviewed-toolchain/source-manifest.json \
  --all --output build/community-maps/imports-new
```

The importer authenticates helper hashes and Invader revision
`7d25a855f5ef9e4ab8407abf490b21f8780abf27`.
[`jukkis-beta3.json`](../port/maps/jukkis-beta3.json) pins scenario hashes,
allowed scripts and cleanup prefixes. Changed scenarios/scripts require review.
Repeated `--map` selects a cohort; omitting `--all` and `--map` selects Downrush.
Batch builds continue after a per-map failure; inspect `build.json` before staging.

After [building the Mac app](apple-build.md), stage a separate local candidate:

```sh
python3 tools/community_map_candidate.py \
  --imports build/community-maps/imports-new \
  --high-refresh --practice-launchers \
  --output build/community-maps/candidate-new
```

The candidate verifies map/stock input hashes, uses separate saves and retains
original HUD art and 30 Hz simulation. `--high-refresh` enables interpolation;
otherwise it uses the 30 FPS reference profile. Practice launchers run offline
one-player Slayer. Keep source folders available: the candidate uses local links.
This is local staging, not installation or publication.

## Import policy

Stock dependencies take precedence: extract Blood Gulch first, then fill missing
assets from `a10` and `ui`. Preserve authored geometry, collision, lighting,
textures, devices, spawn/item positions and required custom assets. Convert
Gearbox models to Xbox models and rewrite references in copied tags.

Remove the reviewed NHE host setup, countdowns, timer/waypoint aids and optional
garbage-collection scripts. Where required, a startup script removes only the
reviewed `spawn_marker` and `randoms` training objects. Octagon B needs no such
cleanup. Do not remove authored doors, lights, fans or other devices. Combat-AI
encounters are rejected for this profile.

Four stock-name variants use `h1pb_chillout`, `h1pb_hangemhigh`, `h1pb_prisoner`
and `h1pb_wizard` throughout scenario identity, cache name and network lookup.
Stock lookup cannot replace authored level content. Weld's extended Chicago sky
shader is converted to Xbox-supported Chicago form while preserving its authored
layers; compare its appearance during testing.

Stock recompilation repairs are limited to unused vehicle-gun AI firing
references, the Scorpion headlight flare bitmap index and its secondary-fire
bullet effect-location index. Manifests record before/after hashes, substitutions,
removed scripts, conversions, scenario identity and output SHA-256. Source files
remain intact; extracted original tags are local conversion inputs. Reviewed
complete community caches can be hosted separately from the client.

## Validation

**Octagon B has no blue CTF spawns**; do not advertise it as accepted for CTF.
Compiler warnings and missing Race/spawn data require per-mode checks. Test
collision, spawn/item behavior, authored devices, sky/lighting, weapon/audio
behavior, controllers, transitions and longer sessions. Builds and short Slayer
load/render checks do not certify every mode or original-Xbox fidelity.

Run gameplay/network probes sequentially with fresh saves and output folders:

```sh
python3 tools/macos_multiplayer_smoke.py \
  --mode invite --seconds 70 --map downrush \
  --map-source build/community-maps/imports-new/downrush/maps/downrush.map \
  --reference-profile --output build/community-maps/network-new
```

Same-machine probes do not establish physical cross-platform or Internet/NAT
play. Keep generated maps, logs, saves and private invites out of Git.

For a custom weapon set or objective-mode acceptance, use the separate
[community multiplayer harness](community-multiplayer-testing.md). The older
smoke above uses synthetic damage/kill diagnostics by default; it establishes
connection and lifecycle evidence, not actual projectile damage or objective
scoring. Bind the reviewed map and frozen runtime by hash, exercise ordinary
inputs, and assert the relevant state on both peers.
