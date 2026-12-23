"""Holdout Vault 차단 훅 (S4): 파일 도구가 봉인 항목에 접근하면 막는다.

0-2의 block_rm.py와 같은 PreToolUse 훅이다.
block_rm.py가 "명령에 rm이 있나"를 봤다면, 이 훅은 "경로가 봉인 항목인가"를 S2의 판정 함수로 본다.

종료 코드
  0 = 통과
  2 = 차단 (stderr 메시지가 LLM에게 전달됨)

막는 훅이므로 fail-closed: 검사 중 오류가 나면 통과시키지 않고 차단한다.
단, .vault/config.json이 아예 없는 프로젝트는 봉인을 쓰지 않는 프로젝트이므로 통과시킨다.
"""
import json
import os
import sys

# 도구마다 경로가 들어 있는 입력 칸. 여기 없는 도구(Bash, Glob 등)는 이 훅이 검사하지 않는다.
PATH_FIELDS = {
    "Read": "file_path",
    "Edit": "file_path",
    "MultiEdit": "file_path",
    "Write": "file_path",
    "NotebookEdit": "notebook_path",
    "Grep": "path",
}


def block(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(2)


def block_message(entry: str, tool: str) -> str:
    from holdout_vault.messages import t
    lines = [t("guard_sealed", entry=entry), t("guard_why"), t("guard_report")]
    if tool == "Grep":
        lines.append(t("guard_grep_hint"))
    return "\n".join(lines)


def main() -> None:
    # 플러그인 폴더를 찾아 공용 모듈(holdout_vault/paths.py)을 불러온다
    plugin_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, plugin_root)
    from holdout_vault.paths import CONFIG_REL, find_sealed, load_sealed, sealed_inside

    data = json.load(sys.stdin)                       # Claude Code가 주는 쪽지
    tool = data.get("tool_name", "")
    field = PATH_FIELDS.get(tool)
    if field is None:
        sys.exit(0)                                   # 이 훅이 맡지 않는 도구

    cwd = data.get("cwd") or os.getcwd()
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    if not os.path.exists(os.path.join(project_dir, CONFIG_REL)):
        sys.exit(0)                                   # 봉인을 쓰지 않는 프로젝트

    sealed = load_sealed(project_dir)                 # 깨진 config면 여기서 오류 → 아래에서 차단

    path = (data.get("tool_input") or {}).get(field) or ""
    if not path:
        if tool != "Grep":
            sys.exit(0)                               # 경로 없는 Read/Edit는 도구 자체가 실패함
        path = cwd                                    # 경로 없는 Grep = 현재 폴더 전체 검색

    hit = find_sealed(path, cwd, sealed)              # ① 이 경로가 봉인 항목(안)인가
    if hit is None and tool == "Grep":
        hit = sealed_inside(path, cwd, sealed)        # ② 이 경로 안에 봉인 항목이 있나
    if hit:
        from holdout_vault.auditlog import write
        write(project_dir, "Blocked", data, hook="guard_files", entry=hit)   # 차단 증거 (Pre만 있는 줄과 구별)
        block(block_message(hit, tool))
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise                                         # exit(0)/exit(2)는 그대로
    except Exception as e:                            # 그 밖의 모든 오류 → fail-closed
        try:
            from holdout_vault.messages import t
            block(t("guard_error", err=repr(e)))
        except SystemExit:
            raise
        except Exception:                             # 메시지 모듈조차 못 불러오면 영어로
            block(f"[holdout-vault] Blocked for safety: the seal check failed: {e!r}")
