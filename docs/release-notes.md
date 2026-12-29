This release fixes opening RecompLauncher and RetroDECK from Decky.

## What's changed

- **Open RecompLauncher** and **Open RecompLauncher to finish setup** now pass
  the desktop or Game Mode display, Wayland/X11, D-Bus and runtime environment
  to the app. Previously RecompLauncher could fail at GTK start-up when launched
  from Decky's service environment.
- **Open RetroDECK** and **Open RetroDECK to finish setup** use the same
  desktop-session environment.
- If the app exits immediately with an error, RecompDeck now reports it instead
  of claiming it opened.
- The fix covers the setup panel and **Settings → RecompLauncher / RetroDECK**.

Install or update the plugin ZIP from **Assets** (not **Source code**), through
Decky Loader. See the [user guide](user-guide.md) for setup and usage.
