# Security policy

## Report a vulnerability

Do not put vulnerability details or proof-of-concept material in an issue or pull
request. If the repository is public and has GitHub private vulnerability
reporting enabled, use **Security and quality → Report a vulnerability**.

If that option isn't available, ask a maintainer you can already contact for a
private channel. If you must use an issue for that request, say only that you're
asking for a private security contact. Don't name the affected component,
describe symptoms, or attach anything. Wait for a private channel before sharing
details.

In your private report, include the affected plugin version or commit, the
RecompLauncher version if relevant, OS, Decky Loader version and the impact. Do
not send ROMs, keys, saves, account files, tokens, local paths, or unsanitized
logs. Redact personal details from any necessary excerpt.

## What to report

Report issues with the plugin, its package, download verification, archive or disc
extraction, `library.json` writes, or setup execution. If you aren't sure whether
a problem is in RecompDeck or in a release profile, say so.

RecompDeck executes the `prepare` step from a release profile and writes into
RecompLauncher's library folder. Only install recomps you trust, keep backups of
important data, and remember that running RecompLauncher or a game blocks writes.

See the [user guide](docs/user-guide.md#what-recompdeck-writes) for what
RecompDeck reads and writes.
