# Changelog

## v0.9.5 — Build updated recomps from RecompDeck by default

- Mark RecompDeck-managed recomps as **Build Again After Updates** by default in
  RecompLauncher's `library.json`, including the global default and removal from
  the global skip list, so RecompLauncher no longer asks that question.
- Watch for installed recomps left waiting for a rebuild after an update or
  interrupted build and rebuild them from RecompDeck automatically when
  RecompLauncher is closed, using the stored inputs and setup options.
- Keep RecompDeck's own update flow building immediately after it installs new
  release files, with build preferences preserved on every library write.

## v0.9.4 — Always show finished-job notifications

- Show finished-job Steam toasts for installs, updates, rebuilds and downloads
  even while the Quick Access Menu is open.
- Keep finished-job notifications consumed once, so a completion toast is never
  silently lost when the menu is visible.

## v0.9.3 — Close RecompLauncher and return after setup

- Watch RecompLauncher's onboarding in the background in Game Mode and detect
  `settings.setup_done` as soon as the user finishes its welcome wizard.
- Close the Steam-launched RecompLauncher setup window automatically once setup
  completes and reopen the Decky Quick Access Menu so the RecompDeck wizard can
  continue without leaving Game Mode.
- Stop watching when the user closes RecompLauncher early or after a timeout.

## v0.9.2 — Use RecompLauncher's own setup window only

- Remove **Finish setup in Game Mode** / **Finish setup with defaults** and the
  default `~/Games/Recomp Library` onboarding path; RecompDeck no longer creates
  default RecompLauncher library folders.
- Keep RecompLauncher setup on its own welcome screens so users choose folders
  and settings themselves, including in Steam Game Mode through the existing
  RecompLauncher Steam shortcut.

## v0.9.1 — Open RecompLauncher through Steam in Game Mode

- In Steam Game Mode, opening RecompLauncher now adds or reuses a RecompLauncher
  non-Steam shortcut in Steam and launches it through Steam, so gamescope shows
  and focuses the first-run setup window above Steam instead of leaving a direct
  launch behind it. The shortcut opens Big Picture after setup.
- Signal only the RecompLauncher process when closing a Steam-launched onboarding
  window, not Steam's reaper process group.
- Keep **Finish setup in Game Mode** available for setup without a window.

## v0.9.0 — Finish RecompLauncher setup in Game Mode

- Add **Finish setup in Game Mode** (and **Finish setup with defaults** outside
  Game Mode) to the setup wizard and Settings → RecompLauncher. It creates
  RecompLauncher's default library folder and onboarding state so fresh installs
  can continue in Game Mode without its welcome window or Desktop Mode, while
  preserving existing library data and settings.
- Keep **Open RecompLauncher setup window** available for custom onboarding.
- Ignore stale `gamescope-*` sockets when detecting Game Mode.

## v0.8.2 — Pause notifications while a recomp is running

- Hold background update, job and Save Sync notifications while a RecompLauncher game is running, then deliver them on the next poll after it exits.

## v0.8.1 — Include Notifications UI and toast polling in the build

- Include the Notifications settings section and frontend toast polling that
  were accidentally left out of the v0.8.0 source commit, while keeping the
  backend notification logic, clean ROM titles and deduplication unchanged.

## v0.8.0 — Cleaner ROM titles and Steam notifications

- Hide common ROM filename tags such as `(U)`, `(USA)`, `(V1.1)`, `(Rev 1)` and
  `[!]` from displayed game titles in Install and Emulated games while keeping
  the original filename in the detail line and on disk.
- Add Decky/Steam toast notifications with background polling and persisted
  deduplication: one batched notice for new recomp updates, finished or failed
  jobs while the menu is closed, and Save Sync failures that reset after a
  successful sync.
- Add **Settings → Notifications** toggles for recomp updates, finished jobs and
  Save Sync problems, enabled by default.

## v0.7.11 — Move Delete into the installed recomp kebab menu

- Move **Delete** into the installed recomp kebab menu as the separated red last
  item, keeping the existing confirmation dialog and uninstall behavior. Cards
  now only show **In Steam** / **Add to Steam** directly; all secondary and
  destructive actions live behind the vertical three-dot button.

## v0.7.10 — Add kebab actions menu and manual game rebuild

