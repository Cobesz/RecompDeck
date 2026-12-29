# User guide

RecompDeck brings RecompLauncher's update and install actions into Decky Loader's
Quick Access Menu. It uses the RecompLauncher installation already configured on
your machine. See the [README install section](../README.md#install) for ZIP
installation.

## Install

Download the plugin ZIP under **Assets** from the
[latest release](https://github.com/Cobesz/RecompDeck/releases/latest).
Choose the plugin ZIP, not **Source code (zip)**, and keep it unextracted. In Decky
settings, enable **General → Developer mode**, open **Developer**, then select
**Browse** beside **Install Plugin from ZIP File** and choose the ZIP. RecompDeck
is not currently listed in the Decky Store.

## Before you start

1. Make sure RecompLauncher is installed and has completed its one-time welcome
   setup. If it is missing, RecompDeck's setup panel can download the official
   Linux AppImage; see [RecompLauncher setup](#recomplauncher-setup).
2. Complete RecompLauncher's onboarding once so its data folder, `library.json`,
   ROM scan and library folder exist.
3. Close RecompLauncher before updating, installing or deleting in RecompDeck.
   RecompDeck blocks writes while RecompLauncher is running, because
   RecompLauncher could otherwise overwrite `library.json`.
4. Make sure there is enough free space on the drive containing RecompLauncher's
   library folder. RecompDeck downloads and extracts in a temporary folder under
   the library and then replaces files.
5. Optionally, have a RomM server (RomM 5.4.1 or newer) reachable from the
   device, with your sign-in details or a pairing code. RomM is not required for
   local RecompLauncher ROMs.
6. Optionally, have **RetroDECK** installed as the `net.retrodeck.retrodeck`
   Flatpak and started once so its RetroDECK and ES-DE settings exist. The
   `flatpak` command must be available. RetroDECK enables the **Emulation** tab;
   RecompLauncher enables the recomp install and update features. Either one is
   enough to open RecompDeck's normal tabs.

## RecompLauncher setup

RecompDeck checks two RecompLauncher things before enabling the recomp features:

- **Installed:** a RecompLauncher AppImage, Flatpak or system binary is found.
- **Onboarded:** a RecompLauncher data folder with `library.json` exists and its
  `settings.setup_done` flag is true.

When neither RecompLauncher nor RetroDECK is ready, RecompDeck shows the setup
panel. If RetroDECK is ready but RecompLauncher is not, the normal tabs open with
**Emulation** selected; the **Updates** and **Install** tabs still show the
RecompLauncher setup panel so you can install or open RecompLauncher later. The
**Settings** tab has a **RetroDECK** status panel showing whether RetroDECK was
detected and why it is not ready.

If RecompLauncher is not installed, select **Install RecompLauncher**. RecompDeck
reads the official Linux build URL, size and SHA-256 from
`recomplauncher.com/launcher/version.json`, downloads the AppImage to
`~/Applications/RecompLauncher.AppImage`, verifies the checksum, and marks it
executable. No root access is needed. Download progress and **Cancel** appear in
**Activity**.

After installing, open RecompLauncher once with **Open RecompLauncher** and
finish its welcome screens in its own window (language, how you play, ROM folders
and library folder). The onboarding cannot be completed headlessly: those
choices are stored by RecompLauncher itself and end with `setup_done` set to true.
Return to RecompDeck and select **Check again** if needed; RecompDeck continues
automatically once setup is finished.

## Screens

### Tabs

The compact tabs at the top switch between **Updates**, **Install**,
**Emulation** and **Settings**. Controller shoulder prompts sit on the left and
right of the tab bar and follow the active controller through Steam Input — for
example **LB/RB** on Xbox controllers, **L1/R1** on PlayStation and Steam Deck, or
**L/R** on Switch.
Press the shoulder buttons to step through tabs, or focus and select a tab
directly. Custom list rows and buttons show a bright blue focus ring for
controller navigation. The D-pad moves up and down through rows, fields and
expanded options; left and right move between paired actions such as
**Add to Steam** and **Delete**. In confirmation dialogs, left and right switch
between the action button and **Cancel**.

### Updates

- **Check for updates** fetches the current catalog and release information using
  caching.
- A recomp with a newer Linux x64 release shows the current version, target
  version and download size. Release notes stay collapsed behind a
  **Release notes** button until you open them, so the update card stays compact.
- **Update to ...** downloads the release, verifies its SHA-256 checksum, extracts
  it safely, replaces release files and keeps your own files such as saves,
  settings, mods and `recompdata/`.
- **Installed** lists each installed recomp. When a Steam shortcut already exists
  for it, RecompDeck shows **In Steam** instead of an **Add to Steam** button.
  **Add to Steam** asks for confirmation before adding the game to Steam's
  **Non-Steam Games** tab and restarting Steam.
- **Delete** is a red destructive button on each installed recomp. It always asks
  **Are you sure?** before removing the recomp. The installed release files and
  its `library.json` entry are removed; any user-created files inside its folder
  are moved to `.backups/<recomp>/uninstall-...` beside the library first. If the
  recomp has a Steam shortcut, that shortcut is removed and Steam restarts.
  Local builds are removed from the library while their folder is kept.
- If a release must be set up again (`set_up` differs from the new tag, or the
  previous build was interrupted), RecompDeck runs the `prepare` step with the
  previously saved `setup_inputs` and `prepare_opts`. If required input no longer
  exists, the job stops with a clear message.
- Pinned, local and Proton recomps are not offered for updates.

### Install

- The **Install** tab searches recomps by name, game, author or ROM filename and
  starts with a short list of compact rows; use **Show more** to load additional
  rows.
- By default only **Easy Setup** recomps are listed. These have a RecompLauncher
  profile with a start program and a required game/disc input, so installing with
  a matched ROM lets RecompDeck write the setup inputs and build the game for
  launching from Steam without submitting files again in RecompLauncher.
- **Show all recomps** reveals entries that are not Easy Setup, including
  manual-setup recomps (marked **Manual**) and profiles with unsupported features
  (marked **Unsupported**). A manual recomp's own launcher may still ask for
  files after installing.
- Select a row to expand its details, matched inputs, `prepare.options` toggles
  and the **Install & add to Steam** button. Missing required inputs are clearly
  marked.
- **Install & add to Steam** always opens a confirmation dialog explaining that
  the recomp will be installed and added to Steam's **Non-Steam Games** tab, and
  that **Steam will restart** to load the shortcut. Choose **Cancel** to stop,
  or **Install & restart Steam** to continue.
- After a successful install, RecompDeck writes the non-Steam shortcut for each
  signed-in Steam account, then restarts Steam. The QAM briefly disappears while
  Steam reloads. If Steam cannot restart, the shortcut is already saved and will
  be read the next time Steam starts; the Activity panel reports the error.
- RecompDeck uses the ROM entries RecompLauncher stored in `library.json`. If that
  list is empty, it scans the configured `rom_dirs` with a lightweight built-in
  scanner that does not unpack archives. When RetroDECK is ready, ROM files found
  in RetroDECK's ES-DE system folders are also available for matching and for the
  Emulation tab.
- When signed in to RomM, RecompDeck also fetches the RomM ROMs for platforms it
  can match and shows them beside local ROMs. A local file with the same system
  and file name is preferred, so a ROM that is already on the device is not
  downloaded again. RomM matches are labelled **RomM** and show **Will be
  downloaded from RomM when installing**.
- When an install uses a RomM ROM, RecompDeck first downloads the selected file
  into the configured ROM download folder with progress and cancellation in
  **Activity**. The download is checked against RomM's size and hashes (SHA-1,
  MD5 or CRC32 when available) before it is kept. A matching existing file is
  reused; a different existing file stops the install instead of being
  overwritten. Single-file ROMs are supported; multi-file entries, folders and
  disc descriptor sets (`.cue`/`.gdi`/`.m3u`) are marked as not downloadable yet.
  The downloaded file is validated again against the recomp profile before the
  install is written.
- Candidates are catalog recomps with a Linux build and a matching ROM.
- Profiles with multiple inputs show one line per input: main ROM, extra discs,
  updates/DLC, keys or other files. When several matches exist, use **Change ROM**
  to switch. Missing required inputs are clearly marked.
- Key files (`prod.keys`, `title.keys`, `*.keys`, `*.key`, `keys.txt`) are found
  automatically in the configured RecompLauncher ROM folders. Put them there when
  a profile asks for keys; they are never uploaded or logged.
- **Install & add to Steam** downloads the release, reads the included
  `recomplauncher.json`, validates the selected inputs, runs the `prepare` step if
  needed, writes the Steam non-Steam shortcut and restarts Steam. It always asks
  for confirmation first because Steam restarts.
- Profiles with `prepare.options` show a toggle per applicable option. An option
  with a license starts off; the chosen values are saved as `prepare_opts` in
  `library.json` and passed as extra setup arguments.
- `extract` inputs (XDVDFS/ISO9660) are unpacked before setup into the folder named
  by the manifest's `into` value (or the install folder if none is given). XDVDFS
  is handled by RecompDeck itself; ISO9660 requires `7z`.
- Unsupported profiles (for example a shared Wii U common key, a required DLSS
  download, or main input using `into`/`destination`) are hidden by default. Turn
  on **Show all recomps** to see them and their reason.

### Emulation

The **Emulation** tab plays a ROM through RetroDECK and adds it to Steam as a
non-Steam shortcut. It works even when no recomp exists for the game, and can be
used without RecompLauncher once RetroDECK is set up.

- RecompDeck reads RetroDECK's `retrodeck.json`, ES-DE's `es_settings.xml`
  (`ROMDirectory`) and ES-DE's `es_systems.xml` (bundled and `custom_systems`)
  to find the ROM root, each system's folder and accepted extensions. It never
  edits those files. Unsupported or unsafe system paths are ignored.
- Games come from local ROM files in RetroDECK's ES-DE system folders,
  RecompLauncher's ROM folders and, when signed in, RomM. Duplicate local files
  are shown once, and a ROM already on disk is preferred over downloading the
  same file from RomM. If RetroDECK's ROM folder is on a network share (CIFS/NFS
  and similar), RecompDeck skips walking that share because a large network
  library would block the menu; RecompLauncher's own ROM folders and RomM remain
  available and the Emulation tab shows a note.
- Only systems declared in ES-DE's `es_systems.xml` and mapped to a known
  platform appear. The game list is searchable and loads **Show more** in small
  batches. Select a game to expand it. If several region/revision files match,
  use **Change ROM** to choose one.
- If a recomp exists, the row shows **Recomp** and the expanded view says so. You
  can install that recomp from the **Install** tab, or still choose **Add to
  Steam with RetroDECK** for the same game. If no recomp exists, the RetroDECK
  route is still available.
- **Add to Steam with RetroDECK** asks for confirmation first. RecompDeck then
  creates a small launcher script in its Decky plugin folder that runs
  `flatpak run net.retrodeck.retrodeck -s <system> <rom path>` with fixed,
  safely-quoted arguments, and writes a Steam non-Steam shortcut tagged
  **RecompDeck**. Steam restarts to load it. The game name is used for the
  shortcut, and its launch options contain a RecompDeck marker rather than shell
  commands.
- When the chosen ROM is a RomM match, RecompDeck first downloads that single
  file into the RetroDECK system folder declared by ES-DE (not the general RomM
  download folder), with progress and cancellation in **Activity**. The same
  size/hash checks apply. RetroDECK's ROM folder must already exist; RecompDeck
  creates only the system subfolder inside it. Multi-file RomM entries and disc
  descriptor sets are not downloaded yet.
- RecompDeck lists its own RetroDECK shortcuts under **RecompDeck RetroDECK
  shortcuts** with **Remove shortcut**. Removal deletes the Steam shortcut and
  launcher script, restarts Steam if it is running, and keeps your ROM files.
- If Tender already has a Steam shortcut with the same game name, RecompDeck
  does not add a duplicate: the row is marked **Tender** and explains why. The
  **Remove shortcut** action only ever removes shortcuts tagged and marked by
  RecompDeck, never Tender's.
- If Steam has no signed-in account or its `userdata` folder is missing,
  adding a shortcut fails with a clear message; your ROM file is still kept.

#### RomM saves

Games matched to a RomM ROM (including a local ROM whose filename matches a RomM
entry) show **RomM saves** in their expanded Emulation row. This is a manual,
backup-first save transfer for RetroDECK's ES-DE/emulator save files; it does not
touch RecompLauncher's own native recomp saves or cloud backups.

- RecompDeck finds local save files for the selected ROM in
  `<RetroDECK saves_path>/<es-de system>/`. Save-sidecar extensions such as
  `.srm`, `.sav`, `.rtc`, `.dsv`, `.mpk`, `.mcd`, `.psv` and similar files whose
  name matches the ROM name are listed. Symlinks are ignored.
- **Upload to RomM** sends the chosen local save as a *new backup version* in the
  `recompdeck` slot (with a 10-version server retention limit). It never
  overwrites an existing RomM save; identical uploads return the existing entry.
- **RomM saves** lists the server copies newest first, including their emulator,
  slot, size and date. **Download save** asks for confirmation and restores the
  file as `<ROM name>.<extension>` in the ES-DE system's save folder (so a
  version-tagged RomM filename does not end up under a name the emulator cannot
  load).
