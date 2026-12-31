# Compatibility and limitations

## Requirements

- Linux **x86_64** (SteamOS / Steam Deck or a compatible Linux desktop).
- **Decky Loader** with plugin ZIP installation. Tested with Decky Loader across
  current Steam Big Picture / GamePad UI and desktop Steam UI.
- For installing and updating recomps: a local **RecompLauncher** installation
  with a `library.json` file in format 4 and a configured library folder.
  RecompLauncher's data folder and catalog are created by completing onboarding
  (`settings.setup_done` true), either in RecompLauncher's own welcome screens or
  with RecompDeck's **Finish setup in Game Mode** / **Finish setup with defaults**
  action. That action writes the default library folder `~/Games/Recomp Library`,
  `setup_done`, `asked_location`, `data_asked` and the Big Picture preference,
  while preserving existing settings and installed games. The RecompLauncher
  AppImage or executable must be in a standard location (for example
  `~/Applications` or Gear Lever's `~/AppImages`, or a custom Gear Lever folder
  referenced by a desktop entry) or be set with `RECOMPDECK_RECOMPLAUNCHER_PATH`;
  Flatpak installations and running AppImages are detected. If RecompLauncher is
  missing, RecompDeck can download and verify the official Linux AppImage into
  `~/Applications`; the setup wizard can then finish its setup in Game Mode
  without opening a desktop window. RecompLauncher is required for RecompDeck;
  the setup wizard does not allow skipping its step.
- **Steam** installed and signed in once, with a writable `userdata/<account>/config`
  folder. Adding or deleting a shortcut writes `shortcuts.vdf`, then RecompDeck
  asks whether to restart Steam now or later so it reloads the Non-Steam Games
  list. Restart detection tracks the Steam processes that existed before
  shutdown; a slow shutdown or Steam restarted by the session is handled
  without a false error. If you choose **Later** or Steam cannot restart, the
  shortcut file remains written for the next start.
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
- The **RecompLauncher ROM folder** is used automatically as the local ROM
  source next to optional RomM; its cached local ROMs in `library.json` are also
  included. ES-DE per-system subfolders (`snes`, `psx`, `n3ds`, `gc`, `switch`,
  etc.) are recommended for downloads and RetroDECK/ES-DE compatibility. Extra
  local folders can optionally be added in Settings → Advanced & library; they
  are stored in plugin settings and scanned read-only. Network shares are skipped by the direct
  scanner; RecompLauncher's cached ROMs and RomM still work.
- Optional **RomM** server (RomM 5.4.1 or newer) reachable over HTTP or HTTPS on
  the local network or internet. HTTP and LAN URLs are supported only for the
  RomM connection; a self-signed HTTPS certificate requires **Allow insecure
  SSL** in Settings. Sign in with a username/password (used once to mint a
  scoped Client API Token), an existing API token, or a RomM pairing code.
  RomM is an additional source next to local ROM folders for both recomp
  matching and RetroDECK emulation; RecompLauncher is still required for recomp
  installs and updates.
- Optional **RetroDECK** Flatpak (`net.retrodeck.retrodeck`) for RetroDECK
  emulation choices in the **Install** tab. RetroDECK must have been started once
  so `~/.var/app/net.retrodeck.retrodeck/config/retrodeck/retrodeck.json` exists,
  its ES-DE `ROMDirectory` resolves to an existing ROM folder, and ES-DE's
  `es_systems.xml` and `es_find_rules.xml` are present (bundled Flatpak
  deployment or `custom_systems`). The `flatpak` command must be available.
  When RetroDECK is missing, RecompDeck can install it as a per-user Flatpak from
  Flathub after confirmation; Discover or Bazaar can be used instead. RecompDeck
  reads these files read-only and never edits RetroDECK or ES-DE settings.

Meeting these requirements is not a blanket support claim for every Linux
installation. RecompLauncher itself and the release's `prepare` step can have
additional requirements.

## Supported RecompLauncher profiles

RecompDeck reads the open `recomplauncher.json` format and supports:

- A `game` or `disc` main input, including cartridge files, disc images and
  folders where the profile permits them.
- Multiple discs and additional inputs such as updates, DLC and other files.
- Multi-ROM single games: several disc/game inputs (for example Lost Odyssey's
  four discs or GSRecomp's two Golden Sun ROMs) stay one library entry and one
  Steam shortcut.
- Multi-game packs via `games`: each distinct game has its own ROM inputs,
  arguments, saves, library setup state and Steam shortcut (`<recomp>--<game>`).
  Shared inputs and shared saves work as RecompLauncher defines them; another
  pack game can be added later to the same installed release without downloading
  it again.
- Input placement with `destination` (including safely unpacking the single
  matching ROM from a `.zip` when the destination is a ROM file) and with
  `into`/`name` (placing files or folders inside the install folder before setup
  and play, as RecompLauncher does, including legacy `game.update` inputs).
- Key inputs discovered in RecompLauncher's configured ROM folders
  (`prod.keys`, `title.keys`, `*.keys`, `*.key`, `keys.txt`). Legacy
  `shared: "switch.prod-keys"` / `"switch.title-keys"` inputs are read as
  per-game `.keys` files like RecompLauncher now does; the shared Wii U common
  key is validated and copied into RecompLauncher's `shared-keys` store so both
  launchers can rebuild the game.
- `requires` dependencies and profile validation checks such as IDs, file names,
  N64 codes, update SHA-256 and `.nup` build IDs where provided.
- An optional `prepare` step with placeholders, environment variables, progress
  output, cancellation, `done` checks and `prepare.options` toggles, including
  required options, defaults, OS/GPU filters and license acceptance. The QAM
  disables installation until applicable required options are enabled, and the
  chosen option arguments are passed to the setup step.
- `extract: "xdvdfs"` and `extract: "iso9660"` inputs, including an optional
  `into` folder and `check.file` verification.
- Start program detection from `start`, an existing `exe`, `AppRun`, or common
  executable rules.

The Install tab uses a compact checkbox grid and defaults to **Easy Install
recomps** on: only games with an **Easy Install** recomp and their Easy Install
options are shown.
Profiles with a start program and a required game/disc input that RecompDeck
can fully set up from the matched ROM are Easy Install; for a multi-game pack,
the inputs listed for that game count as required for it. Profiles are read from
`launcher`, `launcher_for.linux` or `ours.profile`, with catalog `games` merged
when the launcher has no games list. Enable **Non-Easy recomps**
to show **Manual** and **Unsupported** entries; manual entries may still ask
for files in their own launcher and unsupported entries show the reason.
**Emulated games** adds games and options available through RetroDECK
emulation, and **Show all** enables all three categories. The tiles show category
counts and the header shows how many games are hidden by the current filters.
Recomp cards show download
counts and RecompLauncher playability scores/rating counts when available. RetroDECK emulation
is only offered when ES-DE declares the game's system and the emulator referenced
by its `<command>` is actually installed (from ES-DE `es_find_rules.xml`,
RetroDECK components, external components or RetroArch cores); otherwise the
expanded RetroDECK emulation section explains that the emulator is not installed
and the backend refuses that emulation request.

### Multi-ROM games, multi-game packs and GSRecomp

RecompLauncher distinguishes a single game with several files from a release
holding several games:

- A game that needs several discs or ROMs has multiple `inputs` and **no**
  `games` list. It is one game, one library entry and one Steam shortcut. Lost
  Odyssey's catalog profile (four `disc` inputs) and RecompDeck's built-in
  GSRecomp profile (The Broken Seal and The Lost Age ROMs) follow this shape.
- A release that contains genuinely separate games lists them in `games` (for
  example a Pokemon Red/Blue pack). RecompLauncher gives each entry its own tile
  and shortcut, and RecompDeck mirrors that with `<recomp>--<game>` shortcuts.
  Installing, updating and removing the release stay one operation; another game
  from the pack can be added later without downloading the release again.
  Entries joined with `edition_of` are one game with several console editions,
  not a pack.

GSRecomp's releases do not include a `recomplauncher.json` yet. RecompDeck
therefore ships a small built-in compatibility profile for the `gsrecomp`
catalog entry: it treats GSRecomp as one game with two required inputs, accepts
The Broken Seal and The Lost Age as `.gba` files or a `.zip` holding one `.gba`,
copies them to `ROMs/The Broken Seal.gba` and `ROMs/The Lost Age.gba`, uses
`Saves/` for saves, and marks the recomp as Easy Install. Installing it creates
one Steam shortcut (`--play gsrecomp`). GSRecomp's own launcher still handles its
first-time game build and cartridge selection.

## Known limitations

- Windows, macOS and Android are not supported by this plugin.
- RecompLauncher's own first-run welcome screens are a desktop window (Big
  Picture starts only after setup). In Steam Game Mode, **Finish setup in Game
  Mode** avoids that window by writing the default onboarding state and library
  folder, so no Desktop Mode step is needed. The welcome setup window remains
  available for custom onboarding: RecompDeck adds or reuses a RecompLauncher
  non-Steam shortcut in Steam and launches it through Steam, so gamescope shows
  and focuses it above Steam. That shortcut also opens RecompLauncher in Big
  Picture mode after setup.
