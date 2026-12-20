# Play Halo OG on iPhone

You’ll need an **iPhone with iOS 26 or later**, a Mac or Windows PC, a USB
cable, your Apple Account and your own **Halo: Combat Evolved** disc image
(original Xbox, USA NTSC). Leave room on the iPhone for the image plus about
2 GB for the maps.

## 1. Install Halo OG

On a Mac, you can [sign the IPA with Xcode](../port/ios/README.md#sign-an-ipa-with-xcode)
to keep your Apple Account sign-in inside Xcode. The steps below use AltServer,
a third-party app that asks for your Apple Account credentials.

1. On your computer, [download Halo OG for iOS](https://www.oghalo.com/).
   Keep the `.ipa` file intact.
2. On a Mac, [download AltServer](https://cdn.altstore.io/file/altstore/altserver.zip).
   Unzip it, move AltServer to **Applications** and open it. Look for a
   diamond in the menu bar. On Windows, [set up iTunes and AltServer](https://faq.altstore.io/altstore-classic/how-to-install-altstore-windows).
3. Plug your unlocked iPhone into the computer. Tap **Trust** if asked.
4. Hold **Option ⌥** and click the AltServer diamond. On Windows, hold
   **Shift** while clicking the icon in the system tray. Choose
   **Sideload .ipa → your iPhone**, then select the Halo OG `.ipa`.
   Sign in with your Apple Account when prompted.
5. Open **Halo OG** on your iPhone. This creates the `GameData` folder.
   Leave the app on **Import game data**.

If iOS stops you from opening the app, follow the matching prompt and try again.

- **Developer Mode Required** — Open **Settings → Privacy & Security →
  Developer Mode**. Turn it on, restart and confirm.
- **Untrusted Developer** — Open **Settings → General → VPN & Device
  Management**, select your Apple Account and tap **Trust**.

## 2. Copy the disc image

Already have the image in Files on your iPhone? Go straight to step 3.

**On a Mac**

1. Keep your iPhone plugged in. Open **Finder**, select your iPhone under
   **Locations** and click **Files**.
2. From a second Finder window, drag the `.iso` or `.xiso` file **directly
   onto Halo OG** in the app list. Wait for the copy to finish. Halo OG
   fills the `GameData` folder for you. A file ending in `.xiso.iso` works as is.

**On Windows**

In [iTunes](https://support.apple.com/en-us/120403), select your iPhone and
open **File Sharing → Halo OG**. Drag the disc image into **Documents** and
wait for the copy to finish.

## 3. Import and play

1. In Halo OG, tap **Choose Disc Image**. Go to **Browse → On My iPhone →
   Halo OG** and tap the file. If you saved it elsewhere, select it there.
2. Keep Halo OG open while it imports the maps. Tap **Download Maps** for
   optional community maps over Wi-Fi (about 1.1 GB), or **Skip**.
   You can play either way.

Timer recordings, high-resolution HUD and menu graphics, fonts and controller
icons are included. Community maps download while the app is open. Reopen the
map list to see them. To change your choice, go to **Settings → Apps →
Halo OG → Download Community Maps**. Turning it off keeps downloaded maps.

**Already extracted your maps?** Tap **Choose Maps Folder** instead of
**Choose Disc Image** and select the folder containing `ui.map` and `a10.map`.

## Keep playing

With a free Apple Account, refresh the app every seven days. In Xcode, open
the same project and press **⌘R** with the same team. If you used AltServer,
repeat the [sideload step](https://faq.altstore.io/release-notes/altserver)
with the same account and IPA. **Keep Halo OG installed** to preserve your
maps and saves.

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
**Accept** to save. New installs start with **Resolution** set to **Native**,
**FPS Limit** set to **60**, and **Smooth Motion** on. You can change these
under **Video**. The game simulation stays at 30 ticks per second
([Video settings](native-settings.md#video),
[Controller settings](native-settings.md#controller)).

## Host or join a game

Use the same release and map as your friends, allow **Local Network** access,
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

- **Import failed.** Use an original Xbox disc image. PC, Custom Edition,
  Anniversary and MCC files won’t work. If the app reports an existing
  `maps` folder, move it out of `GameData` in Files and try again.
- **App won’t open after a week?** See [Keep playing](#keep-playing).
- **Logs and saves:** Profiles, `config.toml`, and `halo.log` live in
  `Library/Application Support/Halo/` inside the app container (accessible via
  Xcode **Devices and Simulators → Download Container…** or `xcrun devicectl`).

See [reporting a problem](playtesting.md#report-a-problem) and
[iPhone build notes](../port/ios/README.md). Do not share disc images, private
invites, or signing files publicly.
