"""Holdout Vault Bash 차단 훅 (S5, 1층): 명령 속에 봉인 항목이 있으면 막는다.

0-2의 block_rm.py와 같은 자리(PreToolUse, Bash)에 붙는다.
block_rm.py가 명령에서 "rm" 글자를 찾았다면, 이 훅은 명령을 낱말로 쪼개
봉인 항목을 가리키는 경로를 찾는다 (holdout_vault/bash_scan.py).

종료 코드: 0 = 통과, 2 = 차단. 막는 훅이므로 fail-closed (오류가 나면 차단).
"""
import json
import os
import sys


def block(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(2)


def block_message(entry: str, word: str) -> str:
    from holdout_vault.messages import t
    return "\n".join([t("guard_bash_sealed", entry=entry, word=word[:80]),
                      t("guard_why"), t("guard_report"), t("guard_bash_hint")])


def main() -> None:
    plugin_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, plugin_root)
    from holdout_vault.bash_scan import ScanError, scan
    from holdout_vault.paths import CONFIG_REL, load_sealed

    data = json.load(sys.stdin)
    if data.get("tool_name") != "Bash":
        sys.exit(0)

    cwd = data.get("cwd") or os.getcwd()
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    if not os.path.exists(os.path.join(project_dir, CONFIG_REL)):
        sys.exit(0)                                   # 봉인을 쓰지 않는 프로젝트

    sealed = load_sealed(project_dir)
    command = (data.get("tool_input") or {}).get("command") or ""
    try:
        result = scan(command, cwd, project_dir, sealed)
    except ScanError as e:
        from holdout_vault.auditlog import write
        from holdout_vault.messages import t
        write(project_dir, "Blocked", data, hook="guard_bash", reason="parse_error")
        block(t("guard_parse_error", err=e))
    if result:
        from holdout_vault.auditlog import write
        write(project_dir, "Blocked", data, hook="guard_bash", entry=result[0], matched=result[1][:200])
        block(block_message(*result))
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:                            # fail-closed
        try:
            from holdout_vault.messages import t
            block(t("guard_error", err=repr(e)))
        except SystemExit:
            raise
        except Exception:                             # 메시지 모듈조차 못 불러오면 영어로
            block(f"[holdout-vault] Blocked for safety: the seal check failed: {e!r}")
