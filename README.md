# RecompDeck

**Install RecompLauncher recomps and play RomM games with native recomps or optional RetroDECK emulation from Decky Loader's Quick Access Menu.**

RecompDeck is a Decky Loader plugin for Steam Game Mode with a first-run setup wizard and three tabs: **Updates**, **Install** and **Settings**. It installs and updates native RecompLauncher recomps, lists games from local ROM folders and/or RomM, and offers RetroDECK emulation as an optional fallback. RecompLauncher is required; RomM and RetroDECK are optional.

## Screenshots

| Updates and installed recomps | Installed recomp actions menu |
| --- | --- |
| ![RecompDeck Updates tab with an available update and clean installed recomp cards with kebab menus](docs/images/updates.png) | ![Installed recomp kebab menu with Update Steam shortcut, Rebuild game, red Delete and Close](docs/images/actions-menu.png) |

| Install filters and game list | Expanded multi-ROM recomp and install button |
| --- | --- |
| ![RecompDeck Install tab with Easy Install and other filter checkboxes, search and game rows](docs/images/install-list.png) | ![Golden Sun expanded with GSRecomp, its community stats, latest update age, both ROM inputs and Install recomp and add to Steam](docs/images/install.png) |

| First-run setup wizard | Settings overview |
| --- | --- |
| ![RecompDeck setup wizard step 1 of 5 with Welcome text and Get started button](docs/images/launcher-setup.png) | ![RecompDeck Settings overview with RomM connection, Save Sync, Firmware and BIOS, RetroDECK, RecompLauncher and Advanced and library](docs/images/settings.png) |

| Advanced and library with cleanup leftovers | Save Sync |
| --- | --- |
| ![Advanced and library showing local ROM folders, library path, whitelist and scanned cleanup leftovers](docs/images/settings-advanced.png) | ![Save Sync with RetroDECK save download option, recomp save auto-sync and a synced GSRecomp entry](docs/images/save-sync.png) |

## Highlights

