RecompLauncher's first-time setup can now open directly in Steam Game Mode.

## What's changed

- Fixed opening RecompLauncher from Decky before its welcome setup: in Game Mode it is launched through XWayland with its safe renderer, with Decky runtime library variables stripped, and its window is raised over Steam with `xdotool` (or `wmctrl`). After the one-time setup, opening it from Decky in Game Mode requests RecompLauncher's Big Picture mode.
- Game Mode detection now prefers the active gamescope socket, reads SteamOS's `gamescope-environment` display/auth values, and exports the gamescope environment RecompLauncher expects.
- Added a clear note in setup and Settings with the Desktop Mode fallback if a Game Mode session still hides the setup window.

Install or update the plugin ZIP from **Assets** (not **Source code**), through Decky Loader. See the [user guide](user-guide.md) for setup and usage.