- Add a vertical three-dot (kebab) actions menu to installed recomp cards and
  move secondary actions into it: **Update Steam shortcut**, **Add missing
  shortcuts** (multi-game packs) and **Rebuild game**. The cards keep only
  **In Steam** / **Add to Steam** and **Delete** as direct actions.
- Add **Rebuild game**: reruns the local setup/build for an installed recomp
  with its stored inputs and options, without downloading the release again.
  It asks for confirmation, runs as a cancellable Activity job with progress and
  logs, keeps saves/user files, and updates `set_up`/`build_cut`. Failed rebuilds
  clear `set_up` and mark the game for a rebuild on next launch.

## v0.7.9 — Prevent stale "Setup unfinished" warnings after updates

- Stop writing the transient `build_cut` warning before setup starts. It is now
  only saved when setup actually fails or is cancelled, so a successful update
  never briefly or persistently shows "Setup unfinished · RecompLauncher will
  rebuild on launch."
- Hide a leftover `build_cut` flag in the Installed recomps snapshot when
  `set_up` already matches the installed tag, cleaning up stale warnings from
  earlier versions after setup or a RecompLauncher rebuild completed.

## v0.7.8 — Turn year-old recomp labels red

- Show the last-update warning in amber from one month and in red once a recomp
  has not released for twelve months (`Last update 1 year ago`), making very old
  projects easier to distinguish from merely quiet ones.

## v0.7.7 — Cleaner install rows and earlier update-age warning

- Remove RetroDECK emulator availability pills from collapsed Install rows.
  Missing emulator or RetroDECK setup details appear only inside the expanded
  RetroDECK emulation section when emulation options are enabled, while ready
  emulation still shows its green status there.
- Warn about older recomp releases from one month instead of twelve months:
  under 30 days stays `Updated X days ago`; 30 days or more turns into the
  amber `Last update X month(s) ago` / `Last update X year(s) ago` label.

## v0.7.6 — Show last update and use recommended recomp sorting

- Show the latest release age on downloadable recomp options in the existing
  stats line (`Updated 4 days ago`), with a soft warning (`Last update 1 year
  ago`) once a project has not released for 12 months. Missing or invalid dates
  are omitted.
- Sort recomp options per game in a recommended order: Easy Install/supported
  first, then supported, higher playability score, more downloads, most recent
  update and name. Popularity stays above recency, while the update label still
  makes quiet or potentially stale projects visible.

## v0.7.5 — Fix unrelated recomp options, show Longshot and download speed

- Merge RecompLauncher's versioned `apps_min` catalog entries (while skipping
  removed and Android-only chunks), so newer Forgejo-based recomps such as
  Longshot for the Ocarina of Time Switch 2 remake appear and resolve releases.
- Fix multi-game pack matching so shared-input packs only attach games whose
  title actually matches a ROM. Unrelated Polygonizer, reModel, ZX Recomp and
  Country-Box options no longer appear under Golden Sun, CIMA: The Enemy,
  Dragon Ball Z: Attack of the Saiyans, Baten Kaitos and similar games.
- Tighten pack title matching so `Golden Sun` cannot claim `The Lost Age`, and
  ignore a RomM filename that contradicts its title so a mislabelled track does
  not attach one game's recomp to another game.
- Show download speed and transferred/total size in the Active job status line
  using a calm 2-second average. When the download completes the speed is
  removed, leaving only readable stage names and progress; setup messages such
  as the current build label remain visible without duplicating the stage.

## v0.7.4 — Support RecompLauncher Easy Install profiles and RomM archives

- Support required `prepare.options` (including defaults, license acceptance,
  OS/GPU filters and option arguments) instead of marking those recomps
  Unsupported. Required options are marked in the QAM and must be enabled before
  installation; Aionious Native, Forza Horizon Re:Imagined and other Easy
  Install recomps now show as Easy Install.
