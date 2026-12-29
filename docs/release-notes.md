Automatic save sync between installed recomps and RomM.

## What's changed

- Recomp saves now appear under **Settings → Save Sync → Recomps** with a
  **Saves** modal for manual snapshot upload and backup-first restore.
- With auto-sync enabled, RecompDeck downloads a newer RomM snapshot before a
  recomp starts and uploads a fresh snapshot automatically as soon as the game
  closes. Failed uploads stay pending and retry.
- Save locations come from the recomp manifest, catalog or player folders.
  Snapshots use a RecompLauncher-compatible zip format and a separate RomM
  namespace, so RetroDECK saves stay separate.
- Proton/Windows recomps and multi-game per-game saves are not supported yet.

Install or update the plugin ZIP from **Assets** (not **Source code**), through
Decky Loader. See the [user guide](user-guide.md) for setup and usage.