- Downloads are written to a temporary file and checked against RomM's size and
  MD5 checksum before anything is replaced. If a different local save already has
  that filename, RecompDeck first copies it into its plugin runtime backup folder
  under `file-backups/save-backups/`; a local save with the same content is left
  unchanged. A symlink at the target is refused.
- When **Download a RomM save when adding a RetroDECK shortcut** is enabled in
  Settings, adding a RetroDECK shortcut for a RomM-matched game downloads the
  newest RomM save first, but *only if no local save exists for that ROM*. If a
  local save exists (or no RomM save exists), nothing is written and the shortcut
  is still added. An automatic download failure is logged and does not block the
  shortcut.
- Uploads and downloads run as **Activity** jobs. The save folder comes from
  RetroDECK's `saves_path`; RecompDeck will not create a missing saves root (for
  example an unplugged SD card), though it creates the system subfolder inside an
  existing root.
- Native recomp saves are not synced here. RecompLauncher manages those through
  `recomplauncher.json` save entries, its own backups and its cloud saves, and
  may be pinned to a release's manifest or a player-chosen folder. Use
  RecompLauncher for native recomp saves; RecompDeck only updates its installations
  while preserving `recompdata/` and user files.

### Activity

- Shows the queue and active job with progress bar, phase, log tail and a
  **Cancel** button. This includes RecompLauncher AppImage downloads, installs,
  updates, Steam actions, RetroDECK shortcut additions/removals and deletes.
