# User guide

RecompDeck brings RecompLauncher updates, local and RomM game installs, and
optional RetroDECK emulation into Decky Loader's Quick Access Menu. It has a
first-run setup wizard and three tabs — **Updates**, **Install** and
**Settings** — with controller-friendly navigation. RecompLauncher is required
and its ROM folder is used automatically as the local ROM library; RomM and
RetroDECK are optional. See the
[README install section](../README.md#install) for ZIP installation.

## Install

Download the plugin ZIP under **Assets** from the
[latest release](https://github.com/Cobesz/RecompDeck/releases/latest).
Choose the plugin ZIP, not **Source code (zip)**, and keep it unextracted. In Decky
settings, enable **General → Developer mode**, open **Developer**, then select
**Browse** beside **Install Plugin from ZIP File** and choose the ZIP. RecompDeck
is not currently listed in the Decky Store.

## Before you start

1. **RecompLauncher is required.** It must be installed and set up once so its
   data folder, `library.json` and library folder exist. If it is missing, the
   setup wizard can download the official Linux AppImage and verify its SHA-256.
   Then choose **Finish setup in Game Mode** to create the default library folder
   and finish onboarding without a separate window, or **Open RecompLauncher
   setup window** to complete its welcome screens yourself. In Game Mode that
   window opens through a RecompLauncher non-Steam shortcut in Steam so it can
   appear above Steam. Installed AppImages are detected in `~/Applications`, Gear
   Lever's `~/AppImages` folder, custom Gear Lever folders via desktop entries,
   PATH and Flatpak installs.
2. **RecompLauncher's ROM folder** becomes your local ROM library automatically;
   using ES-DE system subfolders (for example `snes/`, `psx/`, `switch/`) is
   recommended so downloads, RetroDECK and RecompLauncher stay compatible.
   Optional extra local folders can be added later in Settings → Advanced &
   library. Local ROMs work without RomM and without RetroDECK.
3. Optional: **RetroDECK** installed and opened once so its `retrodeck.json`,
   ES-DE settings and ES-DE systems list exist. If it is missing, the wizard or
   Settings can install it from Flathub, or you can install it from Discover or
   Bazaar. RetroDECK is only needed for emulation.
4. Optional: a **RomM** server (RomM 5.4.1 or newer) reachable from the device,
   with your sign-in details, an API token or a pairing code. RomM adds its game
   library, remote ROM downloads, saves and firmware. The Install tab works with
   local ROMs alone, RomM alone, or both together.
5. Close RecompLauncher before updating, installing or deleting recomps.
   RecompDeck blocks writes while RecompLauncher is running, because
   RecompLauncher could otherwise overwrite `library.json`.
6. Make sure there is enough free space on the drive containing RecompLauncher's
   library folder. RecompDeck downloads and extracts in a temporary folder under
   the library and then replaces files.
7. Sign in to Steam once so its `userdata` folder exists. RecompDeck adds games
   to **Non-Steam Games** and asks afterwards whether to restart Steam now or
   later to load them. Steam restart detection tracks the Steam processes from
   before shutdown, so a slow shutdown or a Steam instance already restarted by
   the session is handled without a false error.

## First-run setup wizard

On a fresh install, and whenever you select **Restart setup wizard** in
Settings → Advanced & library, RecompDeck opens a five-step wizard. It can be
left and resumed; status is re-checked automatically while waiting for an
external app.

1. **Welcome** — briefly explains the purpose: RecompLauncher recomps are the
   focus, RetroDECK emulation is an optional fallback for games without a
   recomp, and RomM is optional. **Get started** begins. The wizard cannot be
   skipped as a whole.
2. **RecompLauncher (required)** — installs RecompLauncher, then offers
   **Finish setup in Game Mode** (or **Finish setup with defaults** outside Game
   Mode) and **Open RecompLauncher setup window**. This step has no skip: the
   normal tabs remain locked until RecompLauncher is ready. **Check again**
   re-detects it. Finishing setup here uses RecompLauncher's defaults: it creates
   `~/Games/Recomp Library`, marks onboarding complete and enables Big Picture in
   Game Mode, so a fresh install needs no Desktop Mode step. Existing settings,
   installed games and unknown `library.json` fields are preserved. You can add
   ROM folders later in the Install tab. **Open RecompLauncher setup window** is
   still available for the full welcome screens. In Game Mode RecompDeck adds or
   reuses a **RecompLauncher** non-Steam shortcut in Steam and launches it through
   Steam, so gamescope shows and focuses the setup window above Steam; after
   setup that shortcut opens Big Picture mode. RecompLauncher closes
   automatically when opened from RecompDeck and its setup is done. The ROM
   folder chosen there is used automatically as the local ROM library.
3. **RetroDECK (optional)** — clearly labelled optional/emulation. Install from
   Flathub or open RetroDECK to finish its first-run setup; **Check again**
   re-detects it. Select **Next** to leave it for later in Settings or per game.
4. **RomM (optional)** — set the server URL and sign in by pairing code,
   password or API token. Select **Next** to leave it for later. Once connected,
   the step shows only the connected state with ROM and platform counts.
5. **Finish** — shows a checklist (RecompLauncher, RetroDECK, RomM) and
   **Finish setup** completes the wizard so it does not return. The normal tabs
   stay hidden until the wizard is finished.

## Screens

### Tabs

The compact tabs at the top switch between **Updates**, **Install** and
**Settings**. Controller shoulder prompts sit on the left and right of the tab
bar and follow the active controller through Steam Input — for example **LB/RB**
on Xbox controllers, **L1/R1** on PlayStation and Steam Deck, or **L/R** on
Switch. Press the shoulder buttons to step through tabs, or focus and select a
tab directly. Custom list rows and buttons show a bright blue focus ring for
controller navigation. The D-pad moves up and down through rows, fields and
expanded options; left and right move between paired actions such as
**Add to Steam** and **Delete**. In confirmation dialogs, left and right switch
between the action button and **Cancel**.

### Updates

The Updates tab checks for new releases and manages installed recomps:

- **Check for updates** fetches the current catalog and release information using
  caching.
- A recomp with a newer Linux x64 release shows the current version, target
  version and download size. Release notes stay collapsed behind a
  **Release notes** button until you open them, so the update card stays compact.
- **Update to ...** downloads the release, verifies its SHA-256 checksum, extracts
  it safely, replaces release files and keeps your own files such as saves,
  settings, mods and `recompdata/`.
- **Installed recomps** lists each installed recomp. The card itself shows only
  **In Steam** when a shortcut already exists, or **Add to Steam** when it does
  not. Actions live behind the kebab (vertical three-dot) button on the card:
  **Update Steam shortcut**, **Add missing shortcuts** for multi-game packs,
  **Rebuild game** for recomps with a local setup/build, and **Delete** as the
  red last item. Shortcut actions ask for confirmation, add or refresh entries
  in Steam's **Non-Steam Games** tab, then ask whether to restart Steam now or
  later. **Rebuild game** asks for confirmation and reruns the existing local
  build with the stored inputs and options, without downloading the release
  again; progress and cancel are available in **Activity**, and saves/user files
  are kept. If the installed recomp's ROM no longer matches the profile's known
  `dumps`, a warning like **not a supported ROM dump** appears on the card.
- Shortcut names combine the original game with the recomp name, for example
  **The Legend of Zelda: Twilight Princess (Dusklight)**. If the recomp name is
  the same or already contains the original title, it is shown once instead of
  duplicating it (for example **Super Metroid Rebirth**). RecompDeck also writes
  the catalog's portrait cover, landscape grid, hero, logo and icon into Steam's
  non-Steam grid folder so the tile shows artwork instead of a black rectangle.
  If artwork cannot be downloaded, the shortcut is still created and the error
  is logged in **Activity**.
- **Delete** is the red destructive item at the bottom of each installed
  recomp's kebab menu. It always asks **Are you sure?** before removing the
  recomp. The installed release files and
  its `library.json` entry are removed; user-created files inside its folder are
  moved to `.backups/<recomp>/uninstall-...` beside the library first. If the
  recomp has a Steam shortcut, that shortcut is removed; afterwards RecompDeck
  asks whether to restart Steam now or later. ROM inputs that RecompDeck
  downloaded from RomM are also deleted when no other installed game uses them
  and they are not whitelisted; local ROMs are kept. Local builds are removed
  from the library while their folder is kept.
- Pinned, local and Proton recomps are not offered for updates.

**Emulated games**

- **Emulated games** is the separate list of RetroDECK emulation shortcuts made
  by RecompDeck. It is distinct from recomps so you can see at a glance what is
  a native recomp and what runs through RetroDECK emulation.
- Each card shows the game name, platform, source (**Local** or **RomM**), Steam
  status and a **RetroDECK emulation** badge.
- **Remove emulated game** asks for confirmation, removes the Steam shortcut,
  RetroDECK launcher script and RecompDeck registry entry, then asks whether to
  restart Steam now or later. It also cleans up entries whose Steam shortcut is
  already missing. For a game added from RomM, the downloaded ROM file is also
  deleted to free space when no other installed game uses it and it is not
  whitelisted; download it again from RomM when needed. Local ROMs are kept.
  Saves stay intact. The same list is available under **Settings → RetroDECK**.

### Install

The Install tab combines **two ROM sources**: your **RecompLauncher ROM folder**
(plus any optional extra local folders) and an optional **RomM** library. Each row is one game with its original platform label and a
source label (**Local**, **RomM**, or both when a game is available from both).
Local matches are preferred by default.

- Without local ROMs and without RomM, the tab shows **Add ROM folder** and
  **Connect RomM**, plus a short explanation. RecompLauncher's ROM folder is used
  automatically; downloads use ES-DE system subfolders.
- With only local ROMs, the tab lists local games and notes that RomM is not
  connected, with **Open local ROMs folder** and **Connect RomM** buttons next
  to each other. Use **Open local ROMs folder** to place ROM files in the
  folder. With only RomM, it lists RomM games. With both, matching local and
  RomM entries are grouped into one row and both sources are labelled.
- Region/revision entries for the same game and platform are grouped into one
  row. Use **Change ROM** inside an expanded game to pick another match.
- Local ROM filename tags such as `(U)`, `(USA)`, `(V1.1)`, `(Rev 1)` and `[!]`
  are hidden from the displayed game title. The original filename stays visible
  in the detail line and on disk.
- Games already installed as a recomp, and games that already have a RecompDeck
  or Tender Steam shortcut, are hidden. The summary shows how many games remain,
  how many local/RomM games there are, and how many installed games are hidden.
- Search by game, platform, file name or recomp name. **Refresh** reloads the
  catalog, local ROM scan, RomM library and RetroDECK status. **Show more** loads
  the list in small batches.
- A compact 2×2 checkbox grid at the top controls which options are shown:
  **Easy Install recomps** (on by default), **Non-Easy recomps** (Manual and
  Unsupported), **Emulated games** (RetroDECK emulation) and **Show all**. Each
  tile shows its category count, and the header shows the total number of games
  hidden by the current filters. Hidden options are also counted on the game
  card. Install loads 100 games per page so all options stay visible;
  **Show more** continues for very large libraries.
- Recomp options and their details show community stats when available: the
  download count, the RecompLauncher playability score with its number of
  ratings, and when the latest release was published (amber from one month
  without an update, red after twelve months). Within a game, options are sorted Easy
  Install/supported first, then playability, downloads, most recent update and
  name.
- RetroDECK emulator availability is shown inside the expanded RetroDECK
  emulation section when **Emulated games** or **Show all** is enabled, keeping
  the collapsed game list focused on recomp information.

Select a game to expand it. The expanded view has two sections:

**Recomp**

- Lists each matching recomp with a clear label: **Easy Install**, **Manual** or
  **Unsupported**. Easy Install recomps can be fully set up from the matched ROM;
  a Manual recomp's own launcher may still ask for files after installing;
  Unsupported recomps show the reason and cannot be installed. A profile with
  `dumps` metadata marks a wrong-region or wrong ROM as **Wrong ROM dump** and
  explains what dump it expects (for example CRC32 and size); the correct
  matching copy is selected automatically when one is available.
- ROM dump checks accept headerless and headered copies of a known dump where
  applicable (for example a 512-byte SNES copier header or a 16-byte NES iNES
  header). Mismatching local files are refused before installation, and RomM
  selections are checked against cached RomM hashes before downloading and
  against the downloaded file afterwards. A newly downloaded wrong ROM is not
  left behind.
- Select a recomp to see its details, author/version, matched inputs and
  `prepare.options` toggles. Required setup options such as a compiler download
  or accepted license are marked and must be enabled before the install button
  unlocks. If several ROM matches exist, use **Change ROM**.
- Missing required inputs are clearly marked. Key files (`prod.keys`,
  `title.keys`, `*.keys`, `*.key`, `keys.txt`) are found automatically in the
  configured RecompLauncher ROM folders and RetroDECK's BIOS folder. The Wii U
  common key is imported into RecompLauncher's shared key store as well.
- **Install recomp & add to Steam** opens a confirmation dialog explaining that
  the recomp will be installed and added to Steam's **Non-Steam Games** tab.
  Choose **Cancel** to stop, or **Install** to continue.
- After installing, RecompDeck writes the non-steam shortcut for each signed-in
  Steam account and asks whether to **Restart Steam now** or **Later**. Choosing
  **Later** leaves the shortcut saved for your next Steam restart. If a restart
  fails, the shortcut is already saved and is read the next time Steam starts;
  the Activity panel reports the error.
- A recomp installed through RecompDeck or RecompLauncher disappears from the
  Install list and appears under **Updates → Installed recomps**.
- Multi-ROM games with several inputs but no RecompLauncher `games` list remain
  one game with one library entry and one Steam shortcut (for example Lost
  Odyssey's four discs). Profiles can use `destination` inputs; RecompDeck
  places the selected file in the install folder and can unpack the single
  matching ROM from a `.zip` into that destination. Profiles using
  `into`/`name` also have their selected files or folders placed inside the
  install folder before setup and play, matching RecompLauncher. GSRecomp has a
  built-in compatibility profile that treats it as one game requiring The Broken
  Seal and The Lost Age ROMs (`.gba` or a `.zip` containing one `.gba`), copying
  them into its `ROMs/` folder and creating one shortcut.
- RecompLauncher `games` packs with several distinct games show one option per
  pack game under the matching ROM row, with the game name on the card. Install
  one game first; each game gets its own parameters, save locations and Steam
  shortcut (`<recomp>--<game>`). After that, another game from the same release
  appears as **Add game & add to Steam** and is added to the existing
  installation without downloading the release again. Updating or removing the
  release applies to all its games.
- When the selected ROM match is from RomM, RecompDeck downloads it first into
  the **ES-DE system subfolder of your local ROM library** (your RecompLauncher
  ROM folder, or the primary extra folder in Settings, or a configured
  ROM-download override), reusing an existing alias folder such as `switch-2`,
  with progress and cancellation in **Activity**. After download the file is
  scanned as a local ROM, so it appears as a local match and does not need to be
  downloaded again. Size and available hashes (SHA-1, MD5 or CRC32) are checked,
  including the ROM inside a `.zip` archive when RomM lists the inner ROM hash
  and RomM `archive_members` hashes for multi-member archive composites; a
  matching existing file is reused, and a different existing file stops the
  install instead of being overwritten. Multi-file RomM entries, folders and
  disc descriptor sets (`.cue`/`.gdi`/`.m3u` that need sibling files) are marked
  as not downloadable yet.
- Profiles with multiple inputs show one line per input: main ROM, extra discs,
  updates/DLC, keys or other files.
- `extract` inputs (XDVDFS/ISO9660) are unpacked before setup into the folder named
  by the manifest's `into` value (or the install folder if none is given). XDVDFS
  is handled by RecompDeck itself; ISO9660 requires `7z`.
- Recomp installs need RecompLauncher to be set up. If it is not, the Recomp
  section says so and links to **Settings → RecompLauncher**.

**RetroDECK emulation (fallback)**

- Shown as an optional fallback when no recomp is available, and offered only
  when RetroDECK is ready and the emulator for that game's system is actually
  installed in RetroDECK. RecompDeck reads ES-DE's `es_systems.xml`
  commands, `es_find_rules.xml`, bundled RetroDECK components and installed
  cores/emulators. If no emulator is installed for that system, or ES-DE does not
  declare it, the expanded RetroDECK emulation section explains that no emulator
  is installed in RetroDECK and there is no **Add to Steam with RetroDECK**
  button; the collapsed game list stays clean. A file type the ES-DE system does
  not accept shows the file-type limitation instead.
- When available, the section shows the selected ROM, RetroDECK system and size.
  If several matches exist, use **Change ROM**.
- **Add to Steam with RetroDECK** asks for confirmation first. RecompDeck then
  creates a small launcher script in its Decky plugin folder that runs
  `flatpak run net.retrodeck.retrodeck -s <system> <rom path>` with fixed,
  safely-quoted arguments, and writes a Steam non-Steam shortcut tagged
  **RecompDeck**. Afterwards RecompDeck asks whether to restart Steam now or
  later to load it. The game disappears from the Install list and is listed under
  **Updates → Emulated games** (and **Settings → RetroDECK**) for removal.
- When the chosen ROM is a RomM match, RecompDeck first downloads that single
  file into the RetroDECK system folder declared by ES-DE (not the general RomM
  download folder), with progress and cancellation in **Activity**. The same
  size/hash checks apply. RetroDECK's ROM folder must already exist; RecompDeck
  creates only the system subfolder inside it.
- If Tender already has a Steam shortcut with the same game name, RecompDeck does
  not add a duplicate. The backend refuses the duplicate with a clear message and
  never edits Tender's shortcut.
- If Steam has no signed-in account or its `userdata` folder is missing, adding a
  shortcut fails with a clear message; your ROM file is still kept.
- If RetroDECK's ROM folder is on a network share (CIFS/SMB, NFS and similar),
  RecompDeck skips walking that share because a large network library would block
  the menu. RomM and RecompLauncher ROM folders still work, and a note appears
  in RetroDECK status.
- RecompDeck reads RetroDECK's `retrodeck.json`, ES-DE `settings/es_settings.xml`
  (`ROMDirectory`), `es_systems.xml` (bundled and `custom_systems`) and
  `es_find_rules.xml` read-only. It never edits those files. Unsupported or
  unsafe system paths are ignored.

### Activity

- While a job is running, **Active job** appears at the top of the page with
  progress bar, phase, log tail and a **Cancel** button. This includes
  RecompLauncher downloads, RetroDECK Flatpak installation, recomp
  installs/updates, Steam actions, emulated game additions/removals, save
  transfers, firmware downloads and deletes.
- During a download the status line shows transferred size and a calm recent
  transfer speed (for example `123.4 / 250.0 MB · 18.6 MB/s`). Once the
  download finishes, the speed disappears and the same line shows only the
  current stage and progress, such as Extracting, Installing or Setting up.
- Finished failures stay in **Activity** at the bottom of the page, with
  **Clear finished** to remove completed, failed and cancelled entries. Active
  jobs remain at the top and continue running.
- **Cancel** stops a download or setup, including processes started by the setup
  step. A cancelled download leaves nothing behind. A cancelled or failed setup
  marks the installation as `build_cut` so RecompLauncher or a later attempt can
  rebuild it. Successful updates do not show that warning, and a stale flag is
  ignored when `set_up` already matches the installed tag.
- Failed entries are shown once and remain visible until cleared.
- With **Notifications** enabled, Steam toasts report newly available recomp
  updates (batched once per new set), finished or failed jobs while the menu is
  closed, and Save Sync failures. Notifications are held while a RecompLauncher
  game is running and delivered after it closes.

### Settings

Settings is a section overview instead of one long scrolling list. Select a
section to open it; use **‹ Settings** at the top of a section to return to the
overview. Edits open in modals, and changes are saved on this device.

The overview rows show live status:

- **RomM connection** — connected account/server or not connected.
- **Save Sync** — auto-download state and the number of RetroDECK shortcuts.
- **Firmware & BIOS** — the RetroDECK BIOS folder.
- **RetroDECK** — Optional: ready with system count, installed but setup
  unfinished, or not installed.
- **RecompLauncher** — required: ready with installed recomp count, installed
  but setup unfinished, or not installed.
- **Notifications** — which notification categories are enabled.
- **Advanced & library** — plugin version and ROM count.

#### RomM connection

- **Status** shows the connected user, RomM server version and offline state, or
  why it is not connected.
- **RomM URL → Edit** opens an edit modal. Enter an `http://` or `https://`
  address such as `http://romm.local:8080`. Leave the path out unless RomM is
  served from a sub-path. Do not put a username or password in the URL. Changing
  the server origin clears the stored sign-in. Saving an invalid URL shows the
  error inline and keeps the modal open.
- **RomM account → Sign in / Sign in again** opens a sign-in modal with three
  modes:
  - **Pairing code**: generate a code in RomM under **Settings → API Tokens →
    Pair** and enter it. Codes are single-use and expire.
  - **Password**: enter your RomM username and password once. RecompDeck uses
    them to create a scoped Client API Token; the password is not stored.
  - **API token**: paste an existing RomM Client API Token, useful for OIDC/SSO
    accounts. It is stored owner-only on this device.
  Errors are shown inline in the modal so you can correct and retry. **Sign out
  of RomM** asks for confirmation and removes the stored token and cached RomM
  library.
- **Allow insecure SSL** appears for `https://` URLs only. Only turn it on for a
  self-signed HTTPS RomM server on a network you trust.
- **ROM download folder → Edit** sets an optional override for RomM ROM
  downloads. Leave empty for automatic: the ES-DE system subfolder inside the
  primary extra local folder, otherwise your RecompLauncher ROM folder, or
  `~/ROMs/<system>/` when none exists.
- The footer shows matched platform/ROM counts and the last check time.
  **Sync RomM library** refreshes the catalog, RomM library, RetroDECK state
  and candidates.

#### Notifications

Three toggles control Steam toast notifications:

- **Recomp updates** — one batched notification per new set of available
  recomp updates; repeated background checks do not repeat the same notice.
- **Finished jobs** — installs, updates, rebuilds and downloads notify when they
  finish or fail while the Quick Access Menu is closed.
- **Save Sync problems** — automatic recomp save upload/download failures are
  reported once per problem and reset after a successful sync.

All categories are on by default and stored locally.

#### Save Sync

This section manages RetroDECK and recomp saves with RomM. RecompLauncher's
own cloud saves remain separate; RecompDeck never modifies RecompLauncher's
account, cloud data or backups.

**RetroDECK shortcuts**

- **Download a RomM save when adding a RetroDECK shortcut** is off by default.
  When on, adding a RetroDECK shortcut for a RomM-matched game downloads the
  newest RomM save first, but *only if no local save exists for that ROM*. If a
  local save exists (or no RomM save exists), nothing is written and the shortcut
  is still added. An automatic download failure is logged and does not block the
  shortcut.
- Each installed RecompDeck RetroDECK shortcut has a **Saves** button that opens
  a save manager modal for that game. It lists local saves in
  `<RetroDECK saves_path>/<es-de system>/` and RomM saves for the matched ROM.
  - **Upload to RomM** sends a local `.srm`, `.sav`, `.rtc`, `.dsv`, `.mpk`,
    `.mcd`, `.psv` or similar save-sidecar file as a *new backup version* in the
    `recompdeck` slot (10-version retention). Identical uploads return the
    existing entry; existing server saves are never overwritten.
  - **Download save** asks for confirmation in the modal, restores the server
    copy as `<ROM name>.<extension>`, verifies size and MD5, writes through a
    temporary file, and first backs up a different existing local save under the
    plugin runtime folder `file-backups/save-backups/`. A matching local save is
    left unchanged; symlinks are refused.
  - Uploads and downloads run as **Activity** jobs and the modal refreshes when
    they finish.
- RecompDeck will not create a missing saves root (for example an unplugged SD
  card), though it creates the system subfolder inside an existing root.

**Recomps**

- **Automatically sync recomp saves with RomM** is on by default. Recomp saves
  use RecompLauncher's save places from the release manifest, the catalog,
  player-picked folders or an Own-setup override.
- **Before play**: when a recomp starts from RecompLauncher, RecompDeck briefly
  pauses the game process, checks for a newer RomM recomp snapshot and restores
  it before the game continues. Existing different local save files are backed
  up first. If the local save has unsynced changes, the automatic download is
  skipped so local progress is never overwritten.
- **After play**: as soon as the game closes, RecompDeck creates a snapshot and
  uploads it to RomM automatically when the save changed. Failed uploads stay
  pending and retry automatically. No manual upload is needed after playing.
- Recomp snapshots are zips in RecompLauncher's `rlsave.json` format with
  per-file SHA-256 checksums, stored in a separate RomM emulator/slot namespace
  so they never mix with RetroDECK saves.
- Each installed recomp has a **Saves** button opening a save manager modal with
  its save locations, local file count/size, sync status, **Upload snapshot now**
  and **Download & restore** for RomM snapshots. Restore asks for confirmation
  and backs up different local files under
  `file-backups/recomp-save-backups/`.
- Save locations that no one declared show a clear message; pick a folder in
  RecompLauncher's Saves tab and refresh. Multi-game recomps include their
  shared save locations and each game's own save locations in the same release
  snapshot. Proton/Windows recomps are not supported yet.
- RecompDeck never deletes extra local save files during a restore and refuses
  uploads/restores while that recomp is running.

#### Firmware & BIOS

Lists firmware/BIOS files RomM exposes on its platform list, with a search field
and **Load firmware from RomM**. Select **Download to BIOS** to fetch one into
RetroDECK's configured BIOS folder (`bios_path`). RecompDeck verifies the file's
RomM checksum (MD5, SHA-1 or CRC32), writes through a temporary file, reuses an
identical existing file and copies a different existing file into
`file-backups/firmware-backups/` before replacing it. A file with no RomM
checksum is refused. RecompDeck does not link files into emulator folders or
change RetroDECK/ES-DE settings; RetroDECK reads its BIOS folder itself.

#### RetroDECK

RetroDECK is optional and only needed for emulation.

- **Status** shows **Ready · N systems**, **Installed · first-run setup not
  finished**, or **Optional · not installed**, plus the ROM, saves and BIOS
  folders when installed.
- When missing, **Install RetroDECK from Flathub** asks for confirmation and
  installs `net.retrodeck.retrodeck` as a per-user Flatpak from Flathub. If
  Flatpak is unavailable, use Discover or Bazaar on Bazzite/SteamOS and select
  **Check again**.
- When installed but not ready, **Open RetroDECK to finish setup** launches it
  through Flatpak. Finish its first-run setup once, then select **Check again**.
  When ready, **Open RetroDECK** launches it.
- **Emulated games** lists the RetroDECK emulation shortcuts added by
  RecompDeck with their platform, source and Steam status, plus **Remove
  emulated game** (the same list as **Updates → Emulated games**). Removal asks
  for confirmation, deletes the Steam shortcut and launcher script, then asks
  whether to restart Steam now or later. Saves stay intact; a ROM downloaded from
  RomM is also deleted when unused and not whitelisted, while local ROMs are
  kept. It only ever removes shortcuts tagged and marked by RecompDeck, never
  Tender's.
- Detection reads `~/.var/app/net.retrodeck.retrodeck/config/retrodeck/retrodeck.json`.
  Missing `es_systems.xml`, invalid `retrodeck.json`, a missing ROM folder (for
  example an unplugged drive) or a missing `flatpak` command are reported here
  and in the setup panel.

#### RecompLauncher

- **Status** shows Ready, Installed with welcome setup unfinished, or Not
  installed. **Application** shows the detected AppImage/executable.
- **Install RecompLauncher** downloads and verifies the official Linux AppImage
  to `~/Applications/RecompLauncher.AppImage`. **Finish setup in Game Mode**
  (or **Finish setup with defaults**) completes onboarding with the default
  library folder and preserves existing library data. **Open RecompLauncher**
  launches Big Picture after setup or opens the welcome setup window before
  setup; in Game Mode it uses a **RecompLauncher** Steam shortcut so the window
  appears above Steam. **Check again** re-detects it. When opened while setup is
  unfinished, RecompLauncher closes automatically once setup completes.
- **Data folder → Edit** sets the RecompLauncher data folder, or leaves it empty
  to auto-detect the native `~/.local/share/com.recomplauncher.app`, Flatpak data
  folder, portable data folder or `RECOMPDECK_DATA_DIR` override.
- RecompLauncher must be closed while updating or installing recomps.

#### Advanced & library

- **Refresh everything** reloads the catalog, releases, updates and candidates,
  refreshes the RomM library when connected, and re-detects RetroDECK, local ROM
  folders and its ROM folders.
- **Rescan ROM folders** scans the configured RecompLauncher ROM folders, local
  folders and RetroDECK system folders with the lightweight scanner.
- **Local ROMs** shows the active local ROM folder (the first extra folder,
  otherwise the RecompLauncher ROM folder, otherwise `~/ROMs`).
- **Add ROM folder** adds an optional extra local folder: enter a path (or
  suggested path), optionally create it if missing. RecompDeck checks that it is
  a directory, writable, and not a network share, then scans it. Extra folders
  use the ES-DE per-system structure; existing other layouts are scanned with
  extension detection and warnings when files cannot be classified.
- **Open local ROMs folder** opens the active local ROM folder in the file
  manager so you can add ROM files.
- Each extra folder row shows its path, primary badge, game count, system count
  and warnings, with **Make primary** and **Remove** actions. The first extra
  folder is the primary download folder.
- **Library** shows the RecompLauncher library path.
- **Cleanup leftovers** scans for uninstall backup folders under the library's
  `.backups/` tree and unused ROM files that RecompDeck downloaded from RomM
  (tracked in its download registry). It shows the items and total size, and
  **Clean leftovers** removes all non-protected items in one go. Installed games
  and files outside those leftovers are not touched. Uninstall backups may
  contain saves or mods, so whitelist anything you want to keep first.
- **Whitelist** lets you add file or folder paths (wildcards like `*` are
  supported) that must never be deleted by cleanup or automatic ROM removal.
  Remove an entry again to allow cleanup in that location.
- **Restart setup wizard** reopens the five-step first-run wizard. The wizard
  itself and RecompLauncher remain required; optional RetroDECK and RomM steps
  can be left for later again.

## What RecompDeck writes

- `library.json` in the RecompLauncher data folder: atomically, keeping unknown
  fields, only for format 4, with a backup in Decky's plugin runtime folder
  (`library-backups/`).
- Installation folders under RecompLauncher's configured library folder
  (`settings.library_dir`), including `recompdata/` and release files. On delete,
  user-created files inside the folder are kept under `.backups/` beside the
  library.
- Steam's non-Steam shortcut list (`userdata/<account>/config/shortcuts.vdf`),
  updated atomically for each signed-in account when adding or deleting a Steam
  shortcut, with a `shortcuts.vdf.recompdeck-backup` copy beside it.
- The official RecompLauncher AppImage at
  `~/Applications/RecompLauncher.AppImage` when RecompLauncher is not installed
  and you choose **Install RecompLauncher**.
- RecompLauncher's cache and logs, plus RecompDeck's own cache, logs and
  temporary files under Decky's plugin folders and `<library>/.recompdeck/`
  (cleaned up after a job). When RomM is connected, the plugin settings folder
  holds `settings.json` with owner-only permissions (including the scoped RomM
  token) and a brief RomM library cache.
- Downloaded RomM ROM files in the ES-DE system subfolder of your local ROM
  library (RecompLauncher ROM folder or primary extra folder; or a configured
  download override), written via a temporary `.part` file and renamed into
  place only after verification. For RetroDECK emulation, downloaded RomM files
  go into the matching ES-DE system folder under RetroDECK's ROM folder instead.
- A small owner-only `rom_downloads.json` registry in the plugin settings folder
  tracking ROM files downloaded from RomM, plus `input_sources` in installed
  `library.json` entries, so removing games and **Cleanup leftovers** can delete
  downloaded ROMs safely. Local/user ROMs are not added to this registry.
- Cleanup deletions remove the listed uninstall backup folders and registry ROM
  files only; whitelisted paths are skipped.
- Steam non-Steam shortcut entries in `shortcuts.vdf`, plus artwork files in
  each Steam account's `userdata/<account>/config/grid/` folder
  (`<appid>p`, `<appid>`, `_hero`, `_logo`, `_icon`). Downloaded catalog artwork
  is cached under the plugin settings folder in `steam-art/`.
- RetroDECK's per-user Flatpak installation when you confirm **Install RetroDECK
  from Flathub** (and the user Flathub remote if it was not configured). The
  plugin also stores `emulation.json` and one small executable launcher script
  per RetroDECK shortcut under `retrodeck-launcher/` in its plugin settings
  folder, plus a Steam non-Steam shortcut tagged **RecompDeck** for each one.
- Recomp save snapshots temporarily under the plugin runtime while uploading or
  restoring, and backups of replaced recomp save files under
  `file-backups/recomp-save-backups/`. Downloaded RomM saves go to RetroDECK's
  ES-DE system save folder (`saves_path/<system>/<ROM name>.<extension>`), and
  downloaded firmware/BIOS
  files in RetroDECK's `bios_path` folder.
- Backup copies of files replaced by a save or firmware download under the
  Decky plugin runtime folder in `file-backups/save-backups/` and
  `file-backups/firmware-backups/`.

RecompDeck writes local recomp save files only from RomM snapshots: automatically
before play when auto-sync is enabled, or from the explicit **Download & restore**
action. Different existing files are backed up first. RecompDeck writes
RecompLauncher's `library.json` for recomp installs and updates and when you
choose **Finish setup in Game Mode** / **Finish setup with defaults**, preserving
existing settings and unknown fields. When opening RecompLauncher in Game Mode it
writes a small launcher script and `.desktop` entry in its own settings folder and
asks Steam to add or reuse the RecompLauncher non-Steam shortcut. It never writes
to RecompLauncher's `account.json`, `install.id`, `play.id`, cloud data or own
backups, and does not change other RecompLauncher configuration or later welcome
choices. Its only writes to RetroDECK-related data are downloaded saves and
firmware/BIOS files you confirm, plus its own launcher scripts and shortcut
registry.

## Troubleshooting

| Message | Meaning / fix |
| --- | --- |
| RecompLauncher is not installed | Required for RecompDeck. Select **Install RecompLauncher** in the setup wizard to download and verify the official Linux AppImage, or install RecompLauncher yourself. |
| Finish RecompLauncher setup | RecompLauncher is installed but onboarding is not finished. Select **Finish setup in Game Mode** (or **Finish setup with defaults**) to complete it with default folders, select **Open RecompLauncher setup window** to complete the welcome screens (it closes automatically when done), or select **Check again**. |
| RecompLauncher is running | Close RecompLauncher (including the tray icon) and try again. |
| RecompLauncher closed immediately after starting | RecompLauncher exited with an error before its window appeared. Make sure a desktop or Game Mode session is available, then try **Open RecompLauncher** again. In Game Mode you can also use **Finish setup in Game Mode** to continue without opening its setup window. RecompDeck passes display, Wayland/X11, D-Bus and runtime variables from your session. |
| No RecompLauncher data folder found | Select **Finish setup in Game Mode** in the setup wizard or Settings, complete RecompLauncher's welcome setup, or set the path in **Settings → RecompLauncher → Data folder**. |
| ROM folder does not exist / is not a folder / is not writable | Add it again in **Settings → Advanced & library** with **Create this folder if it does not exist**, choose a writable local directory, or fix its permissions. |
| Network shares are skipped by the local ROM scanner | Local folders on CIFS/SMB/NFS are not scanned. Move the ROMs to a local folder or use RomM instead. |
| No games were found in your configured sources | Add a ROM folder in **Settings → Advanced & library** or connect RomM; check the folder's ES-DE system subfolders (for example `snes/`, `psx/`). You can also use **Open local ROMs folder**. |
| This folder is not writable / cannot be created | Check the path and permissions, or choose another ROM folder in the wizard or Settings. |
| library.json has format ... | RecompDeck only supports writing format 4. Update RecompLauncher or use read-only mode. |
| This release has no SHA-256 checksum | The release has no verifiable file; nothing is installed for security reasons. |
| The SHA-256 of the download does not match | The download is damaged or was replaced. Try again; nothing was changed. |
| Unsafe path / link outside install folder | The archive was rejected; the installation was not changed. |
| Setup step failed with exit code ... | The release setup failed. Logs are in Decky's runtime folder under `logs/`. After an update the release files have already been replaced and `build_cut` is set. |
| Steam shortcut was not added | The game is installed, but RecompLauncher, Steam's `userdata` folder, or `shortcuts.vdf` could not be read or written. Check the reported error, start RecompLauncher/Steam once, and use **Add to Steam** again. |
| ... is not a supported ROM dump for this recomp | The selected ROM does not match the `dumps` metadata in the recomp profile (CRC32/size). Choose the matching region/dump from **Change ROM**. If none is available, the recomp cannot be installed with this ROM; RetroDECK emulation may still work. |
| Steam is still shutting down | The old Steam processes have not exited yet. Wait a moment and try **Restart Steam now** again, or restart Steam yourself; the shortcut is already saved. |
| Steam did not start again | The shortcut is already saved. Start Steam yourself later; the game appears in **Non-Steam Games**. |
| Steam did not restart | The shortcut is already written. Start Steam manually later; the game appears in **Non-Steam Games**. |
| Not enough space | Free space on the library drive and try again. |
| Emulator not installed | RetroDECK has no installed emulator for that game's ES-DE system, or ES-DE does not declare the system (for example Switch 2 without a configured emulator). Install that emulator in RetroDECK, then refresh. The RetroDECK option is disabled for that game. |
| Emulator for ... is not installed in RetroDECK | The selected RetroDECK shortcut is for a system whose emulator is no longer installed. RetroDECK emulation was refused by the backend; reinstall the emulator and refresh. |
| File type not supported | The selected ROM extension is not accepted by that ES-DE system. Choose another match or add a supported file locally. |
| RetroDECK is not installed / Install RetroDECK from Flathub failed | Install RetroDECK from **Settings → RetroDECK**, or use Discover/Bazaar and select **Check again**. Read the Activity error for Flatpak details. |
| Flatpak was not found | Install Flatpak or install RetroDECK from Discover/Bazaar, then select **Check again**. |
| Finish RetroDECK setup / RetroDECK was found, but it is not ready | Open RetroDECK once and finish its first-run setup, then select **Check again**. Missing `es_systems.xml`, invalid `retrodeck.json`, a missing ROM folder or missing `flatpak` is shown in **Settings → RetroDECK**. |
| RetroDECK's ROM folder ... does not exist | RetroDECK's ROM root is missing; if it lives on an SD card or another drive, insert it and refresh. RecompDeck will not create the root. |
| RetroDECK has no ES-DE system configured for ... | ES-DE's `es_systems.xml` does not declare a matching system or maps it outside the RetroDECK ROM folder. |
| ... is not a file type RetroDECK's ... system accepts | Choose another ROM match whose extension is listed for that system in ES-DE's `es_systems.xml`. |
| Tender already has a Steam shortcut named ... | Tender already owns that Steam entry. Remove it in Tender first if you want RecompDeck's RetroDECK shortcut instead. |
| Multi-file RomM entry cannot be downloaded yet | Select another single-file RomM match or put the ROM in RetroDECK's system folder yourself. |
| Steam shortcut was not added / Sign in to Steam once | Sign in to Steam once so its `userdata` folder exists, then try adding the RetroDECK shortcut again. |
| Connect this game to a RomM ROM before managing its saves | Only games matched to a RomM ROM can use save sync. Connect RomM and refresh so the game has a RomM match, or keep using local saves. |
| RetroDECK's saves folder ... does not exist | The saves root from `retrodeck.json` (`saves_path`) is missing. Insert the SD card or drive, or fix RetroDECK's settings, then refresh. |
| The downloaded save does not match RomM's MD5 checksum | The download was damaged or differs on the server. Nothing was replaced; try again. |
| The downloaded save is incomplete | The file size did not match RomM's metadata. Nothing was replaced; try again. |
| A different file or link already exists at ... | The target is a symlink or non-regular file. RecompDeck refuses to replace it; move it aside yourself. |
| RomM lists no checksum for this firmware file | RecompDeck will not install an unverifiable BIOS/firmware file. Add it manually through RetroDECK if you trust the source. |
| The downloaded firmware does not match its RomM ... checksum | The file was damaged. Nothing was replaced; try again. |
| Sign in to RomM first | A RomM ROM was selected while not signed in. Open **Settings → RomM connection** and connect first. |
| RomM ... is too old | Upgrade the RomM server to RomM 5.4.1 or newer. RecompDeck checks this before signing in or refreshing. |
| The stored RomM sign-in belongs to a different server | The server URL origin changed or settings were copied from another server. Open **Settings → RomM connection** and sign in again. |
| Cannot reach RomM at ... | Check the URL, that the device is on the same network, and whether RomM is running. If the server is temporarily offline, the cached library may still appear with a warning. |
| RomM returned an error (401/403) | The token or password was rejected, or the token lacks permission. Sign in again or create a new token in RomM with the requested scopes. |
| RomM entry contains multiple files / disc descriptor | Only single-file ROMs can be downloaded in this version. Choose another match or add the ROM locally. |
| A different file already exists at ... | A file with the same name but different content is already in the download folder. Rename or remove it, or choose another **ROM download folder**. |
| The downloaded ROM does not match its RomM ... checksum | The download or server file differs from RomM's record. Nothing was kept; try again or check the file in RomM. |
| TLS / certificate error connecting to RomM | Use a valid HTTPS certificate, or enable **Allow insecure SSL** only for a trusted self-signed server. For plain HTTP use `http://` in the URL. |
| Save or firmware upload/download requires sign-in | Open **Settings → RomM connection** and sign in, then retry. |
| A save transfer is already running for this game | Wait for the current Activity job for that game to finish, then try again. |

See [compatibility and limitations](compatibility.md) for supported profiles,
tools and features. For a suspected vulnerability, use the [security policy](../SECURITY.md) for private reporting.
