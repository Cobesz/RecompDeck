# Developing RecompDeck

## Clean-checkout checks

Use Linux with Node.js/npm, Python 3.11+ and Git. Do not commit generated bundles,
dependencies or release ZIPs.

```sh
python3 -m unittest discover -s tests -v
python3.11 -m unittest discover -s tests -v
npm ci --no-audit --no-fund
npm run typecheck
npm run build
python3 scripts/package_plugin.py
```

`npm ci` installs the locked frontend dependencies. `npm run build` produces
`dist/index.js` (ignored by Git). `scripts/package_plugin.py` creates a Decky ZIP
with the required top-level `RecompDeck/` folder in `release/`.
`python3 scripts/check_version.py` verifies that `package.json`,
`package-lock.json`, `recompdeck/__init__.py` and the latest `CHANGELOG.md`
heading agree; add `--tag <tag>` to verify a release tag as well.

## Architecture and code map

| Path | Purpose |
| --- | --- |
| `main.py` | Decky backend entry point; loads `recompdeck.plugin.Plugin` |
| `plugin.json` | Decky plugin metadata |
| `src/index.tsx` | React Quick Access Menu frontend |
| `recompdeck/plugin.py` | Decky async callables: snapshot, refresh, update, install, jobs, settings |
| `recompdeck/service.py` | High-level service: snapshots, refresh, candidate/update orchestration, jobs |
| `recompdeck/discovery.py` | RecompLauncher data folder discovery and running-process check |
| `recompdeck/launcher.py` | RecompLauncher command discovery (including Gear Lever `~/AppImages` and desktop-entry custom folders), official AppImage download/verification, Game Mode defaults and launching for onboarding |
| `recompdeck/library.py` | `library.json` reading/writing, backups and format checks |
| `recompdeck/catalog.py` | Catalog loading and normalization |
| `recompdeck/releases.py` | Release lookup, update selection and asset selection |
| `recompdeck/assets.py` | Linux x64 asset selection (adapted from RecompLauncher) |
| `recompdeck/roms.py` | ROM matching and lightweight scanner (adapted from RecompLauncher) |
| `recompdeck/candidates.py` | New-recomp candidates and input matching from found ROMs and RomM |
| `recompdeck/romm.py` | Separate RomM HTTP client: URL/origin rules, redirect refusal, token auth, version gate and downloads |
| `recompdeck/romm_library.py` | RomM platform mapping, ROM conversion, pagination and library cache |
| `recompdeck/romm_downloads.py` | Safe single-file RomM downloads with size/hash verification and conflict protection |
| `recompdeck/retrodeck.py` | Read-only RetroDECK/ES-DE detection, emulator availability, ROM scanning, safe launcher wrappers and Flathub install/open |
| `recompdeck/local_library.py` | Local ROM folder layout, ES-DE folder mapping, scanning and download targets |
| `recompdeck/emulation.py` | Local/RomM install-game grouping, recomp/emulator choices and the owner-only RetroDECK shortcut registry |
| `recompdeck/saves.py` | Backup-first RetroDECK local/remote save detection, upload and verified download helpers |
| `recompdeck/recomp_saves.py` | Recomp save-location resolver, RecompLauncher-compatible snapshot zip, restore validation and RomM upload/download helpers |
| `recompdeck/firmware.py` | Checksum-verified firmware/BIOS downloads into RetroDECK's BIOS folder |
| `recompdeck/checksums.py` | Streaming MD5/SHA-1/CRC32/SHA-256 helpers used by save and firmware transfers |
| `recompdeck/manifest.py` | `recomplauncher.json` parser, validation and placeholder expansion |
| `recompdeck/dumpcheck.py` | CRC32/size/hash validation of local and RomM ROM dumps against profile `dumps`, including SNES/NES header variants and cached signatures |
| `recompdeck/cleanup.py` | Cleanup whitelist matching, uninstall/download path removal and the owner-only `rom_downloads.json` download registry |
| `recompdeck/setup.py` | `prepare` step execution with progress, logs and cancellation |
| `recompdeck/archives.py` | Safe ZIP/tar/7z/AppImage extraction (never runs AppImages) |
| `recompdeck/disc_extract.py` | XDVDFS parser and ISO9660 extraction via `7z` |
| `recompdeck/install_engine.py` | Download, verification, staging, extraction, atomic replacement, rollback and safe deletion |
| `recompdeck/http.py` | Public catalog/release HTTP client, URL validation, ETag cache, checksummed downloads; shared TLS context helper |
| `recompdeck/steam.py` | Binary `shortcuts.vdf` handling, recomp and RetroDECK shortcut detection/removal, Tender duplicate checks and Steam restart |
| `recompdeck/jobs.py` | Background jobs, queueing, cancellation, log tail and clearing finished activity entries |
| `recompdeck/nup.py` | `.nup` build ID reader |
| `recompdeck/__main__.py` | CLI for backend debugging outside Decky |
| `tests/` | `unittest` suite with synthetic fixtures and a local HTTP server |
| `scripts/package_plugin.py` | Builds the Decky-installable ZIP |
| `scripts/check_version.py` | Verifies that release version markers and tags agree |
| `scripts/release_train.py` | Bundles pending Dependabot updates into one patch release |