- **Cancel** stops a download or setup, including processes started by the setup
  step. A cancelled download leaves nothing behind. A cancelled or failed setup
  marks the installation as `build_cut` so RecompLauncher or a later attempt can
  rebuild it.
- Errors remain visible in the recent activity list.

### Settings

- **RecompLauncher data folder** uses automatic discovery by default (native
  `~/.local/share/com.recomplauncher.app`, Flatpak data folder, portable data
  folder or `RECOMPDECK_DATA_DIR`). Enter a path to override it and select
  **Save data folder**.
- **Refresh everything** reloads the catalog, releases, updates and candidates,
  refreshes the RomM library when signed in, and re-detects RetroDECK and
  rescans its ROM folders.
- **Rescan ROM folders (plugin scan)** scans the configured RecompLauncher ROM
  folders and RetroDECK system folders with the lightweight scanner. It is
  mainly for an empty `library.roms`; RecompLauncher's own full scan remains more
  accurate, and ES-DE folders are scanned with their declared extensions.

#### RomM firmware

The **RomM firmware** panel lists firmware/BIOS files RomM exposes on its
platform list, with a search field and **Check RomM firmware**. Select
**Download to BIOS** to fetch one into RetroDECK's configured BIOS folder
(`bios_path`). RecompDeck verifies the file's RomM checksum (MD5, SHA-1 or
CRC32), writes through a temporary file, reuses an identical existing file and
copies a different existing file into `file-backups/firmware-backups/` before
replacing it. A file with no RomM checksum is refused. RecompDeck does not link
files into emulator folders or change RetroDECK/ES-DE settings; RetroDECK reads
its BIOS folder itself.