- Support `into`/`name` input placement before setup and play, legacy
  `game.update` inputs, old per-game `switch.prod-keys`/`switch.title-keys`
  shared fields and the shared Wii U common key (validated and imported into
  RecompLauncher's `shared-keys` store). Unknown `games` input references in
  catalog metadata no longer block profiles.
- Verify RomM zip downloads against RomM's per-member `archive_members` hashes
  when RomM stores a composite archive hash, fixing the GSRecomp SHA-1 mismatch
  for zipped ROMs; existing verified downloads are still reused safely.

## v0.7.3 — Make RecompLauncher first-time setup open in Game Mode

- Fix opening RecompLauncher from Decky in Steam Game Mode before onboarding:
  detect gamescope/Game Mode, read SteamOS's `gamescope-environment` display/auth
  values, launch the first-run window through XWayland with WebKit's safe
  renderer, sanitize Decky runtime library variables, and raise the
  RecompLauncher window over Steam with `xdotool` (or `wmctrl` as fallback).
- Once RecompLauncher onboarding is complete, opening it in Game Mode now passes
  `--bigpicture` so it opens fullscreen for the Deck.
- Add a fallback note in the setup wizard and Settings explaining how to finish
  the one-time setup in Desktop Mode if a Game Mode session still hides the
  window.

## v0.7.2 — Compact Install filter checkboxes

- Replace the four full-width Install filter toggles with a compact 2×2 grid of
  checkbox tiles for Easy Install recomps, Non-Easy recomps, Emulated games and
  Show all. Category counts and the total hidden count remain visible, while the
  list gains roughly 200 pixels of vertical space.
- Keep controller focus rings, aria-checked state and click/activate behavior
  on the compact filter tiles.
- Refresh the Install screenshots and documentation wording for the compact
  filter layout.

## v0.7.1 — Keep multi-ROM single games to one Steam entry

- Fix GSRecomp's built-in compatibility profile: model it as one game with two
  required ROM inputs (The Broken Seal and The Lost Age), not as two separate
  `games`. Installation now creates one library entry and one Steam shortcut
  (`--play gsrecomp`).
- Add title-aware matching for named game inputs with the same file format so
  Golden Sun (The Broken Seal) and The Lost Age are placed into the correct
  destinations even when several `.gba`/`.zip` files are present.
- Add regression tests proving multi-disc single games such as Lost Odyssey
  install as one game with one shortcut, while only explicit RecompLauncher
  `games` packs create per-game shortcuts.
- Update documentation to explain the difference between multi-ROM single games
  and multi-game packs.

## v0.7.0 — Multi-game recomps and GSRecomp support

- Add full multi-game pack support using RecompLauncher's `games` list: parse
  and validate per-game inputs, arguments, saves, setup state and full IDs
  (`<recomp>--<game>`), merge catalog `games`, match each pack game to its own
  ROM, and show the game name in the Install tab.
- Install one game of a pack first and add another game later to the same
  installed release without downloading it again; add per-game Steam shortcuts,
  refresh missing shortcuts, include pack games in Installed recomps, remove all
  pack shortcuts on delete, and update/rebuild every configured game's setup.
- Support per-game save locations in Recomp saves and RomM snapshots, and
  support manifest `destination` input placement (including safely unpacking the
  single matching ROM from a `.zip`).
- Add a built-in compatibility profile for GSRecomp (Golden Sun: The Broken Seal
  and The Lost Age) so both GBA ROMs (or single-ROM `.zip` files) are recognised
  as Easy Install, copied into the release's `ROMs/` folder, saved in `Saves/`
  and tracked as separate library games and Steam shortcuts.
- Update documentation, tests and release metadata for multi-game profiles and
  GSRecomp.

## v0.6.6 — Harden Dusklight / Twilight Princess profile discovery

- Ignore empty or unusable `launcher` / `launcher_for.linux` objects when
  selecting a catalog profile, so `ours.profile` is still used and Dusklight
  (The Legend of Zelda: Twilight Princess) appears as Easy Install instead of
  being hidden.
- Treat `ours.profile` as the fallback for all catalog entries whose primary
  launcher fields are missing or empty.

## v0.6.5 — Show all recomp options, checkbox filters and community stats

- Fix hidden recomp options: read RecompLauncher profiles from `ours.profile`
  when `launcher` is absent, so Dusklight and similar recomps are recognised as
  Easy Install; match ROM titles that omit a leading possessive/brand (for
  example `Disney's Aladdin` with `Aladdin (U) [!].smc`), recovering Aladdin
  (AgrabahPort) from local scans.
- Load 100 games per Install page (backend cap 200) so options like Vagrant
  Story are visible without searching; `Show more` continues for huge lists.
- Replace the Install filter modes with checkboxes: **Easy Install recomps**
  (on by default), **Non-Easy recomps**, **Emulated games** and **Show all**.
  Each option shows how many games it hides and a total hidden count is shown.
- Show community stats on recomp options and details: download count and the
  RecompLauncher playability score with its number of ratings.
- Fix RomM `.zip` downloads when RomM reports the checksum of the ROM inside
  the archive (for example CIMA: The Enemy). RecompDeck verifies the inner ROM
  entry safely and reuses an existing matching zip; mismatches are still
  rejected.

## v0.6.4 — Free downloaded ROMs on removal and add cleanup leftovers

- Removing an emulated game now deletes its RomM-downloaded ROM file when no
  other installed game uses it and the path is not whitelisted. Local ROMs are
  kept.
- Recomp installs remember which inputs came from RomM; deleting the recomp
  removes those downloaded ROM files too. Existing tracked downloads are
  recognized through a small owner-only download registry.
- Add **Settings → Advanced & library → Cleanup leftovers**: scans uninstall
  backup folders and unused tracked RomM downloads, shows what will be removed
  and how much space it frees, and can remove all non-protected leftovers in one
  go.
- Add a cleanup whitelist (file/folder paths, wildcards supported). Whitelisted
  paths are protected from both cleanup and automatic ROM removal.
- Avoid duplicate Steam shortcut names when the recomp name equals or already
  contains the original game, for example `Super Metroid Rebirth` instead of
  `Super Metroid (Super Metroid Rebirth)`.
- Replace the Install tab toggle with three top filters: **Easy Install**
  (default), **Recomps** and **Emulated games**. Each filter shows how many
  games are shown and hidden; Easy Install hides manual/non-easy recomp-only
  games and Emulated games shows only RetroDECK-playable games.

## v0.6.3 — ROM dump validation, reliable Steam restarts and emulated games list

- Validate ROM files against the `dumps` metadata in recomp profiles
  (CRC32, size and optional hashes) before installing. Wrong-region or wrong
  dumps such as a European Aladdin ROM for AgrabahPort are rejected with a
  clear "not a supported ROM dump" message; the correct match is selected
  automatically when available. Headerless and headered SNES/NES copies of a
  known dump are accepted.
- Block mismatching RomM selections from cached RomM hashes before download
  and verify the downloaded file before installation. Existing installed
  recomps with a wrong dump show a warning in Installed recomps.
- Rework Steam restart detection to track the Steam processes that existed
  before shutdown, tolerate slow shutdowns, and detect a Steam instance that
  was already restarted. Restart failures no longer claim the shortcut was
  not added, activity errors are shown once, and the restart job is labelled
  correctly.
- Add a separate **Emulated games** section to the Updates tab with platform,
  source, Steam status and **Remove emulated game** action, clearly separated
  from **Installed recomps**. Settings → RetroDECK reuses the same list.
- Show active install/update jobs at the top of the page while running; finished
  failures remain in the bottom Activity section with **Clear finished**.

## v0.6.2 — Steam shortcut names and artwork for recomps

- Name RecompLauncher Steam shortcuts with the original game plus the recomp,
  for example **The Legend of Zelda: Twilight Princess (Dusklight)**, instead of
  only the recomp name.
- Download catalog artwork (portrait cover, landscape grid, hero, logo and
  icon) into a persistent plugin cache and copy it to each Steam account's
  `config/grid` files (`<appid>p`, `<appid>`, `_hero`, `_logo`, `_icon`) and the
  shortcut `icon` field, avoiding a black non-Steam tile.
- Add an **Update shortcut** action next to **In Steam** so existing shortcuts
  can be migrated to the new name and artwork.
- After installing, deleting or changing a Steam shortcut, show a **Restart
  Steam now** / **Later** prompt instead of restarting Steam automatically, so
  the user decides when Steam restarts.
- Move **Activity** to the bottom of the page and add **Clear finished** to
  remove completed/error entries while active jobs continue.
- Refresh recomp candidates and install groups immediately after installing
  or deleting, so removed recomps can be installed again without a manual
  refresh.

## v0.6.1 — Detect Gear Lever RecompLauncher installs

- Detect RecompLauncher AppImages managed by Gear Lever in its default
  `~/AppImages` folder, including lower-case or versioned filenames.
- Discover integrated AppImages in a custom Gear Lever folder by reading user
  desktop entries (`~/.local/share/applications` or `$XDG_DATA_HOME/applications`)
  and resolving their `Exec`/`TryExec` paths; `X-AppImage-Name`/desktop names
  also recognise renamed appimages.
- Keep manual overrides, running-process detection, Flatpak and existing
  `~/Applications` installs working; stale or unrelated desktop entries are
  ignored.

## v0.6.0 — Recomp save sync with RomM

- Add RecompLauncher-compatible save snapshots for installed recomps: resolve save
  places from the release manifest, catalog, player folders and Own-setup
  override; use portable `rlsave.json` zip snapshots with per-file SHA-256 and a
  set hash; filter game files, caches, mods, logs, archives, symlinks and unsafe
  paths; enforce size limits.
- Add **Settings → Save Sync → Recomps** with an auto-sync toggle (default on),
  per-recomp save status, **Saves** modal, manual snapshot upload and
  backup-first restore with size/MD5/SHA-256 validation. Unknown save locations,
  Proton/Windows recomps and multi-game per-game saves show clear unsupported
  states.
- Add a background watcher in the plugin service: detects RecompLauncher
  `playing/` markers, briefly pauses the newly started game process group to
  download a newer RomM snapshot before the game reads saves, and automatically
  uploads a snapshot as soon as the game closes. Includes stale-marker handling,
  pending/retry backoff, last-hash deduplication and restart recovery.
- Store recomp snapshots in a separate RomM emulator/slot namespace and filter
  them out of RetroDECK save lists and restores. Add plugin callables
  `get_recomp_saves`, `start_recomp_save_upload`, `start_recomp_save_download`.
- Add tests for save resolution, snapshot create/validate/restore, unsafe paths,
  auto upload after exit, pre-start download pause/resume, deduplication and
  RomM namespace separation; update documentation and screenshots.

## v0.5.4 — Consistent, shorter copy across the plugin

- Shorten and align user-facing text across the Updates, Install and Settings
  screens, modals and confirmations. Empty-source, empty-list, RomM, Save Sync,
  firmware and RecompLauncher messages are more concise; status wording uses
  **Connected** while buttons keep **Sign in**.
- Mark the RetroDECK emulation box in the Install tab as **fallback**
  (“Optional fallback when no recomp is available”).
- Keep the wizard RecompLauncher step and Finish summary unchanged; add
  consistent paragraph/row spacing in the updated screens.

## v0.5.3 — Compact Advanced & library settings

- Trim Settings → Advanced & library to the essential rows: Refresh everything,
  Rescan ROM folders, the local ROMs folder with Add/Open actions, optional
  extra folder rows, the library path and Restart setup wizard. Remove the
  explanatory paragraphs, the duplicate download-destination text, the raw
  source/catalog/ROM-source diagnostics and the closing help paragraph.
- Keep consistent spacing between the remaining paragraphs and rows.

## v0.5.2 — Leaner setup wizard and local ROM folder shortcuts

- Shorten the wizard Welcome step to a brief purpose statement: recomp installs
  are the focus, RetroDECK emulation is an optional fallback when a game has no
  recomp, and RomM is optional. Remove the feature list and status block.
- Fix the wizard and job progress bars by passing percentages instead of
  fractions, add spacing between the progress bar, Back button and paragraphs,
  remove **Skip for now** from optional steps, drop the Local ROMs card from the
  Finish summary, and shorten the connected RomM step to a connected/ROMs/
  platforms summary.
- Simplify RecompLauncher install/setup copy and automatically close
  RecompLauncher when its welcome setup finishes after opening it from
  RecompDeck.
- Add **Open local ROMs folder** next to **Connect RomM** in the Install tab and
  in Settings → Advanced & library. Remove the separate Settings **ROM folders**
  section; optional local folder management, primary selection, opening the
  folder and the download destination now live in **Advanced & library**.

## v0.5.1 — Documentation cleanup

- Remove Tender-style wording from the README, user guide, development notes
  and historical changelog; keep the Tender / RomM-Tender credit in
  **Credits and license**.
- Remove the **Privacy and safety** section from the README and user guide. The
  security policy and the "What RecompDeck writes" details remain available.

## v0.5.0 — First-run setup wizard and local ES-DE ROM library

- Add a five-step first-run setup wizard (Welcome, RecompLauncher, RetroDECK,
  RomM, Finish) with a progress bar, Back/Next, honest optional **Skip for now**
  actions on RetroDECK/RomM, inline errors, active job progress/cancel and
  resumable step state. The wizard itself cannot be skipped; RecompLauncher is
  required and cannot be skipped, and the normal tabs stay locked until the
  wizard is finished. Settings → Advanced can restart the wizard.
- Use the RecompLauncher ROM folder automatically as the local ROM source next
  to optional RomM; no separate local-folders wizard step is needed. Local
  folders use the ES-DE per-system layout (system names, relative folders and
  extensions come from RetroDECK's ES-DE declarations when available, with a
  built-in ES-DE-compatible fallback). Existing other layouts are scanned with
  extension fallback. Extra local folders can be added in Settings (optional);
  network shares are skipped with a warning and the first extra folder becomes
  the primary download destination.
- Add Settings → ROM folders with add/create validation modal, remove, make
  primary and rescan. RecompLauncher's own ROM folders and `library.json` stay a
  local source too. Snapshot exposes local ROM status, scan stats and warnings.
- Unify `build_install_games` across local and RomM entries: group by system and
  title, prefer local matches, keep both source labels, match recomp candidates
  by local paths or RomM ids, preserve Easy Install/Manual/Unsupported labels,
  emulator availability and installer filters. The Install tab now works with
  local ROMs alone, RomM alone, or both, with source badges and empty-source
  actions.
- Save RomM recomp downloads into the ES-DE system subfolder of the local ROM
  library (primary extra folder in Settings, otherwise the RecompLauncher ROM
  folder, or `romm_download_dir` override), reusing an existing system folder
  alias such as `switch-2`; rescan afterwards so the download is a local ROM.
  RetroDECK emulation downloads still target RetroDECK's ES-DE folder.
- Add backend callables `check_setup` and `check_rom_dir`; Settings/folder edits
  rebuild matching state without a full network refresh. Preserve existing
  installations during migration while fresh installs always show the wizard.
- Add tests for local layout scanning, folder validation/creation, local/RomM
  mixed grouping, download destinations, settings migration and plugin
  forwarding; update documentation and UX research notes.

## v0.4.1 — Open RecompLauncher and RetroDECK from Decky

- Pass the active desktop or Steam Game Mode session environment (`DISPLAY`,
  `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR`, `D-Bus`, `XAUTHORITY`) when RecompDeck
  opens RecompLauncher or RetroDECK. Decky's service environment lacks these,
  which made RecompLauncher fail at GTK start-up and exit immediately.
- Report an immediate launch failure (non-zero exit within the start window)
  instead of returning success when RecompLauncher or RetroDECK closes right
  after starting.
- Cover the session environment merge and immediate-failure reporting with tests.

## v0.4.0 — Three-tab redesign, RomM game installs and sectioned Settings

- Redesign the QAM to three tabs: **Updates**, **Install** and **Settings**. The
  Updates tab is unchanged; the separate Emulation tab is gone.
- Make **Install** a RomM-driven game list. Games from RomM are grouped and shown
  with their original platform label; installed recomps and existing
  RecompDeck/Tender Steam shortcuts are hidden. Expand a game to choose between a
  native **Recomp** and **RetroDECK emulation**.
- Label every recomp option **Easy Install**, **Manual** or **Unsupported**, keep
  the **Show non-Easy recomps** filter (with a hidden-count hint), and show a
  clear **Emulator not installed** (or unsupported file type) label instead of
  offering RetroDECK emulation when that system has no installed emulator.
- Derive emulator availability from ES-DE's `es_systems.xml` commands,
  `es_find_rules.xml`, bundled RetroDECK components, component symlinks and
  installed RetroDECK cores/emulators. Reject RetroDECK emulation in the backend
  when the emulator for that system is not installed.
- Add RetroDECK installation from Flathub (`flatpak install --user`) with the
  same setup flow as RecompLauncher: detect installed vs ready, install or open
  RetroDECK to finish its first-run setup, with a Discover/Bazaar fallback hint.
  The setup panel now shows both RecompLauncher and RetroDECK cards.
- Redesign **Settings** with a section overview (RomM connection, Save Sync,
  Firmware & BIOS, RetroDECK, RecompLauncher, Advanced & library) with
  drill-down sections and edit modals instead of one long scrolling list.
  RomM sign-in is a modal with pairing-code, password and API-token modes and
  inline validation; URL, download folder and data folder use edit modals.
  Save Sync manages saves per installed RetroDECK shortcut in a modal, and
  RetroDECK settings include install/open/check and shortcut removal.

## v0.3.0 — RomM, RetroDECK emulation, saves and firmware

- Add optional RomM connection in Settings: server URL, optional insecure SSL for
  trusted self-signed servers, API-token/password/pairing sign-in and sign-out.
  Tokens are stored owner-only, bound to the server origin and never shown in
  snapshots or logs.
- Match RomM ROMs alongside local RecompLauncher ROMs in the Install tab, marking
  RomM matches and preferring local files when both exist.
- Download the selected single-file ROM from RomM during install into the first
  RecompLauncher ROM folder or a configured download folder, with progress,
  cancellation, size/hash verification, temporary partial files and existing-file
  conflict protection.
- Cache the RomM library briefly with read-only offline fallback when the server
  becomes unreachable.
- Detect RetroDECK and parse its `retrodeck.json`, ES-DE settings and ES-DE
  systems list read-only. Use RetroDECK system folders for local ROM discovery
  and downloads.
- Add an **Emulation** tab that lists local, RetroDECK and RomM games, offers a
  Recomp choice when one exists and still works when no recomp exists or
  RecompLauncher is not onboarded. Add or remove RecompDeck-owned RetroDECK
  Steam shortcuts through safe launcher wrappers, download RomM ROMs into ES-DE
  system folders, and skip games already covered by a Tender shortcut.
- Add manual, backup-first RomM saves for RetroDECK games: upload a local save as
  a new RomM backup version, or download a server save with size/MD5 checks,
  backup of a different local file, and atomic replacement. Add an opt-in
  automatic download of the newest RomM save when adding a RetroDECK shortcut
  only if no local save exists.
- Add RomM firmware/BIOS listing and checksum-verified downloads into RetroDECK's
  BIOS folder with backups of replaced files. Discover key files in RetroDECK's
  BIOS folder for recomp profiles, and support RomM DLC, update and single-file
  multi-disc matches. Native recomp saves stay managed by RecompLauncher and are
  not synced.

## v0.2.0 — Easy Setup, Steam tracking and RecompLauncher onboarding

- Show only **Easy Setup** recomps in the Install list by default; reveal
  manual-setup and unsupported recomps behind **Show all recomps**.
- Move the Steam Input controller glyphs to the left and right of the tab bar
  so the active controller's shoulder prompts sit beside the tabs.
- Add a clear blue controller focus ring to custom rows and buttons, including
  the Install list and installed-recomp actions.
- Fix D-pad navigation across the plugin: up/down follows vertical rows,
  options and expanded details, left/right moves between paired actions such as
  **Add to Steam** and **Delete**, and confirm dialogs move between **Cancel**
  and the action button.
- Keep update cards compact by collapsing long release notes behind a
  **Release notes** button.
- Track whether an installed recomp already has a Steam shortcut and show
  **In Steam** instead of **Add to Steam**.
- Add a red **Delete** action for installed recomps with an **Are you sure?**
  confirmation; user files inside the install folder are kept under `.backups`.
- Check whether RecompLauncher is installed and has finished its one-time
  onboarding. The plugin can download and verify the official Linux AppImage
  into `~/Applications`, then waits until `setup_done` is true.
- Declare the GitHub repository in `package.json` and prepare release metadata
  for DeckyHub submission, including tag/version checks.

## v0.1.2 — Initial public release

- Reorganize the QAM into compact **Updates**, **Install** and **Settings** tabs.
- Switch tabs with **LB/RB** (**L1/R1** on PlayStation) and show the active
  controller's Steam Input glyphs as a hint.
- Replace the long install card list with a searchable, batched list of compact
  expandable rows; details, ROM switching and `prepare.options` open on demand.
- Confirm every install with a clear warning that Steam will restart to add the
  recomp to the **Non-Steam Games** tab; add the Steam shortcut automatically
  after a successful install.
- Add an **Add to Steam** action with the same confirmation for already installed
  recomps.
- Check installed Linux x64 recomps for updates and install them from Decky
  Loader's Quick Access Menu.
- Install new recomps from RecompLauncher's ROM scan with multi-input profile
  support: multiple discs, updates/DLC, keys, `requires`, and extra files.
- Show `prepare.options` as toggles with notes and license information, and
  persist `prepare_opts` in `library.json`.
- Extract XDVDFS and ISO9660 disc images before setup.
- Verify SHA-256 checksums, validate archives and symlinks, and replace files
  atomically with rollback and cancellation.
- Support native Steam Big Picture / GamePad QAM, with an English interface and
  documentation.
