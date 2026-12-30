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
| ![Expanded game with a selected recomp, Easy Install label, ROM details and RetroDECK emulation option](docs/images/install.png) | ![RecompDeck five-step setup wizard welcome screen with brief purpose text](docs/images/launcher-setup.png) |

| Settings overview | Advanced & library with local ROM folders |
| --- | --- |
| ![RecompDeck Settings overview with RomM connection, Save Sync, Firmware, RetroDECK, RecompLauncher and Advanced sections](docs/images/settings.png) | ![Advanced & library showing local ROMs folder actions, optional extra folders and the library path](docs/images/settings-advanced.png) |

| Save Sync with per-shortcut saves | |
| --- | --- |
| ![Save Sync section with RetroDECK shortcut saves and automatic recomp save sync settings](docs/images/save-sync.png) | |

Installing or adding to Steam always asks for confirmation first. The game is
added to Steam's **Non-Steam Games** tab afterwards. RecompDeck then asks whether
to **Restart Steam now** or restart later yourself.

## Highlights

- A five-step **first-run setup wizard** guides you through RecompLauncher
  (required), optional RetroDECK, optional RomM and a summary. Progress is
  shown, external apps open in their own windows, RecompLauncher closes
  automatically when its welcome setup is done, optional steps are simply
  labelled optional, and the wizard can be reopened from Settings.
- **Two ROM sources**: your **RecompLauncher ROM folder** (using the **ES-DE
  per-system layout**, for example `snes/`, `psx/`, `switch/`) and an optional
  **RomM** library. Optional extra local folders can be added in Settings.
  RomM downloads are saved into the ES-DE system subfolder of your local ROM
  library so they become local ROMs too.
- Use the checkboxes at the top of **Install**: **Easy Install recomps** (on by
  default), **Non-Easy recomps** (Manual and Unsupported), **Emulated games**
  and **Show all**. Each option shows how many games it hides and a total hidden
  count is shown. Recomp options also show their download count and
  RecompLauncher playability score with rating count. RecompDeck validates ROM files against the profile's
  known `dumps` (CRC32/size) before installing, so a wrong-region or wrong
  dump is rejected with a clear message and the matching copy is preferred.
- **Install** lists local, RomM or combined games with source and platform
  labels; already installed games or existing Steam shortcuts are hidden. Expand
  a game to choose a **Recomp**, with **RetroDECK emulation** as an optional
  fallback when no recomp is available.
- Multi-ROM games stay one game with one Steam shortcut: for example Lost
  Odyssey's four disc inputs and GSRecomp's The Broken Seal + The Lost Age ROMs
  install as one library entry. RecompLauncher `games` packs that really contain
  several games additionally get one Steam shortcut per game
  (`<recomp>--<game>`) and can add another game later without redownloading the
  release. GSRecomp works out of the box with a small built-in compatibility
  profile, accepting `.gba` and single-ROM `.zip` inputs.
- RetroDECK emulation is only offered when that system's emulator is actually
  installed in RetroDECK. Otherwise the game shows **Emulator not installed**.
- Check for updates and install new versions from the **Updates** tab. Long
  release notes stay tucked behind **Release notes**, and **Installed recomps**
  is separate from **Emulated games (RetroDECK)**. Each installed recomp
  shows **In Steam** or **Add to Steam** plus **Delete**; emulated games have
  their own **Remove emulated game** action. Removing a game also frees the ROM
  file when RecompDeck downloaded it from RomM and no other installed game uses
  it; local ROMs are kept. Steam shortcuts use
  the original game name plus the recomp name, for example *The Legend of Zelda:
  Twilight Princess (Dusklight)*; when the recomp name equals or already contains
  the original title, one name is shown once (for example *Super Metroid
  Rebirth*). Catalog artwork is written to Steam's non-Steam grid files.
  Existing shortcuts can be refreshed with **Update shortcut**.
- Connect a **RomM** server in Settings with URL editing, optional insecure SSL
  for HTTPS, and a sign-in modal offering pairing code, username/password or API
  token. Games and ROM downloads use the same RomM integration as before, with
  checksum verification and no overwriting of different local files.
- **Settings** uses a clear section overview with drill-down sections and edit
  modals for RomM connection, Save Sync, Firmware & BIOS, RetroDECK,
  RecompLauncher and Advanced & library. Local ROM folders and downloads are
  managed under **Advanced & library**, including **Cleanup leftovers** for
  uninstall backups and unused downloaded RomM ROMs, with a whitelist for paths
  that must never be deleted.