#### RetroDECK

The **RetroDECK** panel shows whether RetroDECK was detected from
`~/.var/app/net.retrodeck.retrodeck/config/retrodeck/retrodeck.json`. When it is
ready it shows the number of ES-DE systems and the ROM folder. If it is not
ready, the panel shows the reason: missing `es_systems.xml`, missing or invalid
`retrodeck.json`, a ROM folder that is not present (for example an unplugged SD
card), or a missing `flatpak` command. Select **Refresh everything** after
changing RetroDECK or its folders.

#### RomM

The **RomM** panel in Settings connects RecompDeck to an optional RomM server
(RomM 5.4.1 or newer):

- **RomM server URL**: for example `http://romm.local:8080` or an HTTPS
  address. Leave the path out unless RomM is served from a sub-path. Do not put
  a username or password in the URL.
- **Allow insecure SSL**: only turn this on for a self-signed HTTPS RomM server
  on a network you trust. Leave it off for normal HTTPS.
- **ROM download folder**: where downloaded ROM files are saved. Leave empty to
  use the first ROM folder RecompLauncher knows. Select **Save RomM settings** to
  keep changes. Changing the server origin clears the stored sign-in.
- **Download a RomM save when adding a RetroDECK shortcut**: off by default. When
  on, only a game with no local save gets the newest RomM save automatically
  before its shortcut is added; existing saves are never overwritten by this
  option. Manual save upload/download is always available from the Emulation tab.