- Windows/Proton builds are not updated.
- Local builds and pinned recomps are not updated.
- Profiles with a required runtime download (for example NVIDIA DLSS) are not
  supported.
- `library.json` formats other than 4 are shown in read-only mode.
- RecompDeck's Game Mode setup uses RecompLauncher defaults; the full welcome
  choices (language, shared usage/statistics preferences, account and cloud
  saves) remain available by opening RecompLauncher. RetroDECK's first-run setup
  happens in RetroDECK itself; the setup wizard opens the app and waits for
  detection.
- The local ROM library uses ES-DE system folder names as its preferred layout.
  Existing other layouts are recognised best-effort from folder names and file
  extensions; ambiguous files in non-ES-DE folders may be skipped with a warning.
  Network shares are not walked by the local scanner. Extra local folders are
  limited to 20.
- RomM ROM downloads for recomp installs go into the ES-DE system subfolder of
  the primary extra local folder, otherwise the RecompLauncher ROM folder
  (reusing an existing alias folder such as `switch-2`), otherwise `~/ROMs`; a
  configured `romm_download_dir` override takes precedence. RetroDECK emulation
  downloads always go to RetroDECK's own ES-DE system folder.
- RecompDeck downloads RecompLauncher's official Linux x86_64 AppImage and can
  install RetroDECK as a per-user Flatpak from Flathub (or you can use Discover
  or Bazaar). It does not install `.deb`, Arch, Nix or arbitrary Flatpak packages,
  and does not update RecompLauncher, RetroDECK or ES-DE. RecompDeck does not
  install or configure emulators or BIOS/firmware files; emulator availability is
  derived from installed RetroDECK components, ES-DE rules and cores.
- Deleting an installed recomp keeps user-created files inside its folder under
  `.backups/` beside the library instead of deleting them with release files;
  **Advanced & library → Cleanup leftovers** can remove those backups later.
  Local builds are removed from the library, not deleted from disk. ROM files
  downloaded from RomM for the recomp are deleted when no other installed game
  uses them and they are not whitelisted; local/user ROMs are kept.
- RecompDeck does not handle RecompLauncher launcher updates, accounts, cloud
  saves, mods or playtime sync. RecompDeck writes or removes the Steam non-Steam
  shortcut and offers a Steam restart (now or later); RecompLauncher remains
  responsible for launching games.
- Recomp ROM inputs with profile `dumps` metadata are validated by CRC32 and
  size before installation and after RomM downloads. Headerless and headered
  copies are accepted where a system header can be identified (SNES 512-byte
  copier header, NES 16-byte iNES header). Profiles without `dumps` are not
  checksum-validated. Existing installed recomps with a mismatching dump show a
  warning in **Installed recomps**.
- RomM ROM matching covers platforms RecompDeck can map to RecompLauncher
  systems (for example SNES, NES, N64, Game Boy, GBA, DS, GameCube, Wii, Switch,
  PlayStation, Genesis, Saturn, Dreamcast and arcade). Unrecognised RomM
  platforms are ignored rather than guessed.
- RomM downloads currently support single-file ROMs only. Entries RomM reports
  as multiple files or folders, and disc descriptor sets (`.cue`, `.gdi`,
  `.m3u`) that need sibling files, are marked as not downloadable yet and show a
  clear error. Existing files are never overwritten; a matching file is reused
  after size/hash verification. For `.zip` entries RomM can report the CRC,
  MD5 and SHA-1 of the ROM inside the archive rather than of the zip file; those
  entries are verified by safely streaming the archive members, while a true
  mismatch is still rejected and the temporary download removed.
- Manual RomM save transfer is available from **Settings → Save Sync** for
  installed RecompDeck RetroDECK shortcuts matched to a RomM ROM: upload a local
  save as a new `recompdeck` slot backup version, or download a server save with
  size/MD5 verification and a backup of any different local file first. Saves are
  single files in `<RetroDECK saves_path>/<system>/` matching the ROM name and a
  save-sidecar extension; multi-file memory cards, save-state files, automatic
  background upload, sync conflict resolution across devices and after-game-exit
  hooks are not implemented. The optional automatic save download only bootstraps
  a newest RomM save when adding a RetroDECK shortcut and no local save exists.
