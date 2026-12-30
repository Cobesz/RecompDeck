RecompDeck no longer shows a stale "Setup unfinished" warning after successful recomp updates.

## What's changed

- The unfinished-setup warning is only saved when setup truly fails or is cancelled, not while a normal update is still running.
- A leftover warning is ignored when the installed tag is already marked as set up, including after RecompLauncher finishes a rebuild.
- Failed or cancelled setups still show the warning so RecompLauncher can rebuild on the next launch.

Install or update the plugin ZIP from **Assets** (not **Source code**), through Decky Loader. RecompLauncher remains required; existing library data is unchanged.
