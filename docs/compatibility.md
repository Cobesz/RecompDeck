# Compatibility and limitations

## Requirements

- Linux **x86_64** (SteamOS / Steam Deck or a compatible Linux desktop).
- **Decky Loader** with plugin ZIP installation. Tested with Decky Loader across
  current Steam Big Picture / GamePad UI and desktop Steam UI.
- A local **RecompLauncher** installation with a `library.json` file in format 4
  and a configured library folder. RecompLauncher must have been started at least
  once and completed its one-time onboarding (`settings.setup_done` true) so its
  data folder, catalog and ROM scan exist. The RecompLauncher AppImage or
  executable must be in a standard location (for example `~/Applications`) or be
  set with `RECOMPDECK_RECOMPLAUNCHER_PATH`; Flatpak installations are detected.
  If RecompLauncher is missing, RecompDeck can download and verify the official
  Linux AppImage into `~/Applications`; the user must then open it once to finish
  onboarding. Headless onboarding is not supported by RecompLauncher.
- **Steam** installed and signed in once, with a writable `userdata/<account>/config`
  folder. Adding or deleting a recomp shortcut writes `shortcuts.vdf` and restarts
  Steam so it reloads the Non-Steam Games list. The confirmation dialog warns
  about this restart; if Steam cannot restart, the shortcut file remains written
  for the next start.
- A writable library folder and enough free disk space for downloads, staging and
  extracted releases.
- **Python 3.11+** for development and tests. The plugin uses Decky's Python
  runtime in production and needs no external Python packages.
- External tools when a release or profile needs them:
  - `7z` for `.7z` releases and for `extract: "iso9660"` disc images.
  - `unsquashfs` (squashfs-tools) for SquashFS AppImages, or `dwarfsextract` for
    DwarFS AppImages. AppImages are extracted, never executed directly.
  - `zstd` for `.tar.zst` releases.
- Internet access for the public catalog, release lookups and, when missing,
  RecompLauncher's official Linux download feed. Cached catalog and release data
  are used when available.
- Optional **RomM** server (RomM 5.4.1 or newer) reachable over HTTP or HTTPS on
  the local network or internet. HTTP and LAN URLs are supported only for the
  RomM connection; a self-signed HTTPS certificate requires **Allow insecure
  SSL** in Settings. Sign in with a username/password (used once to mint a
  scoped Client API Token), an existing API token, or a RomM pairing code.
  RecompLauncher must still be installed and onboarded; RomM is an additional
  ROM source, not a replacement for RecompLauncher in this version.

Meeting these requirements is not a blanket support claim for every Linux
installation. RecompLauncher itself and the release's `prepare` step can have
additional requirements.

## Supported RecompLauncher profiles

RecompDeck reads the open `recomplauncher.json` format and supports:

- A `game` or `disc` main input, including cartridge files, disc images and
  folders where the profile permits them.
- Multiple discs and additional inputs such as updates, DLC and other files.
- Key inputs discovered in RecompLauncher's configured ROM folders
  (`prod.keys`, `title.keys`, `*.keys`, `*.key`, `keys.txt`).
- `requires` dependencies and profile validation checks such as IDs, file names,
  N64 codes and `.nup` build IDs where provided.
- An optional `prepare` step with placeholders, environment variables, progress
  output, cancellation, `done` checks and `prepare.options` toggles.
- `extract: "xdvdfs"` and `extract: "iso9660"` inputs, including an optional
  `into` folder and `check.file` verification.
- Start program detection from `start`, an existing `exe`, `AppRun`, or common
  executable rules.

The Install tab shows only **Easy Setup** recomps by default: profiles with a
start program and a required game/disc input that RecompDeck can fully set up
from the matched ROM. Toggle **Show all recomps** to see manual-setup and
unsupported entries; manual entries may still ask for files in their own launcher
and unsupported entries show the reason.

## Known limitations

- Windows, macOS and Android are not supported by this plugin.
- Windows/Proton builds are not updated.
- Local builds and pinned recomps are not updated.
- Profiles with a shared Wii U common key are not supported.
- Profiles with a required runtime download (for example NVIDIA DLSS) are not
  supported.
- Main input placement using `into` or `destination` is not supported.
- Required `prepare.options` (`required: true`) are not supported.
- `library.json` formats other than 4 are shown in read-only mode.
- RecompLauncher onboarding cannot be completed headlessly; its welcome screens
  must be completed once in the RecompLauncher window.
- RecompDeck downloads RecompLauncher's official Linux x86_64 AppImage only. It
  does not install `.deb`, Arch, Nix or Flatpak packages, and does not update
  RecompLauncher itself.
- Deleting an installed recomp keeps user-created files inside its folder under
  `.backups/` beside the library instead of deleting them with release files.
  Local builds are removed from the library, not deleted from disk.
- RecompDeck does not handle RecompLauncher launcher updates, accounts, cloud
  saves, mods or playtime sync. RecompDeck writes or removes the Steam non-Steam
  shortcut and restarts Steam; RecompLauncher remains responsible for launching
  games.
- RomM ROM matching covers platforms RecompDeck can map to RecompLauncher
  systems (for example SNES, NES, N64, Game Boy, GBA, DS, GameCube, Wii, Switch,
  PlayStation, Genesis, Saturn, Dreamcast and arcade). Unrecognised RomM
  platforms are ignored rather than guessed.
- RomM downloads currently support single-file ROMs only. Entries RomM reports
  as multiple files or folders, and disc descriptor sets (`.cue`, `.gdi`,
  `.m3u`) that need sibling files, are marked as not downloadable yet and show a
  clear error. Existing files are never overwritten; a matching file is reused
  after size/hash verification.
- RomM saves, firmware, DLC/update packages, multi-disc downloads and RetroDECK
  emulation launch are not part of this version yet. RecompLauncher remains the
  launcher for installed recomps.
- RomM offline support is read-only cache fallback for the ROM list. Installing
  a RomM ROM requires a working connection to download the selected file.

If a profile looks risky or unsupported, install or update it through
RecompLauncher itself. RecompDeck leaves the existing installation untouched or
shows the profile as unsupported.
