Improve RecompLauncher detection for Gear Lever installs.

## What's changed

- RecompLauncher is now detected in Gear Lever's default `~/AppImages` folder,
  including renamed or lower-case AppImages.
- Gear Lever integrations in a custom folder are found through desktop entries
  and their `Exec`/`TryExec` paths. Stale or unrelated entries are ignored.
- Existing `~/Applications`, Flatpak, running-app and manual override detection
  stays unchanged.

Install or update the plugin ZIP from **Assets** (not **Source code**), through
Decky Loader. See the [user guide](user-guide.md) for setup and usage.