### Data and update flow

1. Discovery locates RecompLauncher's data folder and `library.json`.
2. `CatalogService` and `ReleaseService` load cached/public catalog and release
   data, then choose a Linux x64 asset.
3. Updates are checked without changing local files. Starting an update or
   install creates a background job.
4. The install engine downloads to a temporary folder, verifies SHA-256, extracts
   to staging and validates archive paths and symlinks.
5. Release files are replaced through `FileTransaction`, with rollback if any
   step fails. User files such as saves and `recompdata/` are preserved.
6. `library.json` is updated atomically with a backup, preserving unknown fields.
7. If the profile needs setup, RecompDeck places active `into`/`name` and
   `destination` inputs, imports the Wii U common key into RecompLauncher's
   `shared-keys` store when applicable, rejects unticked required
   `prepare.options`, then `run_prepare` runs the release's program with
   controlled arguments/environment, progress parsing, `done` checks and process
   group cancellation. `prepare.options` and input matches are persisted as
   `prepare_opts` and `setup_inputs`.
8. If requested (the normal QAM install flow), `recompdeck/steam.py` discovers the
   RecompLauncher command, updates each signed-in Steam account's binary
   `shortcuts.vdf` atomically with a `--play <id>` shortcut, keeps a backup, and
   marks the job result with `steam_restart_required`. The frontend then asks
   whether to **Restart Steam now** or **Later**; choosing now starts a separate
   `steam-restart` job through `service.restart_steam()`. Restart detection tracks the Steam PIDs that existed before shutdown, tolerates slow shutdowns and detects an already-restarted Steam instead of treating lingering helpers as failure. Steam shortcuts use
   `shortcut_game_name()` (original game + recomp name, or one name when the
   recomp name equals/contains the original title) and catalog artwork is
   cached under `<settings>/steam-art/` and copied to each account's
   `config/grid/` files (`<appid>p`, `<appid>`, `_hero`, `_logo`, `_icon`).
   Existing shortcuts are
   preserved and an existing RecompDeck entry for the same recomp is replaced in
   place.
9. `recompdeck/launcher.py` checks installation and onboarding. Launching
   RecompLauncher directly in Desktop Mode or RetroDECK merges desktop-session
   variables (`DISPLAY`, `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR`,
   `DBUS_SESSION_BUS_ADDRESS`, `XAUTHORITY`) because Decky's service environment
   omits them, and reports an immediate non-zero exit as an error. In Steam Game
   Mode, gamescope's Steam-controlled focus list only includes Steam-launched
   windows, so `recompdeck/steam.py` writes a small `--bigpicture` wrapper and
   `.desktop` entry in plugin settings, asks an open Steam to add the
   `RecompLauncher` non-Steam shortcut via `steam://addnonsteamgame/...`, and
   launches it with `steam://rungameid/<gameid>`; this works without restarting
   Steam and makes the first-run window appear above Steam. If RecompLauncher
   is missing, its official Linux build metadata is read from
   `https://recomplauncher.com/launcher/version.json`, the AppImage is downloaded
   to `~/Applications/RecompLauncher.AppImage`, verified against the feed's
   SHA-256 and made executable. RecompLauncher onboarding always runs through
   its own welcome setup window; RecompDeck does not create default library
   folders or write onboarding state for the user. Library writes also enable
   `settings.rebuild_after_update_all` and each managed entry's
   `rebuild_after_update`, removing managed ids from
   `settings.ui.rebuild_after_update_skip`, so RecompLauncher does not prompt
   about rebuilding after updates. The background watcher migrates existing
   libraries to those defaults and queues RecompDeck's own `rebuild` job for any
   recomp whose `set_up` differs from `tag` or has `build_cut` set, when
   RecompLauncher is closed, the game is not running, and its stored setup
   inputs are available; failed attempts are not retried for the same state.
   The snapshot reports `installed`, `onboarded` (`settings.setup_done`) and
   `ready`.
   While a Game Mode onboarding launch is running, the background watcher polls
   `library.json` every 0.5 s, verifies the Steam shortcut scope is still alive,
   and on `setup_done` closes RecompLauncher and increments a completion event.
   The plugin frontend's persistent timer sees that event and reopens the Decky
   Quick Access Menu with `Navigation.OpenQuickAccessMenu(QuickAccessTab.Decky)`;
   manual exit or a 30-minute timeout clears the watcher without an event.
   `session_env` ignores stale `gamescope-*` sockets, so Desktop Mode and Game
   Mode are distinguished by a live listening gamescope socket. RetroDECK
   detection similarly reports `installed` and `ready`, and a
   confirmed install runs `flatpak remote-add --user --if-not-exists flathub ...`
   then `flatpak install --user -y --noninteractive flathub
   net.retrodeck.retrodeck`. When neither mode is ready the QAM shows the setup
   panel for both apps; Settings always remains available.
