# Getting started on iPhone (iOS)

You need an **Apple Silicon iPhone running iOS 26.0 or later**, your own
original **USA NTSC** Xbox Halo: Combat Evolved disc image (`.iso` / `.xiso`)
or extracted `maps/` folder, a Mac or Windows PC, and several GB of free space.
PC, Custom Edition, Anniversary, and MCC files do not work.

## Install Halo OG

Halo OG distributes a data-free `.ipa` for sideloading rather than an App Store
build. On a physical iPhone, Halo OG requires
`com.apple.developer.kernel.extended-virtual-addressing`
([Halo.entitlements](../port/ios/Halo.entitlements)), which Apple currently
rejects for free Personal Team Apple IDs — you need a paid Apple Developer
account or signing certificate that supports Extended Virtual Addressing.

1. **Sideload or build:**
   - **Sideload (Mac or Windows):** Download `Halo-OG-ios-arm64.ipa` from a
     published release or CI artifact (or package one locally with
     `python3 tools/ios_build.py --ipa`), then install it with free
     **Sideloadly**, **SideStore**, or **AltStore Classic** signed with your
     Apple Developer account.
   - **Xcode (Mac):** Complete [Apple build setup](apple-build.md) and follow
     the [iPhone build and install steps](../port/ios/README.md#build). Pass
     `--no-bundle-maps` if you prefer to copy `maps/` separately below.
2. **Enable Developer Mode:** Open **Settings → Privacy & Security → Developer
   Mode** on your iPhone, turn it on, and restart when prompted.
3. **Trust your profile:** If iOS warns about an untrusted developer, open
   **Settings → General → VPN & Device Management** and trust your profile.

## Load your Xbox game files

iPhone currently reads extracted map files (`maps/ui.map`), not a raw `.iso` or
`.xiso`. If your build does not bundle maps:

1. **Extract `maps/` on a computer:**
   - **Desktop Halo OG:** Import your disc image once on Mac, Windows, or Linux
     and copy its extracted `maps` folder (on Mac:
     `~/Library/Application Support/Halo OG/Game Data/<import-id>/maps/`).
   - **Or `extract-xiso`:** Extract with
     [XboxDev/extract-xiso](https://github.com/XboxDev/extract-xiso) (see
     [Supply game data to play](apple-build.md#2-supply-game-data-to-play)).
2. **Create `GameData`:** Open **Halo OG** once on your iPhone so it creates
   **On My iPhone → Halo OG → GameData**, then close the app.
3. **Copy `maps/` into `GameData/`** so `ui.map` is at
   `Halo OG → GameData → maps → ui.map`:
   - **Wireless:** Send `maps` (or a ZIP) via **AirDrop** or **iCloud Drive**,
     unzip if needed, and move `maps` into **On My iPhone → Halo OG → GameData**
     in the **Files** app.
   - **USB:** Connect your iPhone and drag `maps` into **Halo OG → GameData**
     in **Finder** (Mac) or **Apple Devices / iTunes** (Windows).
4. **Launch and play:** Reopen **Halo OG**, create a profile, and test a stock
   map. `Documents/GameData/maps/` takes priority over bundled maps.

**Community maps:** iPhone does not auto-download community maps yet. Copy
verified `.map` files from
[approved map downloads](playtesting.md#community-maps) into `GameData/maps/`
and reopen Halo OG.

## Controls and settings

Halo OG runs in landscape. On-screen touch controls appear automatically and
hide whenever a Bluetooth or USB-C gamepad connects.

| Action | Xbox button |
| --- | --- |
| Move / aim | Left / right stick |
| Fire / grenade | Right / left trigger |
| Jump / select | A |
| Melee / back | B |
| Use / reload | X |
| Change weapon | Y |
| Crouch / zoom | Left / right stick click |
| Switch grenade / flashlight | Left / right shoulder |
| Pause / scoreboard | Start / Back |

Open **Settings → Game Settings** (or Pause → **Game Settings**) and choose
**Accept** to save. **Video** defaults to **480p** internal resolution (scaled
by Metal), with **Resolution**, **FPS Limit** (up to 120 Hz on ProMotion),
**Smooth Motion** (30 Hz simulation), **Direct Camera**, and **Asset Quality**
([Video settings](native-settings.md#video),
[Controller settings](native-settings.md#controller)).

## Host or join a game

Match your friends' release (`0.7.x`) and map, allow **Local Network** access,
and avoid isolated guest Wi-Fi. Because iOS blocks UDP broadcast without a
special multicast entitlement, iPhone uses the directory at **games.oghalo.com**
(same-Wi-Fi devices still connect directly over LAN once matched).

1. **Host:** **Multiplayer → System Link → Create Game (Y)**. Keep Halo OG in
   the foreground — iOS suspends background apps within seconds.
2. **Join:** Pick a game in **System Link**, or tap a `halo-og://join/…` invite
   link and select the host in **System Link**.

See [public games and private hosting](system-link-directory.md) and
[Apple multiplayer](apple-multiplayer.md#connect-the-devices).

## If something goes wrong

- **Signing fails on `extended-virtual-addressing`:** Use a paid Apple
  Developer account/profile that supports this capability; do not remove it.
- **No maps found:** Verify `ui.map` is at
  `On My iPhone → Halo OG → GameData → maps → ui.map` (not nested under
  `maps/maps/` and not a raw `.iso`/`.xiso`), then reopen Halo OG.
- **Updating without losing data:** Reinstall with the same bundle identifier.
  Deleting the app removes `GameData` and saves — back them up first.
- **Logs and saves:** Profiles, `config.toml`, and `halo.log` live in
  `Library/Application Support/Halo/` inside the app container (accessible via
  Xcode **Devices and Simulators → Download Container…** or `xcrun devicectl`).

See [reporting a problem](playtesting.md#report-a-problem) and
[iPhone build notes](../port/ios/README.md). Do not share disc images, private
invites, or signing files publicly.
