This release adds optional RomM and RetroDECK support to RecompDeck.

## What's changed

- Connect a RomM server with password, token or pairing-code sign-in and use its
  ROMs, DLC, updates and single-file multi-disc matches. Needed ROM files are
  downloaded with checksum checks and cancellation.
- Detect RetroDECK and add safe RecompDeck-owned Steam shortcuts for local or
  RomM games, even when no recomp exists or RecompLauncher is not onboarded.
- Upload local RetroDECK saves as RomM backup versions and download RomM saves
  with conflict backups and checksum verification. An opt-in automatic save
  download only fills games without a local save.
- Check and download RomM firmware/BIOS files into RetroDECK's BIOS folder.
  Native recomp saves stay managed by RecompLauncher.

Install or update from the plugin ZIP in **Assets**, not **Source code (zip)**,
through Decky Loader. See the [user guide](user-guide.md) for usage and
troubleshooting.
