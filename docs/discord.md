# Discord activity

Halo OG publishes a Playing activity through the Discord desktop client's local
RPC connection on Mac, Windows and Linux. Presence stays active while the game
is open, including menus, campaign and local multiplayer. It also works with
`network.online = false`. Discord must be running with activity sharing enabled
for other people to see it.

When hosting an internet game, the activity includes the existing private party
and invite. Leaving that game removes its party and join secret while keeping
the Playing activity. Closing Halo OG closes its connection to Discord. An empty
`discord.application_id` disables the integration.

## Match stats

Match sharing starts off and operates independently of Playing activity.
On Mac, Windows and Linux, choose **Settings → Game Settings → Multiplayer →
Link Discord**. On Mac, **Halo OG → Link Discord for Stats** and the helmet
menu open the same link. You can also use **Match Stats** in Mac Settings.
From the web, select **Open Halo OG** on the [Link game](https://stats.oghalo.com/#link)
or [private test](https://stats.oghalo.com/#test) page. If the browser asks,
allow it to open the game. The game opens the confirmation in your default browser.
Check the six characters against Multiplayer settings and approve the displayed
Discord account or sign in. Sharing requires a separate opt-in.
Select **Return to Halo OG** or switch back yourself. The game picks up
approval automatically. No code entry is needed. In the main menu, open
**Settings → Game Settings → Multiplayer** to see the linked Discord
`@username` and check which account will receive the results.

The desktop launcher accepts exactly `halo-og://stats/link`,
`halo-og://stats/test` and `halo-og://stats/return`. They start a link or
bring the game forward. They carry no credentials and cannot disconnect
or replace an existing session. Only the original game can claim approval.

Choose **Disconnect Stats** to stop sharing. The session ends when you quit
or after 24 hours, whichever comes first. If your game cannot open a browser,
visit [Halo OG stats](https://stats.oghalo.com/#link) directly, open the
console with F2 on Mac or backtick on Windows and Linux and enter
`stats link CODE` within ten minutes. Keep this one-time code private.
Type `stats` for status or `stats off` to disconnect. The menu and console
share one session. The [privacy page](https://stats.oghalo.com/#privacy)
lets you remove your public profile and revoke outstanding links.

To try a link without sharing results, select **Test the connection privately**
on the page the game opened. For up to one hour, the site validates reports
and discards them without recording a profile or match. Choose **End Private
Test** and link again to start sharing.

Each participating machine links local player one. At the end of a network
game, it sends the map, rules, round identifiers and numeric scoreboard over
HTTPS. No player names, invites or hardware IDs come from the game. Only
linked players appear by username. Other split-screen seats contribute to
the team score. Sharing requires online play and a linked host with public
games enabled. A client can send a comparison report even if the host has
sharing off. The site discards unmatched client reports.

Choose a [Pro game type with a blue check](performance-options.md) and play
to the target. Weekly standings require matching results from the host
and an opponent on another machine. The site records other shared games in
history. Team Slayer Pro with two players per team has its own doubles board.
The week begins Monday at 00:00 UTC.

## Developer application

Discord gets the game title from the application's registered name. Setting
activity details or an image tooltip to Halo OG does not change that title.

1. Create an application named **Halo OG** in the
   [Discord Developer Portal](https://discord.com/developers/applications), or
   rename an existing application you own.
2. Copy the public **Application ID** from General Information. No bot token,
   client secret or OAuth login is needed for this local presence integration.
3. Set the existing `discord.application_id` in your local `config.toml` to that
   ID, then restart the game. To ship this application to every player, update
   the shared default in `port/linux/src/port_config.c` and the matching Discord
   URL scheme in `tools/macos_build.py`.
4. Optionally upload an image named `logo` under the application's Rich Presence
   art assets. The game uses that asset with the tooltip Halo OG.

The default application is **Halo OG**, `1556496882329460736`. Existing saved
configs holding the previous bundled Halo CE ID, `1553978809840050229`, use the
new application at runtime without rewriting that saved value. Empty and custom
IDs are preserved, and `HALO_DISCORD_APPLICATION` still overrides the file.

Halo OG registers `halo-og://` for multiplayer invite links and
`discord-1556496882329460736://` for Discord launches. Its Mac bundle identifier
is `local.halo.og`, so installing it alongside the original fork keeps each
application's launch handlers separate.

## Validation

Run the production presence fixtures without Discord or game data:

```sh
python3 -m unittest tools.test_discord_presence tools.test_match_stats tools.test_performance_cards
```

After a Mac build, run the real game against a private mock Discord socket:

```sh
python3 tools/macos_discord_smoke.py
python3 tools/macos_discord_smoke.py --offline
```

These checks use isolated saves and settings. They verify the activity payload
and invite handling without changing the player's Discord activity. The title
and visibility still require checking the real Discord client with the configured
developer application and the player's activity-sharing settings.
