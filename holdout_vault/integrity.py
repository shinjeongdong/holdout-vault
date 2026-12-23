"""Holdout Vault 공용 모듈: 봉인 파일 변조 확인 (S7).

두 가지 확인
  빠른 확인: 파일을 열지 않고 stat(크기, 수정 시각, 변경 시각, inode)만 비교. 같으면 해시를 건너뜀
  전체 확인: 장부의 해시와 지금 해시를 비교 (S3 verify와 같음)

잠긴 파일(S6: 주인 root, 600)은 내용을 읽을 수 없고, 에이전트가 바꿀 수도 없다.
그래서 내용 대신 "잠금이 그대로인가 (바꿔치기 안 됐나)"만 확인한다.
"""
import hashlib
import json
import os
import stat

MANIFEST_REL = os.path.join(".vault", "manifest.json")
STATE_REL = os.path.join(".vault", "state.json")     # 빠른 확인의 기준 (해시로 확인된 마지막 stat)


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def stat_key(st) -> list:
    """파일을 열지 않고 얻는 지문 대용. ctime은 사용자가 되돌릴 수 없어서 mtime 조작도 잡힌다."""
    return [st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino]


def is_locked(st) -> bool:
    return st.st_uid == 0 and stat.S_IMODE(st.st_mode) == 0o600


def _load(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def describe(desc: dict) -> str:
    """문제 코드를 지금 언어의 문장으로 (holdout_vault/messages.py)."""
    from holdout_vault.messages import t
    if desc["code"] == "changed":
        return t("p_changed", old=desc["old"], new=desc["new"])
    return t("p_" + desc["code"])


def check(proj: str, full: bool = False, new_only: bool = False):
    """봉인 파일을 확인한다.

    full=True    빠른 확인을 건너뛰고 무조건 해시 (Stop에서 사용)
    new_only=True 이미 경고한 변화는 다시 보고하지 않음 (도구마다 같은 경고가 쏟아지지 않게)

    돌려주는 값: (문제 목록, 해시를 계산한 파일 수). 봉인 안 된 프로젝트면 None.
    문제 하나 = {"entry": 항목, "problem": 설명}
    """
    manifest = _load(os.path.join(proj, MANIFEST_REL), None)
    if not manifest:
        return None
    state_path = os.path.join(proj, STATE_REL)
    state = _load(state_path, {})
    new_state, problems, hashed = {}, [], 0

    for entry, info in manifest.get("files", {}).items():
        path = os.path.join(proj, entry)
        prev = state.get(entry, {})
        try:
            st = os.stat(path)
        except FileNotFoundError:
            key = "missing"
            desc = {"code": "missing"}
        else:
            key = stat_key(st)
            desc = None
            if is_locked(st):
                # 잠금 모드 (Q2): 내용은 못 읽지만 바꿀 수도 없음 → 바꿔치기만 확인
                locked_ino = prev.get("locked_ino")
                if locked_ino is not None and locked_ino != st.st_ino:
                    desc = {"code": "swapped"}
                new_state[entry] = {"locked_ino": st.st_ino, "warned": prev.get("warned")}
                if desc is None:
                    continue
            elif not full and prev.get("ok") and prev.get("stat") == key:
                new_state[entry] = prev                      # 빠른 확인 통과 → 해시 건너뜀 (Q1)
                continue
            else:
                try:
                    hashed += 1
                    same = sha256_of(path) == info["sha256"]
                except PermissionError:
                    desc = {"code": "unreadable"}
                else:
                    if same:
                        new_state[entry] = {"stat": key, "ok": True}
                        continue
                    desc = {"code": "changed", "old": info["size"], "new": st.st_size}

        # 여기까지 왔으면 문제가 있음
        already = prev.get("warned") == key
        new_state[entry] = {"stat": key, "ok": False, "warned": key}
        if new_only and already:
            continue
        problems.append({"entry": entry, **desc, "problem": describe(desc)})

    try:
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(new_state, f)
    except OSError:
        pass                                                 # 잠긴 .vault 등: 기준을 못 남겨도 확인 자체는 됨
    return problems, hashed
