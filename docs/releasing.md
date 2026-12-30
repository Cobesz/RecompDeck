# Releasing RecompDeck

## Prepare a release

Use a new package version and matching tag for each release. Do not move an
existing tag or replace a release's ZIP once published. Keep previous releases
available for rollback.

1. Update the version in `package.json`, both root version fields in
   `package-lock.json`, and `recompdeck/__init__.py` to the same version.
2. Update [CHANGELOG.md](../CHANGELOG.md) and the short
   [release notes](release-notes.md). Keep general documentation
   version-independent.
3. Review the diff for personal paths, tokens, ROMs, keys, saves, local
   RecompLauncher files and generated artifacts. Do not tag docs-only, test-only
   or CI-only changes as a release: the release workflow rejects tags without
   plugin code or dependency changes since the previous tag.
4. Run `python3 scripts/check_version.py` and the
   [clean-checkout checks](development.md#clean-checkout-checks).
5. Commit the changes, create the matching `v<version>` tag and push `main` and
   the tag. Do not move an existing tag.

## Build and publish the plugin ZIP

Pushing a `v<version>` tag triggers the Release workflow. It calls the CI
workflow first, so the same Python, frontend, version, packaging and layout
checks must pass before anything is published. The publish job then creates the
GitHub release using the tag, attaches the packaged
`recompdeck-v<version>.zip` and its `.sha256` checksum, and uses
[release-notes.md](release-notes.md) as the release body. If the release already
exists, a re-run only uploads assets that are still missing; published assets are
never replaced.

The ZIP has a top-level `RecompDeck/` folder. Do not upload a separately built
ZIP to a workflow-published release. The README points users to **Assets** and
warns them not to pick **Source code (zip)**; keep the ZIP name identical to the
package version. Do not commit `release/`, `dist/` or `node_modules/`.

For local verification only, build the same clean tree with:

```sh
python3 scripts/package_plugin.py
```

The output is `release/recompdeck-v<version>.zip`. Install and smoke-test that
local ZIP before pushing the release tag; use `--output /tmp/recompdeck-local.zip`
to avoid touching `release/`.

## Automated dependency releases

Dependabot opens grouped version-update pull requests for npm minor/patch
production and development dependencies and for GitHub Actions; major version
updates arrive as individual pull requests and all of them run through CI.
Patch, minor and major Dependabot pull requests that touch only package files
(npm) or workflow files (GitHub Actions) have GitHub auto-merge enabled after
the required CI checks; if CI fails, the pull request stays open for manual
work. Production npm pull requests get `release-pending`; development-only and
GitHub Actions updates never trigger a plugin release. Critical production
security updates (CVSS 9.0 or higher, patch/minor, package files only, no
maintainer changes) get `security-release`, and major production dependency
updates get `maintenance-release`; both trigger an immediate bundled release
after auto-merge. Other production updates wait for the scheduled release
train.

The Release train workflow runs every Monday, Wednesday and Friday, plus on
pushes to `main` and manual dispatches. Scheduled runs bundle all merged
`release-pending` pull requests into one patch release and do nothing when the
queue is empty. A push to `main` only releases immediately when a merged
`security-release` or `maintenance-release` pull request is waiting, so critical
production fixes and major production updates do not wait for the next
scheduled run. The script bumps the version once, updates all version markers,
`CHANGELOG.md` and `docs/release-notes.md`, commits and pushes the new tag, and
the normal Release workflow publishes the ZIP and checksum.

This automation requires one repository secret named `AUTOMATION_TOKEN` stored
in **both** Settings → Secrets and variables → **Actions** and **Dependabot**.
Use a fine-grained personal access token (or GitHub App token) limited to this
repository with these permissions:

- Contents: Read and write (push the release commit and tag)
- Pull requests: Read and write (labels and auto-merge)
- Issues: Read and write (pull request labels)
- Dependabot alerts: Read-only (CVSS lookup via `dependabot/fetch-metadata`)

Also enable Dependabot security updates and Allow auto-merge in the repository
settings, and protect `main` with CI as required status checks so auto-merge
waits for green tests. Without `AUTOMATION_TOKEN`, Dependabot pull requests are
still tested by CI but labeling, auto-merge and the release train skip with a
warning and a manual tag/release still works.

## DeckyHub readiness

DeckyHub reads the plugin ZIP attached to the latest public GitHub release. Keep
the package metadata in the ZIP current: `package.json` must carry
`"repository": "https://github.com/Cobesz/RecompDeck"`, `plugin.json` must keep
its `name`, `flags` and `publish` description/tags, and the release tag must be
`v<version>` matching `package.json` (also checked by the Release workflow before
publishing). The release must have one plugin ZIP whose name does not contain
`source`, alongside its `.sha256` checksum; the ZIP must contain `plugin.json`
and `package.json` at its root folder.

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
- The repository is public and the release has exactly one plugin ZIP asset plus
  its matching `.sha256` checksum.

## Local verification only

Local ZIPs are for verification, never for public distribution. Use the
`--output` option to avoid overwriting the release artifact:

```sh
python3 scripts/package_plugin.py --output /tmp/recompdeck-local.zip
```

Never attach personal logs, RecompLauncher data, ROMs, keys, saves or unsanitized
screenshots to a release.
