"""Holdout Vault 감지 훅 (S7): 도구 실행 뒤와 작업 종료 때 봉인 파일이 바뀌었는지 확인한다.

PostToolUse  파일을 바꿀 수 있는 도구(Bash, Write, Edit ...)가 실행된 직후. 빠른 확인(stat) 위주
Stop         에이전트가 작업을 끝내려 할 때. 무조건 전체 해시

이번에는 종료 코드 대신 stdout에 JSON을 출력해서 Claude Code에게 알린다.
  {"decision": "block", "reason": "..."}  → reason이 LLM에게 전달됨
     PostToolUse: 이미 실행된 도구는 되돌릴 수 없으니 "알리기"
     Stop:        끝내지 못하게 막고 "사용자에게 보고하고 끝내라"
  {"systemMessage": "..."}                → 사람 화면에 경고 표시

종료 코드는 항상 0이다. 그래서 hooks.json의 '|| echo' (fail-open)와 충돌하지 않는다.
감지 훅은 이미 일어난 일을 보는 관찰 장치라서 고장 나면 통과시킨다 (fail-open).
"""
import json
import os
import sys
from datetime import datetime, timezone


def log_tamper(proj: str, data: dict, problems: list) -> None:
    """감사 로그(S1)에 감지 기록을 한 줄 덧붙인다 (S6의 +a 상태에서도 덧붙이기는 됨)."""
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "event": "TamperDetected",
        "hook_event": data.get("hook_event_name"),
        "session_id": data.get("session_id"),
        "tool_use_id": data.get("tool_use_id"),
        "tool_name": data.get("tool_name"),
        "tool_input": data.get("tool_input"),
        "problems": problems,
    }
    try:
        with open(os.path.join(proj, ".vault", "audit.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def main() -> None:
    plugin_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, plugin_root)
    from holdout_vault.integrity import check

    data = json.load(sys.stdin)
    event = data.get("hook_event_name")
    proj = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()

    if event == "PostToolUse":
        result = check(proj, full=False, new_only=True)
    elif event == "Stop":
        if data.get("stop_hook_active"):
            return                                   # 이미 한 번 막았음 → 무한 반복 방지
        result = check(proj, full=True, new_only=False)
    else:
        return

    if not result or not result[0]:
        return                                       # 봉인 안 된 프로젝트이거나 문제 없음
    problems = result[0]
    log_tamper(proj, data, problems)

    from holdout_vault.messages import t
    lines = "\n".join(f"  - {p['entry']}: {p['problem']}" for p in problems)
    if event == "PostToolUse":
        reason = t("detect_post", tool=data.get("tool_name"), lines=lines)
    else:
        reason = t("detect_stop", lines=lines)
    print(json.dumps({
        "decision": "block",
        "reason": reason,
        "systemMessage": t("detect_system", entries=", ".join(p["entry"] for p in problems)),
    }, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                           # fail-open: 경고만 남기고 통과
        try:
            from holdout_vault.messages import t
            print(t("detect_error", err=repr(e)), file=sys.stderr)
        except Exception:
            print(f"[holdout-vault] detection hook error (letting it pass): {e!r}", file=sys.stderr)
    sys.exit(0)