10. Snapshots list installed recomps with `in_steam`, detected from `--play`
    launch options and RecompLauncher launch scripts in existing shortcuts. Delete
    jobs move the install folder into the library's `.backups` tree, remove it
    from `library.json` after an atomic backup, delete only release files listed
    in the entry while keeping user files, and remove matching Steam shortcuts
    (setting `steam_restart_required` when one was removed, so the frontend can
    offer **Restart Steam now** or **Later**). Recomp installs store
    `input_sources` for RomM-downloaded inputs; deleting a recomp or emulated
    game removes those tracked RomM ROMs when unreferenced and not whitelisted,
    while local ROMs stay. `scan_cleanup()` lists uninstall backups and unused
    registry ROMs; `start_cleanup()` removes all non-whitelisted leftovers in a
    background `cleanup` job. ROM inputs with profile `dumps`
    are checked before starting a job (including cached RomM hashes),
    re-checked after RomM download with cleanup of newly downloaded mismatches,
    and validated again in `InstallEngine._validate_input()`; installed entries
    with a mismatching dump get a `dump_warning` in snapshots.

### RomM flow

RomM uses a deliberately separate client (`recompdeck/romm.py`) from the public
catalog/release `HttpClient`. The public client restricts hosts and refuses LAN
HTTP, while a user-configured RomM server may legitimately be an HTTP LAN
address. `RommClient` therefore:

- normalizes server URLs and binds a stored token to one exact scheme/host/port
  origin; cross-origin redirects are refused before any header is forwarded;
- supports an explicit per-server **Allow insecure SSL** setting, and disables
  environment proxies for loopback test addresses;
- checks `/api/heartbeat` for the minimum RomM server version before token
  minting, pairing exchange, sign-in and library refresh;
- sends credentials only to `/api/client-tokens` (Basic, one request) or as a
  bearer token on same-origin API calls, never in query strings or logs.

`SettingsStore` keeps `romm_url`, `romm_allow_insecure_ssl`,
`romm_download_dir`, `local_rom_dirs` and `setup_wizard_completed` public in
snapshots, while `romm_api_token`, `romm_api_token_origin` and user/version
metadata stay private in owner-only `settings.json`. Signing out or changing the
server origin clears the token and the cached library; a changed token also drops
the previous cache.

`romm_library.fetch_library` asks `/api/platforms`, maps known platform slugs or
names to RecompLauncher systems, pages `/api/roms` per mapped platform in `id`
order and converts entries to the same lightweight ROM shape used locally, with
a virtual `romm://<id>/<filename>` path and `source: "romm"`. Unavailable or
unsafe entries are skipped. Matching merges these with local ROMs, preferring a
local file with the same system and filename. `manifest.InputFormat.matches`
accepts virtual paths by extension; the downloaded local file is validated
again by the install engine.

During `RecompService.start_install`, any `romm://` input is downloaded before
`InstallEngine.install` runs. `romm_downloads.download_rom_path` fetches the ROM
detail, rejects multi-file/folder/disc-descriptor entries and unsafe names,
writes to a `.recompdeck-part` file, verifies expected size and available hashes
(including single-member inner hashes and RomM `archive_members` per-member
hashes for composite archive hashes), and renames atomically into place; it reuses an already matching file and
refuses to overwrite a different one. The existing serial `JobManager` reports
the `download` phase and cancellation; downloaded file paths replace virtual
paths before the existing validation and setup steps.

### Local ROM library and setup flow

`local_library.layout_for(info)` builds the folder layout for the local ROM
source. When RetroDECK is installed, ES-DE's declared systems and relative
folders/extensions are authoritative (read-only from `es_systems.xml`); a
built-in ES-DE-compatible mapping fills gaps such as Switch 2 or a machine
without RetroDECK. `scan_local_dirs()` walks configured `local_rom_dirs` in
order, skips network mounts and hidden/system folders, detects systems from the
ES-DE relative folder first and falls back to extension detection for existing
other layouts, and returns entries with `source: "local"`. `check_rom_dir()`
validates a directory (optionally creating it) and returns a scan preview for
the Settings modal. `download_target()` maps a canonical Recomp system to its
ES-DE folder under the primary local root. `open_local_rom_folder()` opens the
primary local ROM root in the desktop file manager (creating `~/ROMs` if no
folder is configured).

