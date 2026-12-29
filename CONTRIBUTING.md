# Contributing to RecompDeck

Search existing issues before opening a report or proposing a change. Keep patches
focused, and discuss changes to library writes, archive extraction, downloads or
setup execution before implementing them. RecompLauncher defines the
`recomplauncher.json` format and owns game launching, saves, mods and cloud
features.

Report vulnerabilities privately through the [security policy](SECURITY.md), not
in an issue or pull request. Never attach ROMs, keys, saves, account files, local
paths, tokens, or unsanitized logs.

## Development

Follow [development and architecture](docs/development.md) for the clean-checkout
checks, architecture, tests and local packaging. See [releasing](docs/releasing.md)
for the release process.

Do not commit generated bundles, dependencies, release ZIPs, local
RecompLauncher data or test artifacts. The package is built from source by the
packaging script and CI.

A pull request should explain what changed and why, list checks performed, and
note any failures, skips, or behavior not verified. For changes that affect
RecompLauncher state, explain how you kept the user's real library safe.

AI-assisted contributions are welcome. Understand and verify the submitted work;
the contributor remains responsible for the patch.
