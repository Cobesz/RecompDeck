# RecompDeck

**Install RecompLauncher recomps and play RomM games with Recomp or RetroDECK
emulation from Decky Loader's Quick Access Menu.**

RecompDeck is a Decky Loader plugin for Steam Game Mode with a first-run setup
wizard and three tabs: **Updates**, **Install** and **Settings**. It updates and
installs native RecompLauncher recomps, lists games from your RecompLauncher
ROM folder (with ES-DE layout support) and/or an optional RomM library, and lets
you choose a recomp or optional RetroDECK emulation per game. RecompLauncher is
required; RomM and RetroDECK are optional.

## Screenshots

| Updates, installed recomps and Steam status | RomM games with recomp and emulation choices |
| --- | --- |
| ![RecompDeck updates tab with three tabs, controller tab glyphs, In Steam status and Delete buttons](docs/images/updates.png) | ![RecompDeck install tab with search, platform labels, Easy Install labels and the non-Easy filter](docs/images/install-list.png) |

| Install details and confirmation | First-run setup wizard |
| --- | --- |
| ![Expanded game with a selected recomp, Easy Install label, ROM details and RetroDECK emulation option](docs/images/install.png) | ![RecompDeck five-step setup wizard welcome screen explaining required RecompLauncher and optional steps](docs/images/launcher-setup.png) |

| Tender-style Settings overview | Local ROM library with ES-DE layout |
| --- | --- |
| ![RecompDeck Settings overview with ROM folders, RomM connection, Save Sync, Firmware, RetroDECK, RecompLauncher and Advanced sections](docs/images/settings.png) | ![ROM folders section showing the RecompLauncher ROM folder, ES-DE layout and optional extra folders](docs/images/settings-roms.png) |

| Save Sync with per-shortcut saves | |
| --- | --- |
| ![Save Sync section listing an installed RetroDECK shortcut with a Saves button](docs/images/save-sync.png) | |

Installing or adding to Steam always asks for confirmation first. The game is
added to Steam's **Non-Steam Games** tab afterwards, and **Steam will restart** to
load the shortcut.

## Highlights

- A five-step **first-run setup wizard** guides you through RecompLauncher
  (required), optional RetroDECK, optional RomM and a summary. Progress is
  shown, external apps open in their own windows, optional steps can be skipped
  individually, the wizard itself must be finished, and it can be reopened from
  Settings.
- **Two ROM sources**: your **RecompLauncher ROM folder** (using the **ES-DE
  per-system layout**, for example `snes/`, `psx/`, `switch/`) and an optional
  **RomM** library. Optional extra local folders can be added in Settings.
  RomM downloads are saved into the ES-DE system subfolder of your local ROM
  library so they become local ROMs too.
- Start with **Easy Install** recomps in the per-game Recomp section. Every
  matching recomp is clearly labelled **Easy Install**, **Manual** or
  **Unsupported**. Turn on **Show non-Easy recomps** to reveal manual-setup and
  unsupported options too.
- **Install** lists local, RomM or combined games with source and platform
  labels; already installed games or existing Steam shortcuts are hidden. Expand
  a game to choose a **Recomp** or optional **RetroDECK emulation**.
- RetroDECK emulation is only offered when that system's emulator is actually
  installed in RetroDECK. Otherwise the game shows **Emulator not installed**.
- Check for updates and install new versions from the **Updates** tab. Long
  release notes stay tucked behind **Release notes**, and each installed recomp
  shows **In Steam** or **Add to Steam** plus **Delete**.
- Connect a **RomM** server in Settings with URL editing, optional insecure SSL
  for HTTPS, and a sign-in modal offering pairing code, username/password or API
  token. Games and ROM downloads use the same RomM integration as before, with
  checksum verification and no overwriting of different local files.
- **Settings** follows RomM-Tender's UX patterns: a section overview with
  drill-down sections and edit modals for RomM connection, Save Sync, Firmware &
  BIOS, RetroDECK, RecompLauncher and Advanced & library.
- Manage RetroDECK saves with RomM from **Settings → Save Sync**: per-shortcut
  save manager for uploading a local save as a new RomM backup version or
  downloading a server save with checksum verification and a local backup first.
  Optionally auto-download a newest save when no local save exists.
- Download RomM firmware/BIOS files into RetroDECK's BIOS folder from **Settings →
  Firmware & BIOS**, with checksum verification and local backups.
- Install **RetroDECK** from Flathub when missing, with the same setup flow as
  RecompLauncher: install, open once to finish first-run setup and check again.
  Discover or Bazaar can be used instead.
- If **RecompLauncher** is missing or not set up yet, RecompDeck guides you
  through installing or opening it.
- Switch tabs with **LB/RB** (**L1/R1** on PlayStation) using the Steam Input
  glyphs beside the tab bar. You can also select a tab directly.
- Custom rows and buttons show a clear focus highlight. Use the D-pad to move
  through rows, options and paired actions.

See [compatibility and limitations](docs/compatibility.md) for supported systems
and features.

## Requirements

- Linux x86_64 (SteamOS / Steam Deck or a compatible Linux desktop).
- [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader).
- **RecompLauncher** (required) installed and set up once so its data folder,
  `library.json`, ROM scan and library folder exist. If it is missing, the setup
  wizard can download the official Linux AppImage for you; open it once to finish
  its welcome screens (language, ROM folders and library folder).
- **RecompLauncher's ROM folder** is used automatically as the local ROM
  library; using ES-DE system subfolders (`snes/`, `psx/`, `switch/`, etc.) is
  recommended so downloads, RetroDECK and RecompLauncher stay compatible.
  Optional extra local folders can be added in Settings → ROM folders. No RomM
  account or RetroDECK is needed for local games.
- Optional: a **RomM** server (RomM 5.4.1 or newer) reachable over HTTP or HTTPS
  from the device, with your RomM username and password, an API token, or a
  pairing code. A self-signed HTTPS server needs **Allow insecure SSL** enabled
  in **Settings → RomM connection**. RomM downloads go into the primary local
  ES-DE folder.
- Optional: **RetroDECK** installed as the `net.retrodeck.retrodeck` Flatpak and
  opened once so its `retrodeck.json`, ES-DE settings and ES-DE systems list
  exist. The `flatpak` command must be available. If it is missing, the wizard or
  Settings can install it from Flathub as a per-user Flatpak (or use
  Discover/Bazaar). RetroDECK is only needed for emulation.
- Steam signed in once, so RecompDeck can add games to **Non-Steam Games**.
  Steam restarts briefly after adding or removing a shortcut.
- Free disk space for the games and Flatpak apps you install.

## Install

RecompDeck is not currently listed in the Decky Store. Install it from a
release ZIP:

1. Open the [latest release](https://github.com/Cobesz/RecompDeck/releases/latest)
   and download the plugin ZIP under **Assets**. Choose the plugin ZIP, not
   **Source code (zip)**.
2. In Decky Loader, open **Settings → General** and turn on **Developer mode**.
3. Open **Developer**, select **Browse** beside **Install Plugin from ZIP File**,
   and choose the ZIP you downloaded.
4. Open **RecompDeck** from the Quick Access Menu. If RecompLauncher or RetroDECK
   is missing, follow the setup panel first, or open **Settings**.

## Use

1. Open **RecompDeck** in the Quick Access Menu. The **setup wizard** starts:
   complete **RecompLauncher** (required; install/open it and finish its own
   welcome setup), optionally install/open **RetroDECK**, and optionally connect
   **RomM**. RecompLauncher's chosen ROM folder becomes your local ROM library
   automatically. RetroDECK and RomM can be skipped and configured later.
   Finish the wizard to open the normal tabs; the wizard itself cannot be
   skipped.
2. In **Install**, search or browse games from your RecompLauncher/local ROM
   library and/or RomM (source labels show Local, RomM or both). Select a game to expand it.
   Choose a **Recomp** option (labelled **Easy Install**, **Manual** or
   **Unsupported**) and select **Install recomp & add to Steam**, or choose
   **Add to Steam with RetroDECK** when that system's emulator is installed.
   Confirm the action; Steam restarts and the game appears in **Non-Steam
   Games**. Turn on **Show non-Easy recomps** to include manual and unsupported
   options. RomM downloads are saved into the local ES-DE system folder under
   your RecompLauncher ROM folder (or the primary extra folder / override).
3. In **Updates**, select **Check for updates** to find new versions, select
   **Update to ...** to install one, or **Release notes** to read what changed.
   The installed list shows **Add to Steam** or **In Steam**, plus **Delete** for
   removing a recomp.
4. Open **Settings** for the overview: **ROM folders**, **RomM connection**,
   **Save Sync**, **Firmware & BIOS**, **RetroDECK**, **RecompLauncher** and
   **Advanced & library**. Each section opens its own screen with edit modals.
   Inspect the RecompLauncher ROM folder and add/remove optional extra local
   ROM folders under **ROM folders**; manage saves per RetroDECK shortcut under
   **Save Sync**; manage RetroDECK shortcuts under **RetroDECK**; restart the
   wizard from **Advanced & library**.
5. **Activity** shows download and install progress, including RetroDECK Flatpak
   installation, with **Cancel** if you change your mind.

You can switch between **Updates**, **Install** and **Settings** by selecting a
tab or using **LB/RB** (**L1/R1** on PlayStation). The controller glyphs beside
the tabs follow your active controller.

After an install or update, launch the game from Steam or RecompLauncher. If
Steam cannot restart automatically, the shortcut is already saved and will
appear next time Steam starts. The **Activity** panel shows any error.

See the [user guide](docs/user-guide.md) for more details and troubleshooting.

## Privacy and safety

- RecompDeck has no telemetry and does not access your Steam account, tokens or
  cloud saves. It uses RecompLauncher's local files, your configured local ROM
  folders (read-only scanning), public download information, and — only if you
  connect one — your RomM server.
- RomM passwords are used once to create a scoped Client API Token and are never
  stored. The token is stored locally with owner-only permissions, bound to the
  server address it was created for, and only sent to that server. It is never
  included in snapshots, job logs or shared reports. Signing out, or changing
  the server origin, clears the stored token and cached library.
- ROM downloads from RomM are written to a temporary `.part` file and checked
  against RomM's size and available hashes before being kept. A different file
  with the same name is never overwritten.
- When RetroDECK is detected, RecompDeck reads its `retrodeck.json`, ES-DE
  settings, systems and find-rules files without editing them. RetroDECK
  shortcuts use a RecompDeck-owned launcher wrapper and a **RecompDeck** tag;
  RecompDeck never edits or removes Tender's shortcuts and does not add a
  duplicate when a Tender shortcut with the same name already exists.
- RetroDECK installation from Flathub only runs after you confirm it and uses a
  per-user Flatpak. RecompDeck does not configure RetroDECK or its emulators.
- Save transfers are manual and confirm-first. Uploads create a new backup version
  on RomM instead of overwriting server saves. Downloads verify RomM's checksum,
  write via a temporary file and copy an existing different local save into
  RecompDeck's plugin backup folder before replacing it. The optional automatic
  save download only runs when no local save exists. RecompDeck does not upload
  automatically in the background or touch RecompLauncher's own native recomp
  saves and cloud sync.
- Firmware/BIOS downloads require a RomM checksum, write through a temporary file
  and back up an existing different file before replacing it.
- RecompDeck does not change your library while RecompLauncher is running,
  keeps backups, and preserves files and fields it does not own.
- **Delete** removes the recomp's release files and library entry. Your own
  files inside its folder are moved to a `.backups` folder instead of being
  erased.
- Downloads must pass a checksum check. RecompLauncher itself is downloaded from
  its official feed and verified before use.
- A recomp's setup step runs code included in that release, just like
  RecompLauncher does. Only install recomps you trust.
- Keep personal paths, ROMs, keys, saves and tokens out of issues and logs. See
  the [security policy](SECURITY.md).

## Support and contributions

Use [GitHub Issues](https://github.com/Cobesz/RecompDeck/issues) for bugs and
feature requests. Include the plugin version, Decky Loader version, Linux
distribution and relevant sanitized log excerpts. See [Contributing](CONTRIBUTING.md)
for development and [Developing RecompDeck](docs/development.md) for
architecture, tests and local packaging.

## AI assistance

RecompDeck was developed with **substantial AI assistance** using AI coding
assistants, including [OpenCode](https://opencode.ai/). The maintainer sets the
direction, reviews changes, tests the plugin and remains responsible for release
decisions. AI assistance is not a quality guarantee; independent reviews and
contributions are welcome.

## Credits and license

RecompDeck is an independent project, not an official product of Valve,
RecompLauncher, RomM or SteamDeckHomebrew.
[RecompLauncher](https://github.com/elripalda/RecompLauncher) defines the open
`recomplauncher.json` profile format and is the source of the asset, ROM-matching
and `.nup` rules adapted by this backend. RomM integration behaviour, the
Settings section layout and save-sync UX were informed by
[Tender](https://github.com/danielcopper/romm-tender) and the RomM API.
[SteamDeckHomebrew](https://github.com/SteamDeckHomebrew) provides Decky Loader,
its API and the plugin template.

RetroDECK and ES-DE are separate projects; RecompDeck is not affiliated with
them and does not bundle them. This project is licensed under
**GPL-3.0-only**; see [LICENSE](LICENSE) and [NOTICE](NOTICE) for attribution and
third-party details.
