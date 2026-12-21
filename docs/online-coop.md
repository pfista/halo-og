# Two-player Online Co-op

This experimental mode requires a matching build on both machines and the
stock campaign maps. One machine hosts the simulation. The existing Cloudflare
directory helps players find each other when online play and public listings
are enabled. Gameplay uses the existing System Link connection or encrypted
peer transport. No new worker or directory deployment is required.

## Playing

1. Choose **Multiplayer → Online Co-op**, immediately below **Cooperative Play**.
   Local Cooperative Play still takes two controllers on one machine.
2. The host presses **Y** for **Create Game**, chooses the mission on **Load
   Level**, then chooses the difficulty. These are the campaign menus with
   their original pictures, descriptions and difficulty emblems.
3. The guest selects the host from **System Link Games**. The details pane
   shows the mission, difficulty and player count. The lobby uses the Split
   Screen console and controller panel. Match the host name on both machines.
4. The host starts when both players have joined. **X** in the lobby toggles
   **Partner View** on just that machine. It starts off and lasts for the
   running application. With it on, the local player is on top and a camera
   following the partner is below. The second view is rendered locally from
   replicated state. It does not stream the partner's screen, HUD, weapon
   overlay or zoom. Cinematics and periods without a valid partner camera use
   a single view.

## Session rules

- The directory entry uses `Co-op`, version `0xC001`, two seats and the
  difficulty (0–3) in the existing score field. Only an open lobby with one
  player is listed. Competitive discovery keeps its regular version. The
  directory supplies a hint. Admission requires the host's advertisement,
  a reliable co-op hello and the canonical stock level path in game settings.
- A campaign uses no competitive game engine. The server requires two
  distinct machines, one controller per machine, before it can start. The
  client checks the roster too. No extra starts, vehicles, competitive
  options or campaign script edits are needed.
- The host runs campaign scripts and AI at 30 Hz. Guests receive actors,
  objects, device motion, structure changes, cinematic presentation and
  scripted HUD events. Host checkpoint restore keeps network time moving
  forward and refreshes the guest's world, including units with reused IDs.
- On a wipe, the host restores an in-memory checkpoint if available. Without
  one, both return to the lobby. A win returns both to the lobby with the
  next mission selected when one exists. A local pause menu cannot stop or
  restart one side of the game. Online sessions do not use the solo save
  slot for persistence.

## Verification

Use a local macOS build and a new output directory for each run. Both game
processes use isolated saves. The smoke test disables public listings.

```sh
python3 -m unittest tools.test_online_coop tools.test_game_directory tools.test_solo_multiplayer_start tools.test_teammate_view tools.test_game_settings
python3 tools/menu_layout_check.py --tour online-coop --output build/coop-menu
python3 tools/macos_multiplayer_smoke.py --mode invite --map a30 --variants coop --seconds 52 --coop-wipe --output build/coop-invite
```

For a LAN run, use `--mode lan` and two distinct configured local addresses
with `--host-address` and `--client-address`. Check that each side owns a
different player, the guest sees the optional camera, both die and both are
alive after the host restores. For a competitive regression, run the same
tool with `--map bloodgulch --variants slayer` and omit `--coop-wipe`.

Before release, test separate machines on separate networks, public discovery
through the directory, controller navigation, disconnects and the complete
campaign. Include the blast door on The Pillar of Autumn, the gravity lift on
The Truth and Reconciliation, elevator rides, vehicles, cutscene skips, wipes
across structure changes and natural mission transitions. Triggering a win
from the console checks the lobby transition only. See the
[upstream decisions](xbox-fidelity.md#two-player-online-campaign-prototype-december-21-2026).