- Manage RetroDECK saves with RomM from **Settings → Save Sync**: per-shortcut
  save manager for uploading a local save as a new RomM backup version or
  downloading a server save with checksum verification and a local backup first.
  Optionally auto-download a newest save when no local save exists.
- Sync **recomp saves** with RomM in **Settings → Save Sync → Recomps**:
  newer RomM snapshots download automatically before play (the game is briefly
  paused while restoring), and recomp saves upload automatically as soon as the
  game closes. Failed uploads stay pending and retry. A **Saves** modal also
  offers manual snapshot upload and backup-first restore. Shared and per-game
  save locations of multi-game recomps are included in the snapshot.
  Proton/Windows recomps are not supported yet.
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
  its welcome setup. Existing Gear Lever / AppImageLauncher installs are detected,
  including `~/AppImages` and custom Gear Lever folders.
- **RecompLauncher's ROM folder** is used automatically as the local ROM
  library; using ES-DE system subfolders (`snes/`, `psx/`, `switch/`, etc.) is
  recommended so downloads, RetroDECK and RecompLauncher stay compatible.
  Optional extra local folders can be added in Settings → Advanced & library. No
  RomM account or RetroDECK is needed for local games.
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
  After adding or removing a shortcut, RecompDeck asks whether to restart Steam
  now or later.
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
   automatically. RetroDECK and RomM are optional and can be configured later.
   Finish the wizard to open the normal tabs; the wizard itself cannot be
   skipped.
2. In **Install**, search or browse games from your RecompLauncher/local ROM
   library and/or RomM (source labels show Local, RomM or both). Select a game to expand it.
   Choose a **Recomp** option (labelled **Easy Install**, **Manual** or
   **Unsupported**) and select **Install recomp & add to Steam**, or choose
   **Add to Steam with RetroDECK** when that system's emulator is installed.
   Confirm the action; afterwards RecompDeck asks whether to **Restart Steam
   now** or later yourself, and the game appears in **Non-Steam Games**. A
   multi-ROM game such as Lost Odyssey or GSRecomp installs as one entry and one
   shortcut. Only a RecompLauncher pack with several distinct games in `games`
   adds one shortcut per game and offers **Add game & add to Steam** later
   without downloading the release again. Turn on
   the **Non-Easy recomps** checkbox to include manual and unsupported recomp
   options, **Emulated games** for RetroDECK emulation, or **Show all**; the
   checkboxes show hidden counts. RomM downloads are saved into the local ES-DE system folder under
   your RecompLauncher ROM folder (or the primary extra folder / override). Use
   **Open local ROMs folder** next to **Connect RomM** to add ROM files.
3. In **Updates**, select **Check for updates** to find new versions, select
   **Update to ...** to install one, or **Release notes** to read what changed.
   **Installed recomps** shows **Add to Steam** or **In Steam**, plus **Delete**
   for removing a recomp. **Emulated games** separately lists RetroDECK
   emulations with **Remove emulated game**.
4. Open **Settings** for the overview: **RomM connection**, **Save Sync**,
   **Firmware & BIOS**, **RetroDECK**, **RecompLauncher** and **Advanced &
   library**. Each section opens its own screen with edit modals. Manage local
   ROM folders, open the local ROMs folder and restart the wizard under
   **Advanced & library**; manage saves for RetroDECK shortcuts and recomps
   under **Save Sync**; manage emulated games from **Updates → Emulated games**
   or **Settings → RetroDECK**; clean up leftover files and manage whitelist
   paths under **Settings → Advanced & library → Cleanup leftovers**.
5. While a download or install is running, its progress appears at the top under
   **Active job** with **Cancel** if you change your mind. Finished or failed
   entries stay in **Activity** at the bottom, with **Clear finished** to tidy
   them.

You can switch between **Updates**, **Install** and **Settings** by selecting a
tab or using **LB/RB** (**L1/R1** on PlayStation). The controller glyphs beside
the tabs follow your active controller.

After an install or update, launch the game from Steam or RecompLauncher. If
you choose **Later** or a Steam restart fails, the shortcut is already saved and
will appear next time Steam starts. The **Activity** panel shows any error.

See the [user guide](docs/user-guide.md) for more details and troubleshooting.

## Support and contributions

Use [GitHub Issues](https://github.com/Cobesz/RecompDeck/issues) for bugs and
feature requests. Include the plugin version, Decky Loader version, Linux
distribution and relevant sanitized log excerpts. See [Contributing](CONTRIBUTING.md)
for development and [Developing RecompDeck](docs/development.md) for
architecture, tests and local packaging. For security issues, use the private
reporting steps in [SECURITY.md](SECURITY.md).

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
