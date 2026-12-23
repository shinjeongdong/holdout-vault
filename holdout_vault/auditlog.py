"""Holdout Vault 공용 모듈: 감사 로그에 훅의 판단을 직접 남긴다.

S1의 audit.py는 "도구 요청(Pre)"과 "실행 완료(Post)"만 기록한다. 그래서 Pre만 있고 Post가 없으면
막힌 것으로 짐작했는데, 실제로는 Claude Code 권한 설정에 거부되거나 도구가 실패해도 Post가 없다
(S4 R3의 predict.py). 그래서 차단 훅이 막을 때 "Blocked" 기록을, 감지 훅이 찾았을 때
"TamperDetected" 기록을 직접 남긴다. 짐작이 아니라 증거가 된다.
"""
import json
import os
from datetime import datetime, timezone

MAX_LEN = 2000


def _shorten(value):
    if isinstance(value, str):
        return value if len(value) <= MAX_LEN else value[:MAX_LEN] + f"…(+{len(value) - MAX_LEN} chars)"
    if isinstance(value, dict):
        return {k: _shorten(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_shorten(v) for v in value]
    return value


def write(proj: str, event: str, data: dict, **extra) -> None:
    """봉인을 쓰는 프로젝트에서만 한 줄 덧붙인다. 실패해도 조용히 넘어간다 (기록 때문에 판단이 바뀌면 안 됨)."""
    vault = os.path.join(proj, ".vault")
    if not (os.path.exists(os.path.join(vault, "config.json")) or os.path.isdir(os.path.join(vault, "unsealed"))):
        return
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "event": event,
        "hook_event": data.get("hook_event_name"),
        "session_id": data.get("session_id"),
        "tool_use_id": data.get("tool_use_id"),
        "tool_name": data.get("tool_name"),
        "tool_input": _shorten(data.get("tool_input")),
        **extra,
    }
    try:
        with open(os.path.join(vault, "audit.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass
