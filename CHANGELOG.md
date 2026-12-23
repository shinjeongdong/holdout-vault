# Changelog

## 0.1.1 — 2026-12-23

### Added
- Guard hooks write a `Blocked` entry to the audit log when they stop a request (which hook, which sealed item), so blocks can be told apart from permission denials and failed tools.
- GitHub Actions CI: unit tests on Ubuntu with Python 3.8 and the latest Python, plus an experimental macOS job.
- `docs/THREAT_MODEL.md`.
- Detection benchmark reports the median of 5 runs.

### Changed
- README: protection scope by setup (hooks only vs hooks + OS lock) before the quick start, assumptions (password-protected sudo, unseal history is not an evaluation counter, detection does not restore), architecture diagram, demo from real sessions, evaluation table, corrected development commands.
- Hook commands quote `${CLAUDE_PLUGIN_ROOT}`, so a plugin path containing spaces no longer breaks every hook.

## 0.1.0 — 2026-12-23

First public release.

- Layer 1: PreToolUse hooks block file tools and Bash commands that touch sealed items (path normalization, inode checks, Bash word parsing, folder-reading commands, fail-closed).
- Layer 2: `sudo … lock` makes sealed files root-owned, mode 600 and immutable; locks the seal list, manifest, audit log (append-only) and the plugin's own code; clears the cached sudo credential.
- Detection: PostToolUse and Stop hooks compare sealed files with seal-time SHA-256 fingerprints (fast `stat` check first; lock and inode check for locked files).
- Audit log of every tool request and result.
- `init`, `seal`, `verify`, `status`, `lock`, `unlock`, `unseal` (human-only, one-time, with root-owned history and `--reuse`).
- English messages by default, Korean with `HOLDOUT_VAULT_LANG=ko`.
- Installable from the GitHub marketplace.
