# Getting started on iPhone (iOS)

You need an **Apple Silicon iPhone running iOS 26.0 or later**, your own
original **USA NTSC** Xbox Halo: Combat Evolved disc image (`.iso` or `.xiso`)
or extracted `maps/` folder, a Mac or Windows PC (for installing the app and
extracting maps if starting from a disc image), and several GB of free space.
PC, Custom Edition, Anniversary, and MCC files do not work.

## Install Halo OG

GitHub Releases does not publish a signed `.ipa` yet. On a physical iPhone,
Halo OG requires Apple's `com.apple.developer.kernel.extended-virtual-addressing`
entitlement ([Halo.entitlements](../port/ios/Halo.entitlements)) so the game
can reserve its 32-bit memory arena. **Apple currently rejects this capability
for free Personal Team Apple IDs**, and removing it will not produce a working
device build. You need an Apple Developer account or signing certificate that
supports Extended Virtual Addressing.

Before installing for the first time on your iPhone:

1. Open **Settings → Privacy & Security → Developer Mode**, turn it on, and
   restart and confirm when prompted.
2. After installing, if iOS says the developer is untrusted, open
   **Settings → General → VPN & Device Management** and trust your signing
   profile.

Choose one installation method:

### Option 1: Sideload an unsigned `.ipa` (Mac or Windows)

Once `.ipa` packages are published — or using an unsigned build created locally
on a Mac with `python3 tools/ios_build.py --platform device --no-bundle-maps` —
you can install Halo OG from your own Mac or Windows PC with a free sideloading
tool such as **Sideloadly**, **SideStore**, or **AltStore Classic**:

1. Connect your iPhone to your computer (or pair it for wireless sideloading
   according to your tool's instructions).
2. Load the Halo OG `.ipa` in Sideloadly, SideStore, or AltStore Classic and
   sign it using an Apple Developer account or certificate that supports
   **Extended Virtual Addressing**.
3. Finish installing, confirm **Developer Mode** is on, and trust the profile
   under **Settings → General → VPN & Device Management** if prompted.

### Option 2: Build and install directly from a Mac with Xcode

If you have an Apple Silicon Mac with Xcode 26 or later and a paid Apple
Developer Team ID, you can build, sign, and install Halo OG directly onto a
connected iPhone. Complete [Apple build setup](apple-build.md) and follow the
[iPhone build and install steps](../port/ios/README.md#build).

By default, a local Xcode build bundles `assets/maps` into the app. Pass
`--no-bundle-maps` to build a smaller app and copy your `maps/` folder
separately using the steps below.

## Copy your Xbox Halo game data

Halo OG enables iOS file sharing (`UIFileSharingEnabled`), so opening the app
once creates **On My iPhone → Halo OG → GameData** (`Documents/GameData/`).

Halo OG on iPhone currently looks for **extracted map files**
(`GameData/maps/ui.map`), not a raw `.iso` or `.xiso` disc image on the phone.
If you installed a build without bundled maps, add your maps as follows:

### 1. Extract the `maps/` folder on your computer

If you already have a complete extracted Xbox `maps/` folder (containing
original `ui.map` plus the stock campaign and multiplayer `.map` files), skip
to step 2. Otherwise, extract your `.iso` or `.xiso` on a Mac, Windows, or
Linux computer:

- **Using desktop Halo OG (easiest):** Import your disc image once in Halo OG
  on Mac, Windows, or Linux.
  - On **Mac**, copy the `maps` folder from
    `~/Library/Application Support/Halo OG/Game Data/<import-id>/maps/`.
  - On **Windows** or **Linux**, copy the `maps` folder extracted beside
    `halo.exe` or `halo`.
- **Or using `extract-xiso`:** Extract the image with the open-source
  [XboxDev/extract-xiso](https://github.com/XboxDev/extract-xiso) tool and take
  the `maps/` folder it produces. See
  [Supply game data to play](apple-build.md#2-supply-game-data-to-play) for the
  exact commands.

### 2. Create Halo OG's `GameData` folder on your iPhone

Open **Halo OG** once on your iPhone. Without maps present, the app creates its
`GameData` folder and shows a message asking you to copy your `maps` folder
there. Close the app after that prompt appears.

### 3. Copy `maps/` into `GameData/`

Use either method below so the final layout is
`Halo OG → GameData → maps → ui.map`:

- **Method A: Wireless (Files app)**
  1. Send the `maps` folder (or a ZIP archive of it) to your iPhone via
     **AirDrop** or **iCloud Drive**.
  2. Open the **Files** app on your iPhone. If you sent a ZIP, tap it once to
     extract the `maps` folder.
  3. Move or copy the `maps` folder into
     **On My iPhone → Halo OG → GameData**.
- **Method B: USB cable (Finder on Mac, or Apple Devices / iTunes on Windows)**
  - **Mac:** Connect your iPhone by USB, select it in **Finder**, open the
    **Files** tab, expand **Halo OG**, and drag your `maps` folder into
    **GameData**.
  - **Windows:** Connect your iPhone by USB, open **Apple Devices** (or
    **iTunes** on older Windows), choose your iPhone → **Files** → **Halo OG**,
    and drag your `maps` folder into **GameData**.

### 4. Launch and play

Reopen **Halo OG**, create or select a player profile, and try a stock map
before joining multiplayer. Files in `Documents/GameData/maps/` take priority
over bundled maps if both are present.

**Community maps:** iPhone does not automatically download community maps yet.
With USA NTSC original data, you can add approved community maps manually by
copying verified `.map` files from
[approved map downloads](playtesting.md#community-maps) into `GameData/maps/`
(keeping their exact filenames) and reopening Halo OG.

## Controls and settings

Halo OG runs in landscape and works with either on-screen touch controls or a
game controller:

- **Touch controls:** Shown automatically when no physical controller is
  connected. Includes dual virtual sticks (**Move** and **Look**) plus **A**,
  **B**, **X**, **Y**, **Fire**, **Grenade**, **Type** (switch grenade type),
  **Light** (flashlight), **Crouch**, **Zoom**, **Back** (scoreboard), and
  **Pause**.
- **Bluetooth or USB controller:** Pair a Bluetooth gamepad (Xbox, PlayStation,
  or MFi) or connect a USB-C controller. Touch controls hide automatically
  while an extended controller is connected and reappear if it disconnects.

Controller buttons follow original Xbox positions with the standard preset:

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
| Pause | Start |
| Hold scoreboard | Back / Select |

Open **Settings → Game Settings** in the main menu, or **Game Settings** from
Pause during a match, and choose **Accept** to save. **Settings → Profile
Settings** opens the original player-profile editor for controller presets.

- **Game Settings → Video:** Starts at **480p** internal resolution by default
  for the lightest load on iPhone (Metal scales the image to your screen). You
  can adjust **Resolution** (`480p`, `720p`, `1080p`, or `Native`),
  **FPS Limit** (`Uncapped`, `30`, `60`, or `120` — up to 120 Hz on ProMotion
  iPhones, subject to Low Power Mode, Accessibility → Motion → Limit Frame Rate,
  and thermals), **Smooth Motion** (interpolates rendering while simulation
  stays at the original **30 Hz**), **Direct Camera** (on by default on iPhone
  for responsive aiming), **Asset Quality** (`Upres` or `Original`),
  **Timer Position**, and **Timer Size**. See
  [Video settings](native-settings.md#video).
- **Game Settings → Controller:** Separate horizontal and vertical look
  sensitivity, stick deadzones (which also apply to touch sticks), and Look
  Acceleration. See [Controller settings](native-settings.md#controller).

## Host or join a game

Everyone should use the **same Halo OG release** (matching minor version, such
as any `0.7.x`) and the same map. Start with stock Blood Gulch, Slayer, and
**Performance Options → Stock**, with Input Delay and Hardcore Off.

Allow **Local Network** access if iOS prompts, and avoid isolated guest Wi-Fi.
iOS blocks UDP LAN broadcast and multicast unless Apple grants the multicast
entitlement, which Halo OG does not request. Instead, iPhone finds and
advertises games in **Multiplayer → System Link** through the public directory
at **games.oghalo.com** (both devices need Internet access; devices on the same
Wi-Fi still connect directly over the local network once matched).

1. **To host:** Open **Multiplayer → System Link**, select a profile, choose
   **Create Game** (**Y**), and pick a map and mode.
2. **To join from the directory:** Open **Multiplayer → System Link**, select a
   profile, choose a listed game, and wait for **Connecting…** to open the
   lobby.
3. **To join with an invite link:** Tap a complete `halo-og://join/…` link sent
   by the host. iOS opens Halo OG and queues the invite; select the host in
   **Multiplayer → System Link** to join. *(iPhone never reads or writes the
   clipboard automatically.)*
4. **Keep Halo OG in the foreground while hosting:** iOS suspends background
   apps within seconds, which ends a hosted match and withdraws its listing
   from the directory.

See [public games and private hosting](system-link-directory.md) and
[Apple multiplayer](apple-multiplayer.md#connect-the-devices) (including
explicit-IP setup for an offline or private LAN without Internet).

## If something goes wrong

- **Signing fails on `extended-virtual-addressing`:** Free Personal Team Apple
  IDs cannot provision `com.apple.developer.kernel.extended-virtual-addressing`.
  Sign with an Apple Developer account/certificate that supports this
  entitlement, and do not remove it from the app.
- **App will not open or reports an untrusted developer:** Turn on
  **Settings → Privacy & Security → Developer Mode** and trust your signing
  profile in **Settings → General → VPN & Device Management**.
- **Prompted to copy maps / no maps found:** Check that original Xbox `ui.map`
  is at **On My iPhone → Halo OG → GameData → maps → ui.map** — not a raw
  `.iso`/`.xiso`, not directly inside `GameData/`, and not nested inside
  `GameData/maps/maps/`. Reopen Halo OG after moving files.
- **Cannot find a friend's game or a match disconnects:** Confirm matching
  releases and maps, allow Local Network permission under
  **Settings → Privacy & Security → Local Network**, avoid guest Wi-Fi with
  client isolation, verify Internet access for **games.oghalo.com**, and keep a
  hosting iPhone in the foreground.
- **Updating without losing maps or saves:** Reinstall using the **same bundle
  identifier** so iOS preserves your container. Using a different bundle ID
  installs a separate app, and deleting the app removes its container data
  (back up `GameData` first if you plan to uninstall).
- **Where are my logs and saves?** Maps live in `Documents/GameData/maps/`
  (visible in **Files → On My iPhone → Halo OG → GameData**). Profiles, saves,
  `config.toml`, and `halo.log` live in `Library/Application Support/Halo/`
  inside the app container (accessible from a Mac through Xcode's **Devices and
  Simulators → Download Container…** or `xcrun devicectl`).

See [reporting a problem](playtesting.md#report-a-problem) and the
[iPhone development build notes](../port/ios/README.md) for diagnostics. Do not
share disc images, private invite codes, or local signing files in public
reports.
