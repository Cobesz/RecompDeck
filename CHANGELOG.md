# Changelog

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
