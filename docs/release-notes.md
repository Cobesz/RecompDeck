Multi-ROM games now stay one game with one Steam shortcut.

## What's changed

- Fixed GSRecomp: it is one recomp with two required ROMs (The Broken Seal and The Lost Age), so installing it creates one library entry and one Steam shortcut instead of two. Both ROMs are matched to the right GSRecomp `ROMs/` destinations.
- Confirmed multi-disc games such as Lost Odyssey (4 discs) install as one game and one shortcut; multiple shortcuts are only created when a RecompLauncher profile explicitly lists several distinct games in `games`.
- Added title-aware matching for multiple same-format inputs and regression tests for both single-game multi-ROM and multi-game pack layouts.
- Updated the documentation to explain the difference clearly.

Install or update the plugin ZIP from **Assets** (not **Source code**), through Decky Loader. See the [user guide](user-guide.md) for setup and usage.
