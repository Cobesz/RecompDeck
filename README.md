# RecompDeck

**Update and install RecompLauncher recomps from Decky Loader's Quick Access Menu.**

RecompDeck is a Decky Loader plugin for Steam Game Mode. It lets you update and
install RecompLauncher recomps without leaving the Quick Access Menu, using the
RecompLauncher setup already on your device.

## Screenshots

| Updates, installed recomps and Steam status | Easy Setup install list by default |
| --- | --- |
| ![RecompDeck updates tab with controller tab glyphs, In Steam status and Delete buttons](docs/images/updates.png) | ![RecompDeck install tab with search and compact Easy Setup rows](docs/images/install-list.png) |

| RecompLauncher installation and onboarding check | Install details and confirmation |
| --- | --- |
| ![RecompDeck RecompLauncher setup check with Open RecompLauncher and Check again buttons](docs/images/launcher-setup.png) | ![Install details with a selected ROM, prepare option toggle and Install & add to Steam button](docs/images/install.png) |

Installing always asks for confirmation first. The recomp is added to Steam's
**Non-Steam Games** tab afterwards, and **Steam will restart** to load the
shortcut.

## Highlights

- Start with **Easy Setup** recomps: choose a matching ROM and play after Steam
  restarts. Turn on **Show all recomps** to see manual-setup or unsupported
  entries too.
- Check for updates and install new versions from the **Updates** tab. Long
  release notes stay tucked behind **Release notes**.
- Browse and search recomps found from the ROMs RecompLauncher already knows.
- Optionally connect a **RomM** server in Settings to use its ROM library
  alongside local ROMs. If a matching ROM is not on the device yet, RecompDeck
  downloads it from RomM before installing. ROM entries from RomM are marked
  **RomM**, and the download folder defaults to RecompLauncher's first ROM
  folder.
- Use **RetroDECK** emulation as a fallback in the **Emulation** tab. RecompDeck
  finds games from local RetroDECK folders, RecompLauncher ROM folders and RomM,
  then adds its own safe Steam shortcut that starts the game through RetroDECK.
  You can choose a recomp when one exists, or use RetroDECK even when no recomp
  exists or RecompLauncher is not set up yet.
- Manage RetroDECK saves with RomM from the same Emulation panel: upload a local
  save as a new RomM backup version, or download a RomM save with checksum
  verification and an automatic local backup before any replacement. Optionally
  download the newest RomM save when adding a RetroDECK shortcut, but only when
  no local save exists yet.
- Download RomM firmware/BIOS files into RetroDECK's BIOS folder with checksum
  verification and local backups. Recomp profiles can also use RomM DLC, update
  and single-file multi-disc matches alongside local ROMs and keys.
- Add an installed recomp to Steam with **Add to Steam**. Once it is there,
  RecompDeck shows **In Steam** instead.
- Remove an installed recomp with the red **Delete** button. It always asks
  **Are you sure?** first.
- If RecompLauncher is missing or not set up yet, RecompDeck guides you through
  installing or opening it.
- Switch tabs with **LB/RB** (**L1/R1** on PlayStation) using the Steam Input
  glyphs beside the tab bar. You can also select a tab directly.
- Custom rows and buttons show a clear focus highlight. Use the D-pad to move
  through rows, options and paired actions.

See [compatibility and limitations](docs/compatibility.md) for supported systems
and features.

## Requirements

- Linux x86_64 (SteamOS / Steam Deck or a compatible Linux desktop).
- [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader).
- RecompLauncher installed and set up once. If it is missing, RecompDeck can
  download it for you; open it once to finish its welcome screens (language, ROM
  folders and library folder).
- Optional: a **RomM** server (RomM 5.4.1 or newer) reachable over HTTP or
  HTTPS from the device, with your RomM username and password, an API token, or
  a pairing code. A self-signed HTTPS server needs **Allow insecure SSL** enabled
  in Settings. You choose where downloaded ROMs are saved; by default RecompDeck
  uses the first ROM folder RecompLauncher knows.
- Optional: **RetroDECK** installed as the `net.retrodeck.retrodeck` Flatpak and
  started once so its `retrodeck.json`, ES-DE settings and ES-DE systems list
  exist. The `flatpak` command must be available. RetroDECK is only needed for
  the **Emulation** tab; RecompLauncher is only needed for the recomp features.
  Install both to choose per game between a recomp and RetroDECK.
- Steam signed in once, so RecompDeck can add games to **Non-Steam Games**.
  Steam restarts briefly after adding or removing a shortcut.
- Free disk space for the games you install.

