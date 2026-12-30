Recomps that RecompLauncher marks Easy Install no longer show as Unsupported in RecompDeck.

## What's changed

- Required `prepare.options` now work with their defaults, license toggles and OS/GPU filters; the QAM requires them before installing.
- `into`/`name` input placement, legacy `game.update`, old per-game Switch key fields and the shared Wii U common key are supported.
- RomM zip downloads verify composite archive hashes using RomM's member metadata, fixing the GSRecomp SHA-1 checksum error for zipped ROMs.
- Easy Install detection now matches RecompLauncher more closely while preserving each game's files and library.

Install or update the plugin ZIP from **Assets** (not **Source code**), through Decky Loader. See the [user guide](user-guide.md) for setup and usage. RecompLauncher remains required and existing library data is unchanged.
