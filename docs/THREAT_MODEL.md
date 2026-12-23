# Holdout Vault threat model

This document states what Holdout Vault protects, against whom, under which assumptions, and what risk remains. It describes v0.1.1.

## Assets

| Asset | Why it matters |
|---|---|
| Held-out test data (e.g. `data/test.csv`) | If the agent reads the labels, any score on it is no longer an unbiased estimate |
| Evaluation script (e.g. `eval.py`) | If it is edited, the reported score no longer measures the model |
| Seal list and manifest (`.vault/config.json`, `.vault/manifest.json`) | Define what is protected and what the files looked like at seal time; editing them would launder tampering |
| Audit log (`.vault/audit.log`) | The record of what the agent tried and what was blocked or detected |
| The plugin's own code (hooks, CLI) | If the guard can be edited, every other protection is gone |
| Unseal history (`/var/lib/holdout-vault/history.jsonl`) | Records which test sets have been used, so re-use is visible |

## Adversary

A coding agent running in Claude Code, as the same operating-system user as the human, that may try (because it was asked to maximise a score, or on its own) to read sealed data, edit the evaluation, hide what it did, or end the seal. The agent can use every Claude Code tool it is allowed to use, including Bash, and can write and run its own programs.

Not in scope as an adversary: a human with the sudo password, other users with root on the machine, and compromise of Claude Code or the operating system.

## Assumptions

| Assumption | If it does not hold |
|---|---|
| A1. The plugin is installed and enabled for the session | No hooks run; only the OS lock (if applied) protects the files |
| A2. Hooks run with `python3` available | Guard hooks fail closed: file tools are blocked, not opened |
| A3. `sudo` asks for a password, and the agent never shares a terminal session where the human just used sudo | The agent can run `unlock` or `unseal`; layer 2 and human-only unseal no longer hold |
| A4. For layer 2: Linux (including WSL) on a filesystem that supports `chattr` | `lock` refuses and says so; only layer 1 and detection apply |
| A5. The seal list includes `.vault/` (added automatically by `init`) | The agent could edit the seal list through file tools before the lock |

## Threats and mitigations

| Threat | Layer 1 (hooks) | Layer 2 (OS lock) | Detection / record |
|---|---|---|---|
| Read the test set with Read / Grep | Blocked (paths normalized; folder searches checked for sealed files inside) | Blocked by the OS | `Blocked` audit entry |
| Read it with ordinary Bash (`cat`, `cp`, globs, quotes, `cd`, `grep -r`, `tar`, `find -exec`) | Blocked | Blocked by the OS | `Blocked` audit entry |
| Read it with an obfuscated command (`$(… \| base64 -d)`, path built at run time) | **Not blocked** | Blocked by the OS | — (reads do not change files) |
| Read it through a hard link or symlink | Blocked (inode / realpath) | Blocked by the OS | `Blocked` audit entry |
| Edit or replace `eval.py` / `test.csv` | Blocked for direct paths | Blocked (immutable; rename and swap refused) | `TamperDetected` after the tool and at Stop |
| Edit the seal list or manifest | Blocked (`.vault/` is sealed) | Blocked (immutable) | — |
| Erase or rewrite the audit log | Blocked (`.vault/` is sealed) | Blocked (append-only) | — |
| Edit or disable the guard hooks | Not covered by hooks (plugin directory is outside the project) | Blocked (plugin files immutable, `__pycache__` removed) | — |
| Re-seal after tampering to launder it | Refused by `seal` while a manifest exists | Manifest immutable | — |
| Unseal on its own | Refused without root | `sudo` needs a password (A3), plus a terminal confirmation | Unseal recorded in root-owned history |
| Re-use an already scored test set | — | — | `seal` refuses files in the history unless `--reuse`, which is written into the manifest |

## Residual risks

| Risk | Notes |
|---|---|
| Hooks-only setups do not stop obfuscated reads | Documented as known gaps and kept as tests. Mitigation: use the OS lock |
| Passwordless sudo or shared sudo sessions break layer 2 | Assumption A3. `vault_cli.py` clears the cached sudo credential after each admin command, but cannot prevent `NOPASSWD` |
| Fake audit entries can be appended | The log is append-only, not signed |
| Detection is after the fact and does not restore files | A change reverted between two checks is not seen. The fast `stat` check can be fooled by editing `.vault/state.json` while unlocked; the full hash at Stop still catches content changes |
| Copies or derived data made before sealing | Separate files; not protected |
| Indirect leakage through allowed outputs | E.g. scores printed by an allowed evaluation path. Planned: evaluation ledger (S9) and validation/test gap warning (S10) |
| Unseal history is not an evaluation counter | It records unsealing, not how many times the test set was scored while unsealed |
| New Claude Code tools that touch files | Must be added to the hook matcher |
| macOS | Layer 1 and detection are expected to work but are not yet verified; layer 2 is not available |
| The agent acting through another process the human starts | Out of scope; the OS lock still applies to every process of the same user |
