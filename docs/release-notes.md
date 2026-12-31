Updated recomps are now rebuilt from RecompDeck by default instead of RecompLauncher opening its own build prompt.

## What's changed

- RecompDeck writes RecompLauncher's Build Again After Updates defaults on for managed recomps and removes them from the skip list.
- A background watcher rebuilds recomps that are waiting for a build after an update or an interrupted build, using RecompDeck's own build engine with the stored inputs and options.
- RecompLauncher's build-prompt question no longer appears for games managed by RecompDeck; normal RecompDeck updates still build immediately after replacing files.

Download the plugin ZIP from **Assets** (not **Source code**), through Decky Loader. RecompLauncher remains required; existing library data is preserved.