`RecompService._collect_roms()` merges RecompLauncher ROMs, configured local
ROMS, RetroDECK-scanned ROMs and RomM entries (deduplicating by path and linking
a local file to a matching RomM id by system + filename). Multi-game profiles
(`manifest.Profile.games`, or catalog `games` merged into the profile) emit one
candidate per pack game; `build_install_games()` attaches each candidate to the
ROM row matching that game's input. Installed packs keep one release entry with
`games` state and can gain another game later through the same install flow.
`builtin_profiles.py` holds the small GSRecomp compatibility profile used when
the catalog/release has no manifest; it models GSRecomp as one game with two
required ROM inputs, not a `games` pack, so it produces one shortcut. `emulation.build_install_games()`
groups all local and RomM entries by canonical system and normalized title,
prefers local matches for the default selection, matches recomp candidates by
any local path or RomM id, reports `sources`/`has_local`/`has_romm`, and keeps
the existing Easy Install/Manual/Unsupported and emulator availability rules.
For a recomp install with a `romm://` input, `start_install()` downloads into
the primary local folder's ES-DE system subfolder (or `romm_download_dir`
override; legacy RecompLauncher ROM folders keep their old direct target until
a local library folder is added) and rescans the local library afterwards.
RetroDECK emulation downloads still go to RetroDECK's own ES-DE system folder.

The setup wizard is driven by `settings.setup_wizard_completed` plus live
detection. Every fresh or legacy install without an explicit completion flag
starts the wizard, and the wizard cannot be skipped as a whole: the normal tabs
render only after the final **Finish setup** step, and Settings → Advanced can
restart it at any time. RecompLauncher is a required step with no skip; optional
steps (RetroDECK, RomM) are clearly labelled optional and **Next** leaves them
for later in Settings. The RecompLauncher step opens RecompLauncher's own
welcome setup window (through Steam in Game Mode) and never creates default
library folders itself. Its background watcher detects completed onboarding,
closes RecompLauncher and lets the frontend reopen the Quick Access Menu on the
Decky tab. Optional extra local ROM folders are managed under Settings →
Advanced & library rather than a wizard step because RecompLauncher's chosen
ROM folder is used automatically.
`check_setup` re-detects RecompLauncher, RetroDECK, local folders and Steam
cheaply without the public catalog refresh; `check_rom_dir` powers the folder
modal. The wizard polls `check_setup` while waiting for external apps and uses
the existing background jobs for RecompLauncher and RetroDECK installation. A
RecompLauncher process opened while setup is unfinished is tracked by PID and
closed with SIGTERM once `check_setup` detects `setup_done`.

### RetroDECK emulation flow

`retrodeck.detect()` checks for RetroDECK's Flatpak config marker
`~/.var/app/net.retrodeck.retrodeck/config/retrodeck/retrodeck.json`. When
present it reads `retrodeck.json` paths (top-level or under `paths`), ES-DE's
`es_settings.xml` `ROMDirectory` and ES-DE's `es_systems.xml` (bundled Flatpak
deployment, overlaid by `custom_systems`). `%ROMPATH%` paths are resolved
against the configured ROM root; system names are validated and folders outside
that root are rejected with a warning. A system's accepted extensions come from
its `<extension>` list. Detection reports `found` and `ready` separately so the
UI can show why RetroDECK is unavailable (missing systems file, invalid JSON,
missing ROM folder or missing `flatpak`).

`retrodeck.scan_roms()` scans files in declared system folders using the
declared extensions. `service._collect_roms()` merges RecompLauncher ROMs
(from `library.roms` or a lightweight fallback scan), RetroDECK-scanned ROMs
(deduplicated by path) and RomM entries (local preferred by system + filename).
The same combined list feeds recomp matching and emulation grouping, so a ROM
found in RetroDECK can also be used for a recomp and a RomM ROM can be used for
either route. `emulation.build_games()` groups variants of a game by ES-DE
system and title words, resolves the ES-DE system via the alias map, records
whether a recomp candidate or installed recomp exists, and marks the default
ROM match.

`service.start_emulation()` resolves the selected local or `romm://` ROM (or
accepts an explicit validated system for an unlisted local file), validates its
extension against the ES-DE system and creates a background job. The job first
preflights Steam (signed-in account, Tender name conflict), downloads a RomM
ROM into the ES-DE system folder inside RetroDECK's existing ROM root (reusing
`romm_downloads.py` size/hash/cancellation checks), writes an executable
`retrodeck-launcher/<id>.sh` wrapper with `shlex.quote`-escaped fixed argv
(`exec <flatpak> run net.retrodeck.retrodeck -s <system> <path>`), and calls
`steam.add_emulation_to_steam()`. That adds or updates a RecompDeck-tagged Steam
shortcut whose launch options hold a unique
`recompdeck-retrodeck:<shortcut_id>` marker. A short owner-only
`emulation.json` registry tracks created shortcuts and wrapper paths so
`remove_emulation()` can remove only RecompDeck's own entry and wrapper. Tender
shortcuts are detected by their `/bin/tender-rom-launcher` executable suffix and
are never edited or removed; a matching Tender display name blocks adding a
duplicate. The backend keeps an emulation-only refresh path, but the current
frontend requires RecompLauncher as a mandatory wizard step before normal tabs
are shown.

