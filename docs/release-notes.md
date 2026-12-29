This release adds a first-run setup wizard, a local ES-DE ROM library and optional RomM.

## What's changed

- New five-step setup wizard: RecompLauncher (required), RetroDECK (optional),
  RomM (optional) and a summary. Includes progress, Back/Next, Skip for now on
  optional steps and Restart in Settings; the wizard itself cannot be skipped.
- Your RecompLauncher ROM folder is used automatically as the local ROM library.
  Local folders use the ES-DE per-system layout (`snes/`, `psx/`, etc.) and
  combine with RomM in one Install list with Local/RomM labels.
- RomM downloads go into the ES-DE system folder in your RecompLauncher ROM
  folder, so downloaded games become local ROMs. RetroDECK emulation still uses
  RetroDECK's ES-DE folder.
- Settings adds optional extra ROM folders with add/create, remove, primary and
  rescan actions.

Install or update the plugin ZIP from **Assets** (not **Source code**), through
Decky Loader. See the [user guide](user-guide.md) for setup and usage.