- Recomp save sync with RomM is supported for Linux-native installed recomps
  whose save locations can be resolved from the release manifest, catalog,
  player-picked folders or an Own-setup override. Snapshots are RecompLauncher-
  compatible `rlsave.json` zips uploaded under a separate recomp emulator/slot
  namespace. Multi-game recomps include their shared save locations and each
  game's own save locations in one release snapshot; a single RomM ROM match is
  used for that release. Auto-sync downloads a newer snapshot before play by
  briefly pausing the newly started game process and uploads changed saves after
  the game closes from a background watcher; failed uploads retry with backoff.
  Restore validates size, MD5 and per-file SHA-256, backs up different existing
  files first and never deletes extra local save files. Proton/Windows recomps,
  Android save paths and recomps with no declared save location are not
  supported yet. RecompLauncher's own backups, cloud saves and account remain
  untouched.
- Recomp Steam shortcuts use the catalog's original game title and recomp name
  (`Game (Recomp)`). When the recomp name equals or already contains the
  original title, one name is shown once instead of duplicating it. Catalog
  artwork is fetched over HTTPS and cached in the
  plugin settings folder; written Steam grid files are `<appid>p` (portrait
  cover), `<appid>` (landscape grid), `_hero`, `_logo` and `_icon`. If the
  catalog has no artwork, artwork URLs are unreachable, or no catalog entry is
  available, the shortcut still works with its name and whatever local icon is
  found; no image resizing or conversion is performed.
- RomM firmware/BIOS files can be listed and downloaded to RetroDECK's configured
  `bios_path`, verified against a RomM checksum and backed up when replacing a
  different file. RecompDeck does not link firmware into emulator-specific
  folders, change emulator settings or verify that a particular emulator expects
  a given filename; it does not create a missing BIOS root whose parent drive is
  absent.
- DLC, update and multi-disc inputs work through RecompLauncher profiles from
  local files and single-file RomM ROM matches, including `.zip` archives whose
  RomM hashes are composite/per-member hashes. Multi-file RomM packages/folders
  and disc descriptor sets are still not downloaded. Key inputs are discovered in
  RecompLauncher's configured ROM folders and RetroDECK's BIOS folder; RomM
  firmware files downloaded there can be used as key inputs.
- Local ROM-folder scanning (both configured local folders and RetroDECK's ROM
  root) is skipped when the folder is on a network filesystem (for example a
  CIFS/SMB or NFS share). RecompDeck still uses RecompLauncher's cached ROMs,
  RomM and already-added RetroDECK shortcuts; this avoids blocking the QAM while
  walking a large shared library.
- RetroDECK emulation shortcuts use RetroDECK's default emulator for the selected
  ES-DE system via `flatpak run net.retrodeck.retrodeck -s <system> <path>`.
  RecompDeck does not offer per-game core/emulator selection or edit ES-DE
  gamelists. Only systems declared in ES-DE's `es_systems.xml` and mapped to a
  known platform are listed; unrecognised systems are skipped.
- RetroDECK ROM downloads support single-file ROMs only and must target the
  system folder declared by ES-DE inside RetroDECK's existing ROM root.
  Multi-file entries and disc descriptor sets are skipped or rejected with a
  clear error.
- Tender deduplication matches Tender's shortcut display names
  (`/bin/tender-rom-launcher` entries in Steam's `shortcuts.vdf`). RecompDeck
  never edits or removes Tender entries; a game with a same-named Tender
  shortcut is hidden from the Install list and RecompDeck refuses to add a
  duplicate.
- RecompDeck owns its RetroDECK launcher scripts and shortcuts. Emulated games
  are managed separately from installed recomps in **Updates → Emulated games**
  (and **Settings → RetroDECK**). Removing an emulated game deletes the wrapper
  and Steam entry and keeps saves. If it was added from RomM, its downloaded ROM
  is also deleted when no other installed game uses it and it is not whitelisted;
  local ROMs are kept. A Steam restart is offered only when Steam has a signed-in
  account and the shortcut is added or removed.
- **Advanced & library → Cleanup leftovers** removes `.backups/.../uninstall-*`
  folders and unused ROM files recorded in RecompDeck's download registry. It
  does not scan or delete arbitrary local ROM folders. Whitelisted file/folder
  paths and wildcard patterns are skipped by both cleanup and automatic ROM
  removal. RecompDeck only removes ROM files it downloaded from RomM; files that
  existed locally before RecompDeck used them are not tracked for deletion.
- RomM offline support is read-only cache fallback for the ROM list. Installing
  a RomM ROM requires a working connection to download the selected file.

If a profile looks risky or unsupported, install or update it through
RecompLauncher itself. RecompDeck leaves the existing installation untouched or
shows the profile as unsupported.
