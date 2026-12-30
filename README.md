# RecompDeck

**Install and update RecompLauncher recomps and play RomM games with native recomps or optional RetroDECK emulation from Decky Loader's Quick Access Menu.**

RecompDeck is a Decky Loader plugin for Steam Game Mode with a first-run setup wizard and three tabs: **Updates**, **Install** and **Settings**. RecompLauncher is required; RomM and RetroDECK are optional.

## Screenshots

| Updates and installed recomps | Installed recomp actions menu |
| --- | --- |
| ![RecompDeck Updates tab with an available update and clean installed recomp cards with kebab menus](docs/images/updates.png) | ![Installed recomp kebab menu with Update Steam shortcut, Rebuild game, red Delete and Close](docs/images/actions-menu.png) |

| Install filters and game list | Expanded multi-ROM recomp and install button |
| --- | --- |
| ![RecompDeck Install tab with Easy Install and other filter checkboxes, search and game rows](docs/images/install-list.png) | ![Golden Sun expanded with GSRecomp, its community stats, both ROM inputs and Install recomp and add to Steam](docs/images/install.png) |

| First-run setup wizard | Settings overview |
| --- | --- |
| ![RecompDeck setup wizard step 1 of 5 with Welcome text and Get started button](docs/images/launcher-setup.png) | ![RecompDeck Settings overview with RomM connection, Save Sync, Firmware and BIOS, RetroDECK, RecompLauncher and Advanced and library](docs/images/settings.png) |

| Advanced and library with cleanup leftovers | Save Sync |
| --- | --- |
| ![Advanced and library showing local ROM folders, library path, whitelist and scanned cleanup leftovers](docs/images/settings-advanced.png) | ![Save Sync with RetroDECK save download option, recomp save auto-sync and a synced GSRecomp entry](docs/images/save-sync.png) |

## Highlights

- **Guided setup wizard**: installs or opens RecompLauncher (required), with optional RetroDECK and RomM steps you can skip and change later.
- **Local and RomM games**: scans local ROM folders and/or your RomM library, and downloads selected RomM ROMs to your local ES-DE library with checksum verification.
- **Recomps and emulation fallback**: filter Easy Install recomps, Non-Easy recomps and Emulated games; validate known ROM dumps; handle multi-disc and multi-game releases (including GSRecomp); optionally use RetroDECK when the matching emulator is installed.
- **Updates and Steam shortcuts**: check for new releases, update while keeping saves and user files, manage installed recomps showing **In Steam** status through their actions menu, and create or refresh shortcuts in Steam's **Non-Steam Games** tab with artwork.
- **Save Sync and firmware**: sync RetroDECK and recomp saves with RomM, and download firmware/BIOS files into RetroDECK with checksum verification.
- **Controller-friendly QAM**: switch tabs with **LB/RB** (**L1/R1** on PlayStation) using Steam Input glyphs, with clear focus rings and an **Activity** panel for running and finished jobs.

See [compatibility and limitations](docs/compatibility.md) and the [user guide](docs/user-guide.md) for details.

## Requirements

- Linux x86_64 (SteamOS, Steam Deck or compatible desktop) with [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) and Steam signed in once.
- **RecompLauncher** installed and set up once (required). RecompDeck can download the official Linux AppImage if it is missing; if its first-run window does not appear in Game Mode, finish setup once in Desktop Mode.
- A local ROM folder and/or an optional **RomM** server (RomM 5.4.1 or newer). **RetroDECK** is optional for emulation.
- `7z`, `unsquashfs` or `zstd` only when a release or profile needs them. Python 3.11+ is only needed for development and tests.

## Install

RecompDeck is not currently listed in the Decky Store. Install it from a release ZIP:

1. Open the [latest release](https://github.com/Cobesz/RecompDeck/releases/latest) and download the plugin ZIP under **Assets** — not **Source code (zip)**.
2. In Decky Loader, enable **Settings → General → Developer mode**.
3. Open **Developer → Install Plugin from ZIP File**, choose the downloaded ZIP, and wait for Decky Loader to reload it.
4. Open **RecompDeck** in the Quick Access Menu and finish the setup wizard.

## Use

1. **Setup**: complete the wizard (RecompLauncher required; RetroDECK and RomM optional).
2. **Install**: expand a game, choose a recomp or **RetroDECK emulation**, confirm, and wait for the job. Afterwards choose **Restart Steam now** or later to load the shortcut.
3. **Updates**: check for updates, read **Release notes**, update, and manage installed recomps via **Add to Steam** or the actions menu. **Emulated games** are listed separately.
4. **Settings**: manage RomM, Save Sync, Firmware & BIOS, RetroDECK, RecompLauncher, local ROM folders and cleanup.
5. **Activity**: running jobs appear under **Active job** with **Cancel**; recent results stay under **Activity**.

After installing or updating, launch the game from Steam or RecompLauncher. If Steam was not restarted, the shortcut is still saved for the next start.

## Support and contributions

Use [GitHub Issues](https://github.com/Cobesz/RecompDeck/issues) for bugs and feature requests; include the plugin version, Decky Loader version, Linux distribution and sanitized logs. See [Contributing](CONTRIBUTING.md) and [Developing RecompDeck](docs/development.md). Report security issues privately as described in [SECURITY.md](SECURITY.md).

## AI assistance

RecompDeck was developed with **substantial AI assistance** using AI coding assistants, including [OpenCode](https://opencode.ai/). The maintainer sets the direction, reviews changes and remains responsible for releases. AI assistance is not a quality guarantee; independent reviews and contributions are welcome.

## Credits and license

RecompDeck is an independent project, not an official product of Valve, RecompLauncher, RomM or SteamDeckHomebrew. [RecompLauncher](https://github.com/elripalda/RecompLauncher) defines the open `recomplauncher.json` profile format and the asset, ROM-matching and `.nup` rules adapted by this backend. RomM integration and save-sync UX were informed by [Tender](https://github.com/danielcopper/romm-tender) and the RomM API. [SteamDeckHomebrew](https://github.com/SteamDeckHomebrew) provides Decky Loader, its API and the plugin template. RetroDECK and ES-DE are separate projects and are not bundled.

Licensed under **GPL-3.0-only**; see [LICENSE](LICENSE) and [NOTICE](NOTICE) for attribution and third-party details.
