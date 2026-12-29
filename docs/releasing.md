# Releasing RecompDeck

## Prepare a release

Use a new package version and matching tag for each release. Do not move an
existing tag or replace a release's ZIP once published. Keep previous releases
available for rollback.

1. Update `package.json` (and `package-lock.json` if needed) and
   `recompdeck/__init__.py` to the same version.
2. Update [CHANGELOG.md](../CHANGELOG.md) and the short
   [release notes](release-notes.md). Keep general documentation
   version-independent.
3. Review the diff for personal paths, tokens, ROMs, keys, saves, local
   RecompLauncher files and generated artifacts.
4. Run the [clean-checkout checks](development.md#clean-checkout-checks).
5. Merge the changes and confirm CI passes on the resulting commit and tag.

## Build and attach the plugin ZIP

For a release, tag the approved commit and let CI build the package, or build the
same clean tree locally:

```sh
python3 scripts/package_plugin.py
```

The output is `release/recompdeck-v<version>.zip` with a top-level `RecompDeck/`
folder. Install and smoke-test that exact ZIP before publishing. Do not commit
`release/`, `dist/` or `node_modules/`.

Create a GitHub release with the matching `v<version>` tag and upload the plugin
ZIP as an asset. The README points users to **Assets** and warns them not to pick
**Source code (zip)**. Include the short release notes in the release body and
keep the ZIP name identical to the package version.

## DeckyHub readiness

DeckyHub reads the plugin ZIP attached to the latest public GitHub release. Keep
the package metadata in the ZIP current: `package.json` must carry
`"repository": "https://github.com/Cobesz/RecompDeck"`, `plugin.json` must keep
its `name`, `flags` and `publish` description/tags, and the release tag must be
`v<version>` matching `package.json` (also checked by CI on tag builds). The
release must have one plugin ZIP whose name does not contain `source`; the ZIP
must contain `plugin.json` and `package.json` at its root folder.

Before submitting to DeckyHub, run the registry's local release check from a
checkout of `mazillka/deckyhub-registry`:

```sh
python3 scripts/check_release.py path/to/recompdeck-v<version>.zip \
  --tag v<version> --repo Cobesz/RecompDeck
```

After the repository and release are public, run
`GITHUB_TOKEN=$(gh auth token) python3 scripts/check_entry.py Cobesz/RecompDeck`
from the `mazillka/deckyhub-registry` checkout and open the DeckyHub "Add a
plugin" issue or registry pull request with the repository URL.

## Release checks

Before publishing a release:

- CI passes on the exact commit and the packaged ZIP is verified.
- Installation through Decky Loader succeeds and the plugin appears in
  `loader/get_plugins`.
- A read-only refresh runs against a controlled data folder and the real
  `library.json` remains unchanged.
- The native QAM renders with an English interface, working tab bar, searchable
  install list and confirmation dialog. Verify install/Add to Steam against a
  controlled copy and be prepared for Steam to restart; never trigger a real
  install on the user's library during a read-only check.
- A controlled Steam shortcut write/restart should be verified before publishing a
  release: check that `shortcuts.vdf` keeps existing entries, adds the `--play`
  shortcut for the signed-in account and that Steam returns with the entry visible
  in **Non-Steam Games**.
- Screenshots and documentation links are up to date and contain no personal
  data.
- Tag matches `package.json`/`recompdeck/__init__.py`, packaged `package.json`
  declares the canonical repository and `plugin.json` `publish` metadata is
  current.
- The repository is public and the release has exactly one plugin ZIP asset.

## Local verification only

Local ZIPs are for verification, never for public distribution. Use the
`--output` option to avoid overwriting the release artifact:

```sh
python3 scripts/package_plugin.py --output /tmp/recompdeck-local.zip
```

Never attach personal logs, RecompLauncher data, ROMs, keys, saves or unsanitized
screenshots to a release.
