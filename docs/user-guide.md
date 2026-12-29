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

## RecompLauncher setup

RecompDeck checks two things before showing its normal screen:

- **Installed:** a RecompLauncher AppImage, Flatpak or system binary is found.
- **Onboarded:** a RecompLauncher data folder with `library.json` exists and its
  `settings.setup_done` flag is true.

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

The compact tabs at the top switch between **Updates**, **Install** and
**Settings**. Controller shoulder prompts sit on the left and right of the tab
bar and follow the active controller through Steam Input — for example **LB/RB**
on Xbox controllers, **L1/R1** on PlayStation and Steam Deck, or **L/R** on Switch.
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
  scanner that does not unpack archives.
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

### Activity

- Shows the queue and active job with progress bar, phase, log tail and a
  **Cancel** button. This includes RecompLauncher AppImage downloads, installs,
  updates, Steam actions and deletes.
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
  and refreshes the RomM library when signed in.
- **Rescan ROM folders (plugin scan)** scans the configured ROM folders with the
  lightweight scanner. It is mainly for an empty `library.roms`; RecompLauncher's
  own full scan remains more accurate.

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
  temporary `.part` file and renamed into place only after verification.

RecompDeck never writes to `account.json`, `install.id`, `play.id`, saves or cloud
data, and does not modify RecompLauncher's configuration or onboarding.

## Privacy and safety

RecompDeck reads local RecompLauncher files and makes public catalog, release and
RecompLauncher download-feed requests. If you connect RomM, it talks only to the
server URL you entered, using a scoped Client API Token bound to that server
origin; it refuses cross-origin redirects, does not put credentials in URLs, and
never writes the token or password to snapshots, logs or reports. Passwords are
used once to mint a token and are not stored. It does not read accounts, cloud
saves, or send telemetry.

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

See [compatibility and limitations](compatibility.md) for supported profiles,
tools and features. For a suspected vulnerability, use the [security policy](../SECURITY.md) for private reporting.
