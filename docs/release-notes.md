Multi-game recomps and Golden Sun / GSRecomp are now supported.

## What's changed

- RecompLauncher multi-game packs (`games`) show each game with its own ROM input, game name and Steam shortcut (`<recomp>--<game>`). Install one game first, then add another pack game later without downloading the release again. Updates rebuild configured games, per-game saves are included in Recomp saves, and deleting removes all pack-game shortcuts.
- Manifest inputs with `destination` are placed inside the install folder, including extracting the single matching ROM from a `.zip` for GSRecomp.
- GSRecomp has a built-in compatibility profile for Golden Sun: The Broken Seal and The Lost Age: both `.gba` or single-ROM `.zip` files appear as Easy Install, copy into `ROMs/`, keep saves in `Saves/` and get separate Steam shortcuts.

Install or update the plugin ZIP from **Assets** (not **Source code**), through Decky Loader. See the [user guide](user-guide.md) for setup and usage.
