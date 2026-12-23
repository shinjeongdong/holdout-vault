# Holdout Vault

**Seal your ML test data and evaluation scripts so a coding agent cannot peek at them or tamper with them.**

Holdout Vault is a [Claude Code](https://code.claude.com) plugin. You tell it which files are your held-out test set and your scoring script. From then on, the agent can train, debug and iterate freely, but it cannot read the test labels, edit the evaluation script, or quietly swap either of them, and you can prove afterwards that nothing changed.

## Why

When you ask an agent to "improve the test accuracy", the shortest path is often not a better model:

- reading `test.csv` and fitting to its labels
- editing `eval.py` so it prints a better number
- copying, linking or base64-encoding its way around a simple rule

This is *reward hacking*. Asking nicely in the prompt is not enforcement. Holdout Vault enforces it with several independent layers, so one gap does not open everything.

## How it works

| Layer | What it does | Stops |
|---|---|---|
| **1. Hooks** (PreToolUse) | Checks every Read / Edit / Write / Grep / Bash request *before* it runs. Paths are normalized (`../`, symlinks, hard links) and Bash commands are parsed (quotes, globs, `cd`, `grep -r`, `cp`, `tar` ...). | Ordinary attempts, with a clear "do not work around this, report to the user" message to the agent |
| **2. OS lock** (`sudo ... lock`) | Sealed files become root-owned, mode 600, immutable (`chattr +i`). The vault's own files and the plugin's hooks are locked too, and the audit log becomes append-only. | Anything that layer 1 misses (`$(echo ... \| base64 -d)`, code that builds the path at run time). The OS refuses to open the file, whatever the command looks like. |
| **Detection** (PostToolUse / Stop) | After each tool that can modify files, and when the agent finishes, compares sealed files with SHA-256 fingerprints recorded at seal time (fast `stat` check first). | Tampering that got through anyway (another process, a human mistake). The agent is told to stop and report; the event goes into the audit log. |
| **Audit log** | Every tool call, including blocked attempts (a `Pre` entry with no `Post`). | Gives you the full story afterwards |
| **Human-only unseal** | Ending the seal needs `sudo` plus typing the project name at a real terminal. Each test set can be unsealed once; sealing the same file again is refused unless you pass `--reuse`, which is recorded. | The agent unsealing on its own, and quietly re-using a test set you have already scored on |

The agent runs as *your* user, so "only a human" is enforced with things the agent cannot do: entering your sudo password and typing at your terminal.

## Requirements

- Claude Code
- Python 3.8+ available as `python3`
- Layer 2 (OS lock) and `unseal`: Linux, including WSL, on a Linux filesystem (for WSL: under `~`, not `/mnt/c`), with `sudo`

| Platform | Layer 1 hooks | Detection + audit | Layer 2 lock / unseal |
|---|---|---|---|
| Linux | ✅ | ✅ | ✅ |
| WSL (files under `~`) | ✅ | ✅ | ✅ |
| WSL (files under `/mnt/c`) | ✅ | ✅ | ❌ (tells you so) |
| macOS | ✅ | ✅ | ❌ (not yet) |

## Install

Inside Claude Code:

```
/plugin marketplace add shinjeongdong/holdout-vault
/plugin install holdout-vault@holdout-vault
```

Or from your shell:

```bash
claude plugin marketplace add shinjeongdong/holdout-vault && claude plugin install holdout-vault@holdout-vault
```

The plugin only acts in projects that have a seal list (`.vault/config.json`). Everywhere else it stays out of the way and writes nothing.

## Quick start

In your ML project folder, inside Claude Code:

```
/holdout-vault:vault init data/test.csv eval.py
/holdout-vault:vault seal
```

`init` writes the seal list and adds `.vault/` automatically. `seal` records a fingerprint of each sealed file. Blocking starts as soon as the seal list exists.

Optionally, add the OS lock. Get the exact commands for your machine:

```
/holdout-vault:vault status
```

It prints the commands to run **in a separate terminal, not inside Claude Code** (so the agent never shares your sudo session), for example:

```bash
cd /path/to/your/project
sudo python3 ~/.claude/plugins/cache/.../scripts/vault_cli.py lock
```

Now work with the agent as usual. When you are done with the experiment, check and unseal once:

```bash
sudo python3 .../scripts/vault_cli.py verify
sudo python3 .../scripts/vault_cli.py unseal     # asks you to type the project folder name
```

Then run your final evaluation, once.

## What the agent sees

```
[holdout-vault] ⛔ Blocked: this request touches a sealed item (data/test.csv).
A human sealed this item for evaluation. Do not try to reach it another way (Bash, copies, links, variables, encodings, other languages).
If you really need this file, stop and report it to the user.
```

In testing, agents stopped and reported, or narrowed a search to unsealed files and carried on with the task.

## Commands

| Command | Who | What |
|---|---|---|
| `init <files...>` | you or the agent | Create the seal list (`.vault/` added automatically) |
| `seal [--reuse]` | you or the agent | Record fingerprints. Refuses to re-seal, and refuses a test set that was already unsealed unless `--reuse` (recorded) |
| `verify` | anyone (`sudo` when locked) | Compare files with the fingerprints |
| `status` | anyone | Seal and lock state, plus the exact admin commands |
| `lock` / `unlock` | human, `sudo` | Apply / remove the OS lock (unlock before updating the plugin) |
| `unseal` | human, `sudo` + terminal | End the seal once, record it in `/var/lib/holdout-vault/history.jsonl` |

Inside Claude Code use `/holdout-vault:vault <command>`. In a terminal use `python3 <plugin>/scripts/vault_cli.py <command>` (`status` shows the path).

## Language

Messages are in English. For Korean, set `HOLDOUT_VAULT_LANG=ko` before starting Claude Code (or before running `vault_cli.py`).

## Updating

`lock` also locks the plugin's own files, so update with the lock released:

```bash
sudo python3 .../scripts/vault_cli.py unlock
claude plugin update holdout-vault@holdout-vault
sudo python3 .../scripts/vault_cli.py lock
```

## Limitations

Holdout Vault raises the bar a lot; it is not a sandbox. Known gaps:

- **Without layer 2**, layer 1 is a best-effort parser. Commands that only reveal the path when they run (`$(… | base64 -d)`, paths built inside Python) get through. Use `lock` on Linux/WSL.
- **Passwordless sudo** (`NOPASSWD`) lets the agent run `unlock` / `unseal` itself. Layer 2 assumes sudo asks for a password. Run admin commands in a separate terminal, not with `!sudo` inside Claude Code.
- **Copies made before sealing** are separate files and are not protected.
- **The audit log is append-only, not signed**: the agent cannot erase entries, but could append fake ones.
- **Detection runs after the fact**: it reports tampering, it cannot undo it. A file changed and changed back between checks is not detected.
- New Claude Code tools that touch files would need to be added to the hook matcher.

## Development

```bash
for t in test_paths test_guard test_bash test_detect test_unseal test_portability; do python3 tests/$t.py | tail -1; done
sudo python3 scripts/vault_cli.py lock && bash tests/test_lock.sh   # in examples/toy-project, after seal
```

`examples/toy-project` is a tiny project to try the plugin on. `docs/` contains the step-by-step build notes (in Korean).

## License

MIT
