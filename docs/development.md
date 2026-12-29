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

## Architecture and code map

| Path | Purpose |
| --- | --- |
| `main.py` | Decky backend entry point; loads `recompdeck.plugin.Plugin` |
| `plugin.json` | Decky plugin metadata |
| `src/index.tsx` | React Quick Access Menu frontend |
| `recompdeck/plugin.py` | Decky async callables: snapshot, refresh, update, install, jobs, settings |
| `recompdeck/service.py` | High-level service: snapshots, refresh, candidate/update orchestration, jobs |
| `recompdeck/discovery.py` | RecompLauncher data folder discovery and running-process check |
| `recompdeck/launcher.py` | RecompLauncher command discovery, official AppImage download/verification and launching for onboarding |
| `recompdeck/library.py` | `library.json` reading/writing, backups and format checks |
| `recompdeck/catalog.py` | Catalog loading and normalization |
| `recompdeck/releases.py` | Release lookup, update selection and asset selection |
| `recompdeck/assets.py` | Linux x64 asset selection (adapted from RecompLauncher) |
| `recompdeck/roms.py` | ROM matching and lightweight scanner (adapted from RecompLauncher) |
| `recompdeck/candidates.py` | New-recomp candidates and input matching from found ROMs and RomM |
| `recompdeck/romm.py` | Separate RomM HTTP client: URL/origin rules, redirect refusal, token auth, version gate and downloads |
| `recompdeck/romm_library.py` | RomM platform mapping, ROM conversion, pagination and library cache |
| `recompdeck/romm_downloads.py` | Safe single-file RomM downloads with size/hash verification and conflict protection |
| `recompdeck/manifest.py` | `recomplauncher.json` parser, validation and placeholder expansion |
| `recompdeck/setup.py` | `prepare` step execution with progress, logs and cancellation |
| `recompdeck/archives.py` | Safe ZIP/tar/7z/AppImage extraction (never runs AppImages) |
| `recompdeck/disc_extract.py` | XDVDFS parser and ISO9660 extraction via `7z` |
| `recompdeck/install_engine.py` | Download, verification, staging, extraction, atomic replacement, rollback and safe deletion |
| `recompdeck/http.py` | Public catalog/release HTTP client, URL validation, ETag cache, checksummed downloads; shared TLS context helper |
| `recompdeck/steam.py` | Binary `shortcuts.vdf` handling, shortcut detection/removal and Steam restart |
| `recompdeck/jobs.py` | Background jobs, queueing, cancellation and log tail |
| `recompdeck/nup.py` | `.nup` build ID reader |
| `recompdeck/__main__.py` | CLI for backend debugging outside Decky |
| `tests/` | `unittest` suite with synthetic fixtures and a local HTTP server |
| `scripts/package_plugin.py` | Builds the Decky-installable ZIP |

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
7. If the profile needs setup, `run_prepare` runs the release's program with
   controlled arguments/environment, progress parsing, `done` checks and process
   group cancellation. `prepare.options` and input matches are persisted as
   `prepare_opts` and `setup_inputs`.
8. If requested (the normal QAM install flow), `recompdeck/steam.py` discovers the
   RecompLauncher command, updates each signed-in Steam account's binary
   `shortcuts.vdf` atomically with a `--play <id>` shortcut, keeps a backup, and
   restarts Steam so the non-Steam entry is loaded. Existing shortcuts are
   preserved and an existing RecompDeck entry for the same recomp is replaced in
   place.
9. `recompdeck/launcher.py` checks installation and onboarding. If RecompLauncher
   is missing, its official Linux build metadata is read from
   `https://recomplauncher.com/launcher/version.json`, the AppImage is downloaded
   to `~/Applications/RecompLauncher.AppImage`, verified against the feed's
   SHA-256 and made executable. Onboarding remains a UI step in RecompLauncher;
   the snapshot reports `installed`, `onboarded` (`settings.setup_done`) and
   `ready`, and the QAM blocks the normal tabs until both are true.
10. Snapshots list installed recomps with `in_steam`, detected from `--play`
    launch options and RecompLauncher launch scripts in existing shortcuts. Delete
    jobs move the install folder into the library's `.backups` tree, remove it
    from `library.json` after an atomic backup, delete only release files listed
    in the entry while keeping user files, and remove matching Steam shortcuts
    (restarting Steam when one was removed).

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

`SettingsStore` keeps `romm_url`, `romm_allow_insecure_ssl` and
`romm_download_dir` public in snapshots, while `romm_api_token`,
`romm_api_token_origin` and user/version metadata stay private in owner-only
`settings.json`. Signing out or changing the server origin clears the token and
the cached library; a changed token also drops the previous cache.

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
writes to a `.recompdeck-part` file, verifies expected size and available hashes,
and renames atomically into place; it reuses an already matching file and
refuses to overwrite a different one. The existing serial `JobManager` reports
the `download` phase and cancellation; downloaded file paths replace virtual
paths before the existing validation and setup steps.

### Frontend

The QAM is a small React/TypeScript screen using `@decky/api` callables and
`@decky/ui` components. It polls `get_snapshot` and keeps Updates, Install and
Settings in a compact tab bar. The native Decky QAM content area is narrow (about
300 CSS px), so tabs, rows and option controls use compact layouts. The root
`Focusable` handles `BUMPER_LEFT`/`BUMPER_RIGHT` (`LB`/`RB` or `L1`/`R1`) to switch
tabs and moves Steam's virtual focus to the new active tab through `navRef`.
The controller prompts sit immediately to the left and right of the tab grid and
read the active controller type from Steam's `SteamUIStore`/`ControllerStore`;
they render Steam Input glyphs from `/steaminputglyphs/`, with text fallbacks
when no controller or glyph asset is available.
Custom Focusables use `.recompdeck-focus-ring` / `.recompdeck-row-focus` for a
bright blue focus ring and background highlight; destructive buttons use
`.recompdeck-danger-focus` and a red style. When RecompLauncher is missing or
`setup_done` is false, the QAM renders the setup panel instead of the tabs.

The Install tab follows patterns from MAKO and DeckyHub: a search field, compact
rows that expand for details, platform badges, and progressive **Show more**
batches instead of rendering every candidate card at once. Selecting **Install &
add to Steam** opens a Steam `ConfirmModal` that clearly explains the Steam
restart before any job starts; when a RomM ROM is selected it also notes that
the ROM file will be downloaded from RomM first. Release-note previews strip
Markdown markers to keep the QAM compact. The Settings tab includes the RomM URL,
SSL and download-folder fields plus password, API-token and pairing-code sign-in
actions; password and token fields use masked text inputs and are cleared after
submission.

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
- `tests/test_disc_extract.py` covers XDVDFS and builds a synthetic ISO9660 image
  for real `7z` extraction when `7z` is installed;
- `tests/test_plugin.py` covers the Decky callables, `prepare_opts` forwarding,
  Steam actions and RomM auth forwarding;
- `tests/test_romm.py` and `tests/fake_romm.py` cover URL/origin security,
  redirect refusal, token/pairing/password auth, version gate, pagination,
  mapping, cache/offline fallback, safe downloads (hash/size/cancel/conflict),
  token clearing, local preference and end-to-end RomM install through a
  synthetic RomM HTTP server;
- `tests/test_steam.py` covers binary VDF parsing/writing, preserving existing
  shortcuts, launch-script detection, shortcut removal, multi-account updates,
  invalid-file refusal, launcher discovery and Steam restart sequencing with
  mocked process calls;
- `tests/test_launcher.py` covers official AppImage feed validation, checksummed
  download/install and opening RecompLauncher;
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