- **Sign in with password**: enter your RomM username and password once.
  RecompDeck uses them to create a scoped Client API Token in RomM; the password
  is not stored. The token excludes token-management permission.
- **Use API token**: paste an existing RomM Client API Token, useful for
  OIDC/SSO accounts or when you prefer creating the token yourself.
- **Pair with RomM**: generate a pairing code in RomM under **Settings → API
  Tokens → Pair** and enter it here. Codes are single-use and expire.
- After signing in, the panel shows the RomM user and server version, the number
  of matched platforms and ROMs, and any connection error. **Sign out of RomM**
  removes the stored token and clears the cached RomM library.
- RecompDeck caches the RomM library briefly so refreshes and screens are fast.
  If the server cannot be reached, the last cached library stays available
  offline with a clear warning. Signing out, changing the server origin or
  downloading fails safe; credentials and tokens are never shown in snapshots or
  logs.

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
- Its own cache, logs and temporary files under Decky's plugin folders and
  `<library>/.recompdeck/` (cleaned up after a job). When RomM is connected, the
  plugin settings folder holds `settings.json` with owner-only permissions
  (including the scoped RomM token) and a brief RomM library cache.
- Downloaded RomM ROM files in the configured ROM download folder, written via a
  temporary `.part` file and renamed into place only after verification. For
  RetroDECK emulation, downloaded RomM files go into the matching ES-DE system
  folder under RetroDECK's ROM folder instead.
- For RetroDECK shortcuts: `emulation.json` in the plugin settings folder and one
  small executable launcher script per shortcut under `retrodeck-launcher/`.
  A Steam non-Steam shortcut tagged **RecompDeck** is added for each one.
- Downloaded RomM saves in RetroDECK's ES-DE system save folder
  (`saves_path/<system>/<ROM name>.<extension>`), and downloaded firmware/BIOS
  files in RetroDECK's `bios_path` folder.
- Backup copies of files replaced by a save or firmware download under the
  Decky plugin runtime folder in `file-backups/save-backups/` and
  `file-backups/firmware-backups/`.

RecompDeck never writes to RecompLauncher's `account.json`, `install.id`,
`play.id`, native recomp saves or cloud data, and does not modify RecompLauncher's
configuration or onboarding. Its only writes to RetroDECK-related data are
downloaded saves and firmware/BIOS files you explicitly confirm, plus its own
launcher scripts and shortcut registry.

## Privacy and safety

RecompDeck reads local RecompLauncher files and public catalog/release data.
When RetroDECK is detected, it reads RetroDECK's `retrodeck.json` and ES-DE
settings/systems files read-only; it does not change RetroDECK, ES-DE emulator
settings or Tender's shortcuts. If you connect RomM, it talks only to the server
URL you entered, using a scoped Client API Token bound to that server origin; it
refuses cross-origin redirects, does not put credentials in URLs, and never
writes the token or password to snapshots, logs or reports. Passwords are used
once to mint a token and are not stored. Save and firmware transfers only happen
when you choose them (or through the opt-in automatic save download), are
checksum-checked, and never overwrite a different local save or firmware file
without first copying it into RecompDeck's runtime backup folder. RecompDeck
does not read accounts, cloud saves, or send telemetry.