### Saves, firmware and native recomp saves

Save handling is intentionally narrow and backup-first:

- `saves.list_local_saves()` finds single-file saves in
  `<saves_path>/<ES-DE system>/` whose stem matches the ROM and whose extension
  is a known save sidecar. `saves.download_target_name()` restores a server save
  as `<ROM stem>.<extension>`, not a version-tagged RomM filename, so emulators
  find it.
- Uploads call `RommClient.upload_save()` (multipart `saveFile`) with
  `slot=recompdeck`, `autocleanup=true` and a 10-version limit, plus the local MD5
  as `content_hash`. RomM therefore creates a new backup version or returns an
  existing identical one instead of overwriting a server save.
- Downloads call `RommClient.download_save_content()` into a hidden `.part` file,
  check size and MD5, compare an existing target's MD5, copy a different existing
  target to `<runtime>/file-backups/save-backups/`, and only then atomically
  replace. Symlink/non-regular targets are refused. `RecompService` exposes
  `get_emulation_saves`, `start_save_upload` and `start_save_download`; save
  operations are serial jobs shown in Activity.
- `SettingsStore` keeps `romm_saves_auto_download` (default off). When enabled,
  `start_emulation` tries to download the newest RomM save for a RomM-matched
  game **only when no local save exists for that ROM**. Skips and failures are
  logged and never block adding the shortcut; a cancel still cancels the job.
- `RommClient.list_firmware()` flattens the firmware lists carried by RomM's
  `/api/platforms` response (skipping `missing_from_fs`, resolving each file's
  owning platform by `platform_id`). `firmware.download_firmware()` requires at
  least one RomM checksum (MD5/SHA-1/CRC32), downloads to a `.part` file, verifies
  it, reuses an identical existing file and backs up a different one to
  `<runtime>/file-backups/firmware-backups/` before replacing it in RetroDECK's
  `bios_path`. `list_firmware`/`start_firmware_download` expose this in Settings.

**Recomp saves** are resolved from RecompLauncher metadata in this order: the
installed release manifest (`entry.release_file` or `recomplauncher.json`), the
catalog `launcher.saves`/`saves` entry, player-picked `save_place` /
`more_save_places`, and a `save_override` only for Own-setup single-place
recomps. Supported placeholders are `{install}`, `{data}` (= `<install>/recompdata`),
`{local}`, `{config}`, `{home}`, `{documents}` and `{appdata}`; wildcards are
allowed only in the final component. Scanning follows RecompLauncher's safety
rules (skip symlinks, caches, mods, logs, game files/archives, release files and
unsafe paths; size limits). Proton/Windows recomps and unknown save locations
return explicit unsupported/unknown states. Multi-game packs contribute their
shared `saves` plus each game's own `saves` to one release snapshot.

`recomp_saves.py` creates RecompLauncher-compatible snapshot zips with
`rlsave.json` (format 1, save templates, per-file SHA-256/size and a set hash)
and entries `<spot>/<relative path>`. Restore validates the manifest, path
safety, per-file size/SHA-256, spot compatibility, backs up different existing
files under `<runtime>/file-backups/recomp-save-backups/`, writes atomically and
does not delete extra files. Uploads use `RommClient.upload_save()` with
`emulator=recompdeck-recomp` and a stable per-recomp slot
(`recompdeck-recomp-<folder>`), autocleanup 10 and content MD5. RetroDECK save
lists and auto-download paths filter out recomp snapshots via
`recomp_saves.is_recomp_save()`.

`RecompService` exposes `get_recomp_saves`, `start_recomp_save_upload` and
`start_recomp_save_download`; snapshot overviews are included in the plugin
snapshot as `recomp_saves`. A background watcher thread started by plugin
`_main` (and stopped by `RecompService.close`) polls RecompLauncher's
`<data>/playing/<folder>` markers every 200 ms. On a new marker it resolves the
newly spawned game process group (group leader child of the RecompLauncher PID
in the marker), sends SIGSTOP, restores a newer RomM snapshot when local saves
are clean, then always SIGCONTs; suspended group IDs are persisted for restart
recovery. On marker removal it queues an automatic upload job; changed saves
only are uploaded (hash dedup), failures stay pending with 15s–300s retry
backoff, and the state lives owner-only in `recomp_save_state.json`.
`SettingsStore.recomp_saves_auto_sync` defaults on and controls both directions.

