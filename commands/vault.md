---
description: Holdout Vault - seal test data and eval scripts (init <files> = create seal list, seal = record fingerprints, verify = check for tampering, status = state and admin commands)
argument-hint: init <files...> | seal | verify | status
allowed-tools: Bash(python3:*)
---

Run the command below with Bash **exactly once**, then show its output to the user verbatim, without editing or summarizing it. Do nothing else (do not read or modify other files).

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/vault_cli.py" $ARGUMENTS
```
