#!/usr/bin/env python3
"""Holdout Vault 감사 로그 훅 (S1).

PreToolUse·PostToolUse 때마다 도구 호출 정보를 프로젝트의 .vault/audit.log 끝에 한 줄(JSON)씩 덧붙인다.
관찰 전용이므로 절대 막지 않는다. 오류가 나도 종료 코드 0으로 끝낸다 (fail-open).
"""
import json
import os
import sys
from datetime import datetime, timezone

MAX_LEN = 2000  # 아주 긴 값(파일 내용, 명령 출력)은 잘라서 기록


def shorten(value):
    """긴 문자열은 앞부분만 남긴다. dict 안의 문자열도 각각 자른다."""
    if isinstance(value, str):
        if len(value) <= MAX_LEN:
            return value
        return value[:MAX_LEN] + f"…(+{len(value) - MAX_LEN} chars)"
    if isinstance(value, dict):
        return {k: shorten(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shorten(v) for v in value]
    return value


def build_record(event: dict) -> dict:
    """훅 입력 JSON에서 감사 로그 한 줄을 만든다."""
    hook_event = event.get("hook_event_name")
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "event": hook_event,                      # PreToolUse(시도) / PostToolUse(실행 완료)
        "session_id": event.get("session_id"),    # 어느 세션인가
        "tool_use_id": event.get("tool_use_id"),  # Pre와 Post를 짝짓는 번호
        "tool_name": event.get("tool_name"),      # 어떤 도구인가
        "tool_input": shorten(event.get("tool_input")),  # 무엇을 대상으로 했나
    }
    if hook_event == "PostToolUse":
        record["tool_response"] = shorten(event.get("tool_response"))  # 실행 결과
    return record


def log_path(event: dict) -> str:
    """로그는 플러그인 폴더가 아니라 실험 중인 프로젝트의 .vault/ 에 남긴다."""
    project = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    return os.path.join(project, ".vault", "audit.log")


def main() -> None:
    try:
        sys.stdin.reconfigure(encoding="utf-8")
        event = json.load(sys.stdin)
        path = log_path(event)
        # 봉인을 쓰는 프로젝트(.vault/config.json이 있거나 개봉 기록이 있는 곳)에서만 기록한다.
        # 플러그인은 모든 프로젝트에서 돌기 때문에, 그러지 않으면 아무 프로젝트에나 .vault/를 만들고
        # 도구 결과(파일 내용 등)를 남기게 된다.
        vault = os.path.dirname(path)
        if not (os.path.exists(os.path.join(vault, "config.json")) or os.path.isdir(os.path.join(vault, "unsealed"))):
            sys.exit(0)
        with open(path, "a", encoding="utf-8") as f:  # "a" = 끝에 덧붙이기 (덮어쓰지 않음)
            f.write(json.dumps(build_record(event), ensure_ascii=False) + "\n")
    except Exception as e:
        # 관찰 훅은 실험을 멈추면 안 된다 → 경고만 남기고 통과 (fail-open)
        try:
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            from holdout_vault.messages import t
            print(t("audit_error", err=e), file=sys.stderr)
        except Exception:
            print(f"[holdout-vault] failed to write the audit log: {e}", file=sys.stderr)
    sys.exit(0)


if __name__ == "__main__":
    main()
