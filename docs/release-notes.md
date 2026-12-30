RecompLauncher ROM dumps are now validated against recomp profiles before installing.

## What's changed

- RecompDeck checks `dumps` metadata (CRC32 and size) for local and RomM ROMs, rejects wrong-region or wrong dumps with a clear message, and picks the matching ROM when available. Headered and headerless copies of a known dump both work.
- Installed recomps with a mismatched ROM show a warning.
- Steam restarts track old Steam processes, tolerate slow shutdowns and no longer report a shortcut as not added when only the restart failed.
- **Installed recomps** and **Emulated games** are separate sections; emulated games can be removed from Updates.
- Active jobs appear at the top while running; finished activity stays at the bottom with **Clear finished**.

Install or update the plugin ZIP from **Assets** (not **Source code**), through Decky Loader. See the [user guide](user-guide.md) for setup and usage.
