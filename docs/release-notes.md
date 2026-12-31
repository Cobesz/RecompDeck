RecompLauncher's setup window now closes by itself when onboarding is complete, and RecompDeck takes you straight back to the wizard in Game Mode.

## What's changed

- RecompDeck watches RecompLauncher's `library.json` in the background during Game Mode onboarding.
- When RecompLauncher finishes setup, RecompDeck closes its window and reopens the Decky Quick Access Menu so you can continue with RetroDECK and RomM.
- Cancelling or closing RecompLauncher early stops the watcher; RecompDeck does not create default folders.

Download the plugin ZIP from **Assets** (not **Source code**), through Decky Loader. RecompLauncher remains required; existing library data is unchanged.
