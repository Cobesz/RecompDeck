RecompDeck now keeps installed recomp cards clean with a kebab actions menu and adds a manual rebuild action.

## What's changed

- Installed recomp cards show only **In Steam** / **Add to Steam** and **Delete** directly. A vertical three-dot button opens **Update Steam shortcut**, **Add missing shortcuts** and **Rebuild game**.
- **Rebuild game** reruns the local setup/build using existing inputs and options, without re-downloading the release. It asks for confirmation and shows progress, logs and cancellation in Activity.
- Failed rebuilds keep the existing files safe and mark setup unfinished so RecompLauncher can rebuild on launch.

Install or update the plugin ZIP from **Assets** (not **Source code**), through Decky Loader. RecompLauncher remains required; existing library data is unchanged.