## Install

RecompDeck is not currently listed in the Decky Store. Install it from a
release ZIP:

1. Open the [latest release](https://github.com/Cobesz/RecompDeck/releases/latest)
   and download the plugin ZIP under **Assets**. Choose the plugin ZIP, not
   **Source code (zip)**.
2. In Decky Loader, open **Settings → General** and turn on **Developer mode**.
3. Open **Developer**, select **Browse** beside **Install Plugin from ZIP File**,
   and choose the ZIP you downloaded.
4. Open **RecompDeck** from the Quick Access Menu. If RecompLauncher is missing
   or not set up yet, follow the setup panel first.

## Use

1. Open **RecompDeck** in the Quick Access Menu. If RecompLauncher is not ready,
   select **Install RecompLauncher** if needed, then **Open RecompLauncher** and
   finish its welcome screens once. Come back to RecompDeck when setup is done.
2. Close RecompLauncher before updating, installing or deleting a recomp.
3. In **Updates**, select **Check for updates** to find new versions. Select
   **Update to ...** to install one, or **Release notes** to read what changed.
   The installed list below shows **Add to Steam** or **In Steam**, plus **Delete**
   for removing a recomp.
4. In **Install**, search or browse the list and select a recomp to expand it.
   Check the matched ROM and any options, then select **Install & add to Steam**.
   Choose **Install & restart Steam** to confirm. Steam restarts and the game
   appears in **Non-Steam Games**. Turn on **Show all recomps** to include
   manual-setup and unsupported entries.
5. Open the **Emulation** tab to play a ROM through RetroDECK. Search or choose a
   game, check the selected ROM, then select **Add to Steam with RetroDECK** and
   confirm. RecompDeck adds a shortcut tagged **RecompDeck** that starts
   RetroDECK for that game, and restarts Steam. If a recomp exists for the game,
   it is marked **Recomp** and you can install it from **Install** instead. Expand
   a game matched to a RomM ROM and select **RomM saves** to upload or download
   saves safely.
6. **Activity** shows download and install progress, with **Cancel** if you change
   your mind. **Settings** lets you pick the RecompLauncher folder, connect RomM,
   choose a ROM download folder, or refresh and rescan when something is not found.
7. Optional: in **Settings → RomM**, enter the server URL and sign in with your
   RomM password, an API token, or a pairing code. Select **Refresh everything**
   or reconnect to load the RomM library. Matching RomM ROMs then appear in the
   Install and Emulation tabs; selecting one downloads it before installing or
   adding the shortcut.

You can switch between **Updates**, **Install** and **Settings** by selecting a
tab or using **LB/RB** (**L1/R1** on PlayStation). The controller glyphs beside
the tabs follow your active controller.

After an install or update, launch the game from Steam or RecompLauncher. If
Steam cannot restart automatically, the shortcut is already saved and will
appear next time Steam starts. The **Activity** panel shows any error.

See the [user guide](docs/user-guide.md) for more details and troubleshooting.

## Privacy and safety

- RecompDeck has no telemetry and does not access your Steam account, tokens or
  cloud saves. It uses RecompLauncher's local files, public download
  information, and — only if you connect one — your RomM server.
- RomM passwords are used once to create a scoped Client API Token and are never
  stored. The token is stored locally with owner-only permissions, bound to the
  server address it was created for, and only sent to that server. It is never
  included in snapshots, job logs or shared reports. Signing out, or changing
  the server origin, clears the stored token and cached library.
- ROM downloads from RomM are written to a temporary `.part` file and checked
  against RomM's size and available hashes before being kept. A different file
  with the same name is never overwritten.
- When RetroDECK is detected, RecompDeck reads its `retrodeck.json`, ES-DE
  settings and ES-DE systems list without editing them. RetroDECK shortcuts use
  a RecompDeck-owned launcher wrapper and a **RecompDeck** tag; RecompDeck never
  edits or removes Tender's shortcuts and does not add a duplicate when a Tender
  shortcut with the same name already exists.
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
and `.nup` rules adapted by this backend. RomM integration behaviour and
compatibility notes were informed by
[Tender](https://github.com/danielcopper/romm-tender) and the RomM API.
[SteamDeckHomebrew](https://github.com/SteamDeckHomebrew) provides Decky Loader,
its API and the plugin template.

RetroDECK and ES-DE are separate projects; RecompDeck is not affiliated with
them and does not bundle them. This project is licensed under
**GPL-3.0-only**; see [LICENSE](LICENSE) and [NOTICE](NOTICE) for attribution and
third-party details.