RecompLauncher AppImage downloads are verified against the official SHA-256 before
being made executable. RecompDeck executes the `prepare` step shipped in a
release profile, just as RecompLauncher does. Only install recomps you trust. Do
not attach personal paths, ROMs, keys, saves or unsanitized logs to reports.

Adding or removing a recomp's Steam shortcut edits Steam's `shortcuts.vdf` and
restarts Steam. RecompDeck keeps existing shortcuts, writes a backup before
replacing the file, and uses RecompLauncher's `--play <id>` launch option so
RecompLauncher keeps managing the game. Do not edit `shortcuts.vdf` while Steam
is running.

## Troubleshooting

| Message | Meaning / fix |
| --- | --- |
| RecompLauncher is not installed | Select **Install RecompLauncher** to download and verify the official Linux AppImage, or install RecompLauncher yourself. |
| Finish RecompLauncher setup | RecompLauncher is installed but onboarding is not finished. Select **Open RecompLauncher**, complete its welcome screens, then return and select **Check again**. |
| RecompLauncher is running | Close RecompLauncher (including the tray icon) and try again. |
| No RecompLauncher data folder found | Complete RecompLauncher onboarding first, or set the path manually in Settings. |
| library.json has format ... | RecompDeck only supports writing format 4. Update RecompLauncher or use read-only mode. |
| This release has no SHA-256 checksum | The release has no verifiable file; nothing is installed for security reasons. |
| The SHA-256 of the download does not match | The download is damaged or was replaced. Try again; nothing was changed. |
| Unsafe path / link outside install folder | The archive was rejected; the installation was not changed. |
| Setup step failed with exit code ... | The release setup failed. Logs are in Decky's runtime folder under `logs/`. After an update the release files have already been replaced and `build_cut` is set. |
| Steam shortcut was not added | The game is installed, but RecompLauncher, Steam's `userdata` folder, or `shortcuts.vdf` could not be read or written. Check the reported error, start RecompLauncher/Steam once, and use **Add to Steam** again. |
| Steam did not restart | The shortcut is already written. Start Steam manually; the game appears in **Non-Steam Games**. |
| Not enough space | Free space on the library drive and try again. |
| Sign in to RomM first | A RomM ROM was selected while not signed in. Open **Settings → RomM** and connect first. |
| RomM ... is too old | Upgrade the RomM server to RomM 5.4.1 or newer. RecompDeck checks this before signing in or refreshing. |
| The stored RomM sign-in belongs to a different server | The server URL origin changed or settings were copied from another server. Open **Settings → RomM** and sign in again. |
| Cannot reach RomM at ... | Check the URL, that the device is on the same network, and whether RomM is running. If the server is temporarily offline, the cached library may still appear with a warning. |
| RomM returned an error (401/403) | The token or password was rejected, or the token lacks permission. Sign in again or create a new token in RomM with the requested scopes. |
| RomM entry contains multiple files / disc descriptor | Only single-file ROMs can be downloaded in this version. Choose another match or add the ROM locally. |
| A different file already exists at ... | A file with the same name but different content is already in the download folder. Rename or remove it, or choose another **ROM download folder**. |
| The downloaded ROM does not match its RomM ... checksum | The download or server file differs from RomM's record. Nothing was kept; try again or check the file in RomM. |
| TLS / certificate error connecting to RomM | Use a valid HTTPS certificate, or enable **Allow insecure SSL** only for a trusted self-signed server. For plain HTTP use `http://` in the URL. |
| RetroDECK was not detected | Install RetroDECK as the `net.retrodeck.retrodeck` Flatpak and start it once so `retrodeck.json` exists, then select **Refresh everything**. |
| RetroDECK was found, but it is not ready | Read the reason in the Settings **RetroDECK** panel: missing `es_systems.xml`, invalid `retrodeck.json`, a missing ROM folder or missing `flatpak`. Fix it and refresh. |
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
| Save or firmware upload/download requires sign-in | Open **Settings → RomM** and sign in, then retry. |
| A save transfer is already running for this game | Wait for the current Activity job for that game to finish, then try again. |

See [compatibility and limitations](compatibility.md) for supported profiles,
tools and features. For a suspected vulnerability, use the [security policy](../SECURITY.md) for private reporting.
