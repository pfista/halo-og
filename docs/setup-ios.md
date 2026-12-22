# Play Halo OG on iPhone or iPad

## Before you start

- **MacBook or other Mac** and a free Apple Account to sign in to Xcode.
- **iPhone or iPad** running iOS or iPadOS 26 or later.
- **USB data cable** that can transfer files between your Mac and your device.
- **Your own Halo: Combat Evolved disc image** for the original Xbox (USA NTSC),
  saved as an `.iso` or `.xiso` file.
- [Get Xcode](https://apps.apple.com/app/xcode/id497799835) from the Mac App Store and install it on your Mac.
- [Download Halo OG (ZIP)](https://www.oghalo.com/downloads/Halo-OG-iOS-Xcode.zip)
  on your Mac. It contains the Xcode project for both devices.

On your iPhone or iPad, leave room for the disc image plus about 2 GB for the maps.

## 1. Install Halo OG

1. Open Xcode on your Mac, install iOS support if prompted and sign in
   under **Xcode → Settings → Apple Accounts**.
2. In Finder, open **Halo OG.xcodeproj**. If you see **Halo-OG-iOS-Xcode.zip**,
   double-click it first.
3. Connect and unlock your device. Confirm **Trust** on both the Mac and
   the device if prompted. Select your device in the Xcode toolbar.
4. On the device, go to **Settings → Privacy & Security → Developer Mode**.
   Turn it on, restart, unlock and confirm.
5. In Xcode, click the blue **Halo OG** project. Under **Targets**, select
   **Halo OG → Signing & Capabilities**. Leave **Automatically manage signing**
   checked and choose your **Personal Team**.
6. Press **⌘R**. Wait while Xcode prepares and registers your device and
   copies the app.
7. **Untrusted Developer?** On your device, open **Settings → General →
   VPN & Device Management**. Under **Developer App**, select your Apple
   Account, tap **Trust** and confirm. Return to Xcode and press **⌘R** again.

## 2. Copy the disc image

Open **Halo OG** once to create `GameData`. Leave it on **Import game data**.
If the game starts, your maps are already installed. If the disc image is
already in Files, go to step 3.

1. Keep the USB cable connected. In Finder, select the device under
   **Locations** and click **Files**.
2. From a second Finder window, drag the `.iso` or `.xiso` file directly
   onto **Halo OG** in the app list. Wait for the copy to finish. Halo OG
   fills the `GameData` folder for you. A file ending in `.xiso.iso` works as is.

## 3. Import and play

1. In Halo OG, tap **Choose Disc Image**. Tap **Browse → On My iPad** or
   **On My iPhone**, then **Halo OG** and select the file. If you saved it elsewhere, select it there.
2. Keep Halo OG open while it imports the maps. Community maps then download
   over Wi-Fi while you play (about 4.5 GB). To turn that off, use
   **Settings → Apps → Halo OG**.

Timer recordings, high-resolution HUD and menu graphics, fonts and controller
icons are included. Community maps download while the app is open. Reopen the
map list to see them. To change your choice, go to **Settings → Apps →
Halo OG → Download Community Maps**. Turning it off keeps downloaded maps.

**Already extracted your maps?** Tap **Choose Maps Folder** instead of
**Choose Disc Image** and select the folder containing `ui.map` and `a10.map`.

## Keep playing

With a free Personal Team, refresh the app every seven days. Reconnect
your device, open the same Xcode project and press **⌘R** with the same
team. **Keep Halo OG installed** to preserve your maps and saves.

## Controls and settings

Halo OG runs in landscape. On iPad, maximize the game window to use the full display. On-screen touch controls appear automatically and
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
**Accept** to save. New installs start with **Resolution** set to **Native**,
**FPS Limit** set to **60**, and **Smooth Motion** on. You can change these
under **Video**. The game simulation stays at 30 ticks per second
([Video settings](native-settings.md#video),
[Controller settings](native-settings.md#controller)).

## Host or join a game

Use the same release and map as your friends, allow **Local Network** access,
and avoid isolated guest Wi-Fi. Because iOS blocks UDP broadcast without a
special multicast entitlement, Halo OG uses the directory at **games.oghalo.com**
(same-Wi-Fi devices still connect directly over LAN once matched).

1. **Host:** **Multiplayer → System Link → Create Game (Y)**. Keep Halo OG in
   the foreground — iOS suspends background apps within seconds.
2. **Join:** Pick a game in **System Link**, or tap a `halo-og://join/…` invite
   link and select the host in **System Link**.

See [public games and private hosting](system-link-directory.md) and
[Apple multiplayer](apple-multiplayer.md#connect-the-devices).

## If something goes wrong

- **Import failed.** Use an original Xbox disc image. PC, Custom Edition,
  Anniversary and MCC files won’t work. If the app reports an existing
  `maps` folder, move it out of `GameData` in Files and try again.
- **App won’t open after a week?** See [Keep playing](#keep-playing).
- **Logs and saves:** Profiles, `config.toml`, and `halo.log` live in
  `Library/Application Support/Halo/` inside the app container (accessible via
  Xcode **Devices and Simulators → Download Container…** or `xcrun devicectl`).

See [reporting a problem](playtesting.md#report-a-problem) and
[iOS build notes](../port/ios/README.md). Do not share disc images, private
invites, or signing files publicly.