- **Guided setup wizard**: installs or opens RecompLauncher (required), optionally sets up RetroDECK, connects RomM and finishes with a checklist. Optional steps can be skipped and changed later in Settings.
- **Local and RomM games**: scans RecompLauncher's ROM folder (ES-DE per-system layout recommended) and optional extra folders, lists RomM games, and downloads selected RomM ROMs into the local ES-DE folder with checksum verification. RomM `.zip` entries whose hash describes the inner ROM are verified safely.
- **Install filters and details**: compact checkbox grid for **Easy Install recomps**, **Non-Easy recomps**, **Emulated games** and **Show all**, with hidden counts. Recomp options are sorted in a recommended order, show download counts, RecompLauncher playability ratings and latest update age (amber from one month, red after a year), validate known `dumps` before install and support multiple inputs (discs, DLC, updates, keys and other files).
- **Multi-ROM and multi-game support**: multi-disc/multi-ROM games stay **one game with one Steam shortcut** (for example Lost Odyssey's four discs). RecompLauncher `games` packs with several distinct games get one shortcut per game (`<recomp>--<game>`) and can add another game later without redownloading the release. GSRecomp works out of the box with a built-in profile for The Broken Seal and The Lost Age ROMs (`.gba` or single-ROM `.zip`); it installs as one game and one shortcut.
- **Updates and installed recomps**: checks for new releases, shows collapsed release notes, updates safely while keeping user files and saves, and separates **Installed recomps** from **Emulated games**. Installed cards show **In Steam** or **Add to Steam**, with a kebab menu for **Update Steam shortcut**, **Add missing shortcuts**, **Rebuild game** and **Delete**; multi-game packs list their configured games.
- **Steam shortcuts and cleanup**: creates non-Steam shortcuts with catalog artwork, asks **Restart Steam now** or later, and removes shortcuts on deletion. Deletion cleans up RomM-downloaded ROM inputs when unused and not whitelisted; local ROMs and user files are kept.
- **Save Sync**: per-shortcut RetroDECK save upload/download with backups, plus automatic **Recomps** save snapshots to RomM before and after play. Shared and per-game save locations of multi-game packs are included. Firmware/BIOS files can be listed and downloaded to RetroDECK's BIOS folder with checksum checks.
- **Emulation fallback**: sees RetroDECK and its ES-DE systems, offers RetroDECK only when that system's emulator is installed, and can install RetroDECK from Flathub when missing.
- **Controller-friendly QAM**: switch tabs with **LB/RB** (**L1/R1** on PlayStation) using Steam Input glyphs, with clear focus rings and D-pad navigation. **Active job** shows download speed/size, progress and cancellation; **Activity** keeps recent results.

See [compatibility and limitations](docs/compatibility.md) and the [user guide](docs/user-guide.md) for details.

## Requirements

- Linux x86_64 (SteamOS / Steam Deck or compatible desktop) with [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader).
- **RecompLauncher** (required) installed and set up once so its data folder, `library.json`, ROM scan and library folder exist. RecompDeck can download and verify the official Linux AppImage if it is missing; complete its welcome setup once. In Steam Game Mode, RecompDeck opens the first-run setup as a visible X11 window over Steam and raises it automatically; if it still does not appear, finish the one-time setup in Desktop Mode and return. Gear Lever/AppImage installations are detected automatically.
- A writable **RecompLauncher library folder** with enough free space for downloads, staging and installed files.
- A local ROM source: RecompLauncher's ROM folder (optionally ES-DE system subfolders such as `snes/`, `psx/`, `gba/`) and/or optional extra folders added in Settings. No RomM account or RetroDECK is needed for local recomps.
- Optional **RomM** server (RomM 5.4.1 or newer) reachable over HTTP/HTTPS, with a username/password, API token or pairing code. Self-signed HTTPS requires **Allow insecure SSL**.
- Optional **RetroDECK** installed as the `net.retrodeck.retrodeck` Flatpak and opened once so its configuration and ES-DE systems exist. `flatpak` is needed to install or run it.
- **Steam** signed in once so shortcuts can be added to **Non-Steam Games** and `shortcuts.vdf` is writable.
- External tools only when needed: `7z` for `.7z` releases/ISO9660 images, `unsquashfs` for SquashFS AppImages, `zstd` for `.tar.zst`.
- Python 3.11+ for development/tests; production uses Decky's Python runtime.

## Install

RecompDeck is not currently listed in the Decky Store. Install it from a release ZIP:

1. Open the [latest release](https://github.com/Cobesz/RecompDeck/releases/latest) and download the plugin ZIP under **Assets** — not **Source code (zip)**.
2. In Decky Loader, enable **Settings → General → Developer mode**.
3. Open **Developer → Install Plugin from ZIP File**, choose the downloaded ZIP, and wait for Decky Loader to reload it.
4. Open **RecompDeck** in the Quick Access Menu and finish the setup wizard.

## Use

1. **Setup**: complete the wizard (RecompLauncher required; RetroDECK and RomM optional). RecompLauncher's ROM folder becomes the local ROM library automatically.
2. **Install**: pick a game from the list, expand it, choose a **Recomp** (Easy Install, Manual or Unsupported) or **RetroDECK emulation**, then confirm **Install recomp & add to Steam** (or **Add to Steam with RetroDECK**). Confirm the action, wait for the job, then choose **Restart Steam now** or later. For a multi-game pack, install one game first; another game from the same release later shows **Add game & add to Steam** without downloading the release again.
3. **Updates**: use **Check for updates**, expand **Release notes**, update with **Update to ...**, and manage **Installed recomps** with **Add to Steam**, or the kebab menu actions **Update Steam shortcut**, **Add missing shortcuts**, **Rebuild game** and **Delete**. **Emulated games** is separate and has **Remove emulated game**.
4. **Settings**: manage **RomM connection**, **Save Sync**, **Firmware & BIOS**, **RetroDECK**, **RecompLauncher**, and **Advanced & library** (local ROM folders, library info, **Cleanup leftovers**, whitelist, restart wizard).
5. **Activity**: running jobs appear under **Active job** with **Cancel**; recent finished or failed jobs appear in **Activity** with **Clear finished**.

After installing or updating, launch the game from Steam or RecompLauncher. If Steam restarted later or failed to restart, the shortcut is already saved; the Activity panel shows any error.

## Support and contributions

Use [GitHub Issues](https://github.com/Cobesz/RecompDeck/issues) for bugs and feature requests and include the plugin version, Decky Loader version, Linux distribution and sanitized logs. See [Contributing](CONTRIBUTING.md) and [Developing RecompDeck](docs/development.md). Report security issues privately as described in [SECURITY.md](SECURITY.md).

## AI assistance

RecompDeck was developed with **substantial AI assistance** using AI coding assistants, including [OpenCode](https://opencode.ai/). The maintainer sets the direction, reviews changes and remains responsible for releases. AI assistance is not a quality guarantee; independent reviews and contributions are welcome.

## Credits and license

RecompDeck is an independent project, not an official product of Valve, RecompLauncher, RomM or SteamDeckHomebrew. [RecompLauncher](https://github.com/elripalda/RecompLauncher) defines the open `recomplauncher.json` profile format and the asset, ROM-matching and `.nup` rules adapted by this backend. RomM integration and save-sync UX were informed by [Tender](https://github.com/danielcopper/romm-tender) and the RomM API. [SteamDeckHomebrew](https://github.com/SteamDeckHomebrew) provides Decky Loader, its API and the plugin template. RetroDECK and ES-DE are separate projects and are not bundled.

Licensed under **GPL-3.0-only**; see [LICENSE](LICENSE) and [NOTICE](NOTICE) for attribution and third-party details.