### Frontend

The QAM is a small React/TypeScript screen using `@decky/api` callables and
`@decky/ui` components. It polls `get_snapshot` and keeps Updates, Install and
Settings in a compact three-tab bar; tab and Settings-section navigation is kept
in session storage so returning from a modal restores the screen. The native
Decky QAM content area is narrow (about 300 CSS px), so tabs, rows and option
controls use compact layouts. The root
`Focusable` handles `BUMPER_LEFT`/`BUMPER_RIGHT` (`LB`/`RB` or `L1`/`R1`) to switch
tabs and moves Steam's virtual focus to the new active tab through `navRef`.
The controller prompts sit immediately to the left and right of the tab grid and
read the active controller type from Steam's `SteamUIStore`/`ControllerStore`;
they render Steam Input glyphs from `/steaminputglyphs/`, with text fallbacks
when no controller or glyph asset is available.
Custom Focusables use `.recompdeck-focus-ring` / `.recompdeck-row-focus` for a
bright blue focus ring and background highlight; destructive buttons use
`.recompdeck-danger-focus` and a red style.

The setup wizard (`SetupWizard` in `src/index.tsx`) renders whenever
RecompLauncher is not ready or `setup_wizard_completed` is false. It has five
steps — Welcome, RecompLauncher (required, no skip), RetroDECK (optional),
RomM (optional), Finish — with a percentage-based progress bar, Back/Next,
inline errors, active job progress/cancel and a step persisted in session
storage across modal/QAM remounts. Optional steps are labelled **Optional** and
simply continue with **Next**; there is no separate Skip button. The Finish
summary lists RecompLauncher, RetroDECK and RomM (not Local ROMs).
`RomFolderModal` validates/creates a folder through `check_rom_dir` and saves
extra `local_rom_dirs`; Settings → Advanced & library reuses it with the active
local ROMs folder, Add/Open actions, optional extra folder rows with
primary/remove actions and the RecompLauncher library path. The Install tab
shows **Open local ROMs folder** next to **Connect RomM** when only local ROMs
are present.

The Install tab combines local and RomM games: `list_install_games` returns
grouped games with source labels (`Local`, `RomM`, or both), platform metadata,
matching recomps filtered by Easy Install vs non-Easy, hidden installed
games/shortcuts and per-system emulator status. The QAM shows compact game rows
that expand into a Recomp choice list (each option labelled **Easy Install**,
**Manual** or **Unsupported**) and a RetroDECK emulation choice that explains inside the expanded
section why emulation is unavailable when `emulator_available` is false. It keeps
progressive **Show more** batches, ROM switching, `prepare.options` toggles and a
confirmation dialog before `Install & add to Steam` or `Add to Steam with
RetroDECK`. After the job completes with `steam_restart_required`, the frontend
prompts **Restart Steam now** or **Later** instead of restarting automatically.
`list_install_games()` accepts explicit `show_easy`, `show_non_easy` and
`show_emulation` checkbox flags (plus legacy `mode`/`include_non_easy`),
returns category and hidden counts, and keeps the default Easy Install view
while `Show all` includes every category. Recomp candidates include catalogue
`downloads` and cached `play-scores.json` playability score/count. The Updates
tab separates **Installed recomps** from **Emulated games**, reusing
the same emulated-game cards and **Remove emulated game** action as Settings →
RetroDECK. Active jobs render at the top under **Active job**; finished failures
remain in the bottom **Activity** section with **Clear finished**. Advanced &
library adds a **Cleanup leftovers** panel with whitelist add/remove, scan
results and the bulk cleanup action. With no local folders
and no RomM connection the tab shows Add ROM folder / Connect RomM actions.

The Settings tab uses a section overview and edit-modal pattern: an overview of
RomM connection, Save Sync, Firmware & BIOS, RetroDECK, RecompLauncher and
Advanced & library, each opening a focused section with a back row. URL, download-folder and data-folder fields use a shared
text-input modal; RomM sign-in uses a modal with pairing-code, password and
API-token modes and inline errors; confirmations use `ConfirmModal`. Save Sync
opens a per-shortcut save-manager modal that lists local/server saves, uploads
backup versions and confirms backup-first downloads. Advanced & library can
restart the setup wizard. The Emulation tab from earlier releases is removed;
emulation lives in the Install tab and shortcut management in Settings.

### UX/UI research for the wizard

Before building the wizard the design was checked against general setup-wizard
guidance and Decky/Steam QAM patterns:

- NN/g's wizard guidance and common wizard-pattern references favour short,
  focused linear steps, a visible progress indicator, a clear way back and not
  making users guess what is required. The wizard uses five steps, one decision
  per step and a **Step X of 5** label plus progress bar.
- Setup-wizard UX guidance stresses honest interruption handling and optional
  integrations: label optional steps clearly, let users continue with **Next**
  and return later through contextual settings, and preserve progress across
  interruptions. Optional steps are labelled **Optional**, leaving them yields a
  clear "Skipped — optional" summary, and the step index is stored in session
  storage so a QAM remount does not lose the user's place.
- Decky/Steam QAM guidance highlights the narrow panel, focus-driven scrolling,
  modal patterns and the need to keep a single continuous surface with explicit
  focusable controls. The wizard reuses the same compact rows, focus ring,
  modals and `ConfirmModal` conventions as Settings, and shows job progress
  inline instead of opening a second workflow.

External references consulted: [NN/g: Wizards](https://www.nngroup.com/articles/wizards/),
[UI Patterns: Wizard](https://ui-patterns.com/patterns/Wizard),
[Eleken: Wizard UI pattern](https://www.eleken.co/blog-posts/wizard-ui-pattern-explained),
and [Decky UI learnings](https://github.com/mdeguzis/decky-proton-pulse/wiki/Decky-UI-Learnings).

## Manifest and profile support

Supported features and known limitations are documented in
[compatibility and limitations](compatibility.md). The backend follows the open
`recomplauncher.json` format documented by RecompLauncher. When extending
profile support:

- update `manifest.Profile.install_blocker()` and the corresponding checks in
  `install_engine.py` / `setup.py`;
- extend input matching in `candidates.py` and update the QAM card if needed;
- add synthetic tests in `tests/test_manifest.py`, `tests/test_multi_input.py`,
  `tests/test_disc_extract.py` or `tests/test_integration.py`.

Do not silently install unsupported profiles. Report a clear reason in snapshots
so the QAM can show it.

## Documentation style

The README is a short landing page, not a changelog or implementation guide:

- keep it focused on what the plugin is, a few user-facing highlights,
  requirements, install steps and basic usage;
- keep the Highlights list to at most about six short points;
- put detailed behavior and troubleshooting in `docs/user-guide.md`,
  compatibility details in `docs/compatibility.md`, internals in this file, and
  changes in `CHANGELOG.md` / `docs/release-notes.md`;
- do not repeat release notes, UI microcopy, sorting rules or implementation
  details in the README.

`tests/test_documentation.py` checks the README structure, links, screenshots,
word count and highlight count.

## Testing

The default suite uses synthetic data only:

- unit tests cover assets, ROM matching, manifest parsing, library safety,
  archives, setup, rollback, NUP parsing and release validation;
- `tests/test_integration.py` runs end to end against temporary RecompLauncher
  data, a temporary library, synthetic ROMs and a local HTTP server for catalog,
  releases, release ZIPs and RecompLauncher download metadata; it also covers
  easy-install classification, AppImage installation/onboarding status, Steam
  shortcut tracking and safe deletion;
- `tests/test_multi_input.py` covers multiple discs, keys, DLC and `requires`;
- `tests/test_manifest.py` and `tests/test_integration.py` cover multi-game
  packs, per-game inputs/args/saves/setup, adding a second pack game, multi-disc
  single-game installs (one shortcut) and the GSRecomp compatibility profile;
- `tests/test_disc_extract.py` covers XDVDFS and builds a synthetic ISO9660 image
  for real `7z` extraction when `7z` is installed;
- `tests/test_plugin.py` covers the Decky callables, `prepare_opts` forwarding,
  Steam actions, RomM auth and setup/folder checks;
- `tests/test_local_library.py` covers ES-DE layout fallback, local folder
  scanning/network skipping, folder validation/creation, local/RomM mixed
  grouping, local download targets and wizard/settings migration;
- `tests/test_romm.py` and `tests/fake_romm.py` cover URL/origin security,
  redirect refusal, token/pairing/password auth, version gate, pagination,
  mapping, cache/offline fallback, safe downloads (hash/size/cancel/conflict),
  token clearing, local preference and end-to-end RomM install through a
  synthetic RomM HTTP server;
- `tests/test_retrodeck.py` covers RetroDECK/ES-DE parsing, extension/path
  safety, ROM scanning/grouping, wrapper quoting, Tender deduplication,
  RecompDeck shortcut ownership/update/removal and end-to-end emulation jobs
  (local and RomM, including no-RecompLauncher mode, cancellation and conflict
  errors);
- `tests/test_phase3.py` covers RomM save listing/upload/download, multipart and
  dedup behavior, local backups on conflict, checksum/size/symlink refusals,
  opt-in automatic save downloads, firmware listing/checksum/backup/conflict and
  auth errors, RetroDECK BIOS key discovery and RomM DLC/update/multi-disc
  candidate matching;
- `tests/test_steam.py` covers binary VDF parsing/writing, preserving existing
  shortcuts, launch-script detection, shortcut removal, multi-account updates,
  invalid-file refusal, launcher discovery and Steam restart sequencing with
  mocked process calls;
- `tests/test_launcher.py` covers official AppImage feed validation, checksummed
  download/install, session detection and opening RecompLauncher;
  `tests/test_steam.py` also covers the RecompLauncher Steam shortcut and Game
  Mode launch path;
- `tests/test_documentation.py` checks documentation links, screenshots and
  release-facing contracts.

No test uses real ROMs, keys, saves, personal paths, the network or a real Steam
restart. Tests for Steam shortcut writes use temporary Steam folders and patched
process calls. `npm run build` and typecheck run separately in CI. If `7z` is
unavailable, the ISO9660 test is skipped with a clear message; install `7z` to
run it.

### Manual checks against a real installation

Read-only snapshot/refresh outside Decky:

```sh
python3 -m recompdeck snapshot --settings-dir /tmp/recompdeck-test
python3 -m recompdeck refresh --settings-dir /tmp/recompdeck-test
```

This reads the real RecompLauncher data folder and writes only to the temporary
settings folder. Check that the expected library folder, ROM folders, installed
recomps and candidates appear while the real `library.json` stays unchanged.

For a full update or install test, use copies of the data folder and library in
temporary locations (or a test Steam Deck), never the real game files.

### Native QAM in Steam

The running Steam client can switch to GamePad/Big Picture UI with
`SteamClient.UI.SetUIMode(4)` from the `SharedJSContext` target. Open Quick Access
with `DFL.Navigation.OpenQuickAccessMenu(DFL.QuickAccessTab.Decky)`, select
**RecompDeck** and inspect the `QuickAccess_*` target DOM/screenshot. Use
**Check for updates** to exercise the real refresh flow against a controlled data
folder; do not apply an update or install to the real library.

## Packaging and local installation

`python3 scripts/package_plugin.py` builds `release/recompdeck-v<version>.zip`.
The ZIP has a top-level `RecompDeck/` folder containing `plugin.json`, `main.py`,
`recompdeck/`, `dist/index.js` and docs. Install it through Decky Loader's
**Developer → Install Plugin from ZIP File**, or extract the folder to Decky's
plugins directory and reload Decky Loader.

## CI, releases and CodeQL

The CI workflow runs the Python tests on two supported versions, then checks
version markers, typechecks, builds the frontend, packages the ZIP and validates
its layout. It runs on pushes to `main`, pull requests and manual dispatches.

Pushing a `v*` tag triggers the Release workflow, which calls the same CI checks
and only then publishes the GitHub release with the packaged ZIP and a `.sha256`
checksum file, using `docs/release-notes.md` as the release notes. To prepare a
release, update every version marker, the changelog entry and the release notes,
commit, create the matching `v<version>` tag and push the tag. Re-running the
workflow never replaces already published assets; it only uploads any missing
assets.

The CodeQL workflow scans Python and TypeScript/JavaScript on pushes to `main`,
pull requests and a weekly schedule; findings appear under the repository's
Security → Code scanning alerts. Dependabot pull requests skip CodeQL because
they cannot run untrusted scans with a write token; CI still tests their built
plugin.

`.github/dependabot.yml` groups minor/patch npm version updates by production
and development dependencies and groups GitHub Actions updates. Major version
updates stay individual pull requests and are still tested by CI. The
Dependabot automation workflow labels production npm updates `release-pending`
and auto-merges semver updates that touch only package files (npm) or workflow
files (GitHub Actions) after the required CI checks; a failing check leaves the
pull request open for manual work. Critical production security updates
(CVSS 9.0 or higher, patch/minor, no maintainer changes, package files only)
get `security-release`, and major production updates get `maintenance-release`;
both trigger an immediate bundled release after merging.

The Release train workflow runs on Monday/Wednesday/Friday and on pushes to
`main`. Scheduled and manual runs release all merged `release-pending` pull
requests as one patch release; a push only releases immediately when a merged
`security-release` or `maintenance-release` pull request is pending. Runs with
nothing pending do nothing. The release script bumps the version once, updates
the changelog and release notes, commits and pushes the tag, which triggers the
Release workflow. Automation requires an `AUTOMATION_TOKEN` secret in both
Actions and Dependabot secrets; see
[releasing](releasing.md#automated-dependency-releases).

For CLI debugging:

```sh
python3 -m recompdeck snapshot --settings-dir /tmp/recompdeck-test
python3 -m recompdeck refresh --settings-dir /tmp/recompdeck-test --json
```

The CLI uses the real RecompLauncher data folder read-only by default and writes
only to its temporary settings/runtime folders.

## Future adapter

If RecompLauncher adds a headless CLI or local API, a second adapter can fill the
same service interface in `service.py`/`install_engine.py` (for example
`recompdeck/upstream_cli.py`) without changing the QAM frontend. The current
direct adapter remains the fallback.
