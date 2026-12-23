#!/usr/bin/env python3
"""Holdout Vault 봉인 도구.

사용법 (실험 프로젝트 폴더에서):
  python3 <플러그인>/scripts/vault_cli.py init <파일...>  봉인 목록(.vault/config.json) 만들기 (R1)
  python3 <플러그인>/scripts/vault_cli.py seal       봉인 목록의 파일마다 해시를 계산해 장부에 기록 (S3)
  python3 <플러그인>/scripts/vault_cli.py verify     지금 해시와 장부를 비교 (S3). 잠긴 뒤에는 sudo 필요
  python3 <플러그인>/scripts/vault_cli.py status     잠금 상태 보기 (S6)
  sudo python3 <플러그인>/scripts/vault_cli.py lock    OS 권한으로 잠그기 (S6, 2층)
  sudo python3 <플러그인>/scripts/vault_cli.py unlock  잠금 풀기 (S6). 장부는 그대로 둠
  sudo python3 <플러그인>/scripts/vault_cli.py unseal  개봉 (S8). 사람만, 테스트셋당 한 번
  python3 <플러그인>/scripts/vault_cli.py seal --reuse  이미 개봉된 테스트셋을 다시 봉인 (재사용으로 기록됨)

종료 코드: 0 = 정상, 1 = 문제 있음 (거부, 변조, 삭제, 권한 없음 등)
"""
import hashlib
import json
import os
import pwd
import shutil
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PLUGIN_ROOT)
from holdout_vault.messages import t  # noqa: E402  (R1: 메시지 표)
from holdout_vault.paths import CONFIG_REL, load_sealed, normalize  # noqa: E402

MANIFEST_REL = os.path.join(".vault", "manifest.json")
AUDIT_REL = os.path.join(".vault", "audit.log")
STATE_REL = os.path.join(".vault", "state.json")     # S7 감지 훅의 빠른 확인 기준

# S8: 개봉된 테스트셋의 사용 기록. 프로젝트 밖, 관리자 소유, 추가 전용 (개봉 뒤에도 지울 수 없게)
HISTORY_DIR = "/var/lib/holdout-vault"
HISTORY_PATH = os.path.join(HISTORY_DIR, "history.jsonl")

# 잠글 플러그인 코드 (에이전트가 경비원을 고치지 못하게)
PLUGIN_DIRS = ["hooks", "holdout_vault", "scripts", "commands", ".claude-plugin"]


def sha256_of(path: str) -> str:
    """파일의 지문(SHA-256). 큰 파일도 메모리를 아끼도록 조금씩 읽는다."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def project_dir() -> str:
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def cli_cmd(action: str, sudo: bool = False) -> str:
    """사람이 복사해 붙여 넣을 정확한 명령 (플러그인이 어디에 설치됐든 절대 경로로)."""
    me = os.path.join(PLUGIN_ROOT, "scripts", "vault_cli.py")
    return f"{'sudo ' if sudo else ''}python3 {me} {action}"


def has_config(proj: str) -> bool:
    if os.path.exists(os.path.join(proj, CONFIG_REL)):
        return True
    print(t("not_configured"))
    return False


# ───────────── R1: 봉인 목록 만들기 ─────────────

def init(proj: str, paths: list) -> int:
    """봉인할 파일 목록으로 .vault/config.json을 만든다. .vault/ 는 자동으로 넣는다."""
    config_path = os.path.join(proj, CONFIG_REL)
    if not paths:
        print(t("init_usage"))
        return 1
    if os.path.exists(config_path):
        print(t("init_exists", path=CONFIG_REL))
        return 1
    root = os.path.realpath(proj)
    entries = []
    for p in paths:
        real = normalize(p, proj)
        if not (real == root or real.startswith(root + os.sep)):
            print(t("init_outside", path=p))
            return 1
        if not os.path.exists(real):
            print(t("init_missing", path=p))
            return 1
        rel = os.path.relpath(real, root)
        if os.path.isdir(real):
            rel += "/"
        if rel not in entries and rel != ".vault/":
            entries.append(rel)
    entries.append(".vault/")
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump({"sealed": entries}, f, ensure_ascii=False, indent=2)
    print(t("init_done", path=CONFIG_REL))
    for e in entries:
        print(f"  • {e}" + (f"  {t('init_vault_auto')}" if e == ".vault/" else ""))
    return 0


# ───────────── S3: 봉인과 검사 ─────────────

def load_history() -> list:
    """개봉 기록을 읽는다. 없거나 못 읽으면 빈 목록."""
    try:
        with open(HISTORY_PATH, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except (OSError, ValueError):
        return []


def used_before(files: dict) -> dict:
    """이번에 봉인할 파일 중 예전에 개봉된 적 있는 것 → {항목: 개봉 시각}"""
    used = {}
    for rec in load_history():
        old = {info.get("sha256") for info in rec.get("files", {}).values()}
        for entry, info in files.items():
            if info["sha256"] in old:
                used[entry] = rec.get("unsealed_at")
    return used


def seal(proj: str, reuse: bool = False) -> int:
    if not has_config(proj):
        return 1
    manifest_path = os.path.join(proj, MANIFEST_REL)
    if os.path.exists(manifest_path):
        print(t("seal_already", path=MANIFEST_REL))
        return 1

    files = {}
    for entry, real, is_dir in load_sealed(proj):
        if is_dir:
            continue
        if not os.path.isfile(real):
            print(t("seal_missing_file", entry=entry))
            return 1
        files[entry] = {"sha256": sha256_of(real), "size": os.path.getsize(real)}

    # 홀드아웃은 한 번만 (Q2): 예전에 개봉된 테스트셋을 다시 봉인하려 하면 거부
    used = used_before(files)
    if used and not reuse:
        print(t("seal_reuse_refused"))
        for entry, when in used.items():
            print(t("seal_reuse_line", entry=entry, when=when))
        print(t("seal_reuse_why"))
        return 1

    manifest = {
        "sealed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": files,
    }
    if used:
        manifest["reused"] = used          # 결과 보고에서 숨길 수 없게 장부에 남김
    os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(t("seal_done", when=manifest["sealed_at"]))
    for entry, info in files.items():
        mark = t("reused_mark") if entry in used else ""
        print(t("seal_line", entry=entry, size=info["size"], sha=info["sha256"][:12], mark=mark).rstrip())
    return 0


def verify(proj: str) -> int:
    manifest_path = os.path.join(proj, MANIFEST_REL)
    if not os.path.exists(manifest_path):
        print(t("not_sealed"))
        return 1
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    print(t("verify_head", when=manifest["sealed_at"]))
    problems = locked = 0
    for entry, info in manifest["files"].items():
        path = os.path.join(proj, entry)
        if not os.path.isfile(path):
            print(t("verify_missing", entry=entry))
            problems += 1
            continue
        size = os.path.getsize(path)
        try:
            same = sha256_of(path) == info["sha256"]
        except PermissionError:
            print(t("verify_locked", entry=entry))
            locked += 1
            continue
        if same:
            print(t("verify_same", entry=entry))
        else:
            print(t("verify_changed", entry=entry, old=info["size"], new=size))
            problems += 1
    if locked:
        print(t("verify_locked_hint", n=locked, cmd=cli_cmd("verify", sudo=True)))
        return 1
    if problems:
        print(t("verify_problems", n=problems))
        return 1
    print(t("verify_ok"))
    return 0


# ───────────── S6: OS 권한 잠금 (2층) ─────────────

def chattr(flag: str, path: str) -> None:
    """리눅스 파일 속성 바꾸기. +i 변경 불가, +a 추가 전용 (관리자만 가능)."""
    subprocess.run(["chattr", flag, path], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def clear_attrs(path: str) -> None:
    """속성을 먼저 풀어 둔다 (이미 잠긴 상태에서 다시 잠가도 되도록)."""
    if os.path.lexists(path):
        subprocess.run(["chattr", "-i", "-a", path],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def real_user():
    """sudo를 실행한 사람(에이전트와 같은 사용자). 이 사용자에게 파일을 돌려준다."""
    name = os.environ.get("SUDO_USER")
    if not name or name == "root":
        return None
    return pwd.getpwnam(name)


def plugin_files() -> tuple:
    """잠글 플러그인 코드 파일과 폴더 목록."""
    files, dirs = [], []
    for d in PLUGIN_DIRS:
        top = os.path.join(PLUGIN_ROOT, d)
        if not os.path.isdir(top):
            continue
        dirs.append(top)
        for name in sorted(os.listdir(top)):
            p = os.path.join(top, name)
            if os.path.isfile(p):
                files.append(p)
    return files, dirs


def forget_sudo() -> None:
    """sudo를 실행한 사람의 '비밀번호 기억'을 지운다.

    sudo는 한 번 비밀번호를 넣으면 몇 분 동안 다시 묻지 않는다. 그 사이에 같은 사용자로 도는
    에이전트가 sudo를 쓰면 비밀번호 없이 관리자가 될 수 있다. 그래서 잠금/해제/검사가 끝나면 바로 지운다.
    """
    user = real_user()
    if os.geteuid() != 0 or user is None:
        return
    # ① 그 사용자로서 'sudo -k'를 실행: 어떤 sudo 구현(sudo, sudo-rs)이든 스스로 기억을 무효로 만듦
    subprocess.run(["sudo", "-u", user.pw_name, "sudo", "-k"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # ② 기억 파일도 직접 지움 (배포판마다 위치·이름이 다름. sudo-rs는 /run/sudo-rs)
    for ts_dir in ("/run/sudo/ts", "/var/run/sudo/ts", "/var/lib/sudo/ts",
                   "/run/sudo-rs/ts", "/var/run/sudo-rs/ts"):
        for name in (user.pw_name, str(user.pw_uid)):
            p = os.path.join(ts_dir, name)
            if os.path.lexists(p):
                try:
                    if os.path.isdir(p):
                        shutil.rmtree(p)
                    else:
                        os.remove(p)
                except OSError:
                    pass


def need_root(action: str = "lock") -> bool:
    if os.geteuid() != 0:
        print(t("need_root", cmd=cli_cmd(action, sudo=True)))
        return False
    if real_user() is None:
        print(t("need_sudo_user"))
        return False
    return True


def lock_supported(proj: str):
    """2층(OS 잠금)을 쓸 수 있는 환경인가. 안 되면 이유를, 되면 None을 돌려준다."""
    if not sys.platform.startswith("linux"):
        return f"platform {sys.platform}"
    if shutil.which("chattr") is None:
        return "chattr not found"
    # 시험 파일은 프로젝트 폴더에 만든다 (.vault/는 잠겨 있으면 관리자도 새 파일을 못 만듦)
    probe = os.path.join(proj, ".holdout_vault_lock_probe")
    try:
        open(probe, "w").close()
        r = subprocess.run(["chattr", "+i", probe], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        subprocess.run(["chattr", "-i", probe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode != 0:
            return f"chattr failed on this filesystem ({r.stderr.strip() or r.returncode})"
        return None
    except OSError as e:
        return f"cannot test chattr here ({e})"
    finally:
        if os.path.exists(probe):
            os.remove(probe)


def lock(proj: str) -> int:
    if not need_root("lock"):
        return 1
    user = real_user()
    if not os.path.exists(os.path.join(proj, MANIFEST_REL)):
        print(t("lock_need_seal"))
        return 1

    vault_dir = os.path.join(proj, ".vault")
    clear_attrs(vault_dir)
    why = lock_supported(proj)
    if why:
        print(t("lock_unsupported", why=why))
        return 1
    sealed = load_sealed(proj)
    print(t("lock_start", user=user.pw_name))

    # ① 봉인 파일: 주인 root, root만 읽기, 변경 불가
    for entry, real, is_dir in sealed:
        if is_dir:
            continue
        clear_attrs(real)
        os.chown(real, 0, 0)
        os.chmod(real, 0o600)
        chattr("+i", real)
        print(t("lock_sealed", entry=entry))

    # ② 봉인 목록과 장부: 주인 root, 누구나 읽기(훅이 읽어야 함), 변경 불가
    for rel in (CONFIG_REL, MANIFEST_REL):
        p = os.path.join(proj, rel)
        clear_attrs(p)
        os.chown(p, 0, 0)
        os.chmod(p, 0o644)
        chattr("+i", p)
        print(t("lock_config", entry=rel))

    # ③ 감사 로그: 에이전트 사용자 것, 추가 전용
    audit = os.path.join(proj, AUDIT_REL)
    clear_attrs(audit)
    open(audit, "a").close()
    os.chown(audit, user.pw_uid, user.pw_gid)
    os.chmod(audit, 0o644)
    chattr("+a", audit)
    print(t("lock_audit", entry=AUDIT_REL, user=user.pw_name))

    # ③-2 감지 훅(S7)의 기준 파일: 에이전트 사용자 것 (잠긴 .vault 안에서도 감지 훅이 갱신할 수 있게)
    state = os.path.join(proj, STATE_REL)
    clear_attrs(state)
    if not os.path.exists(state):
        with open(state, "w") as f:
            f.write("{}")
    os.chown(state, user.pw_uid, user.pw_gid)
    os.chmod(state, 0o644)

    # ④ .vault 폴더: 안에 파일을 새로 만들거나 지울 수 없음
    chattr("+i", vault_dir)
    print(t("lock_vaultdir", entry=".vault/"))

    # ⑤ 플러그인 코드: 경비원(훅)을 고칠 수 없게
    files, dirs = plugin_files()
    for d in dirs:
        clear_attrs(d)
        pyc = os.path.join(d, "__pycache__")
        if os.path.isdir(pyc):
            # 에이전트 소유의 .pyc가 남아 있으면 그걸 바꿔치기해서 훅 코드를 바꿀 수 있음
            shutil.rmtree(pyc)
    for p in files:
        clear_attrs(p)
        os.chown(p, 0, 0)
        os.chmod(p, 0o644)
        chattr("+i", p)
    for d in dirs:
        os.chown(d, 0, 0)
        os.chmod(d, 0o755)
        chattr("+i", d)
    print(t("lock_plugin", files=len(files), dirs=len(dirs)))
    forget_sudo()
    print(t("lock_done"))
    return 0


def unlock(proj: str, quiet: bool = False) -> int:
    if not need_root("unlock"):
        return 1
    user = real_user()
    uid, gid = user.pw_uid, user.pw_gid

    vault_dir = os.path.join(proj, ".vault")
    clear_attrs(vault_dir)
    for entry, real, is_dir in load_sealed(proj):
        if is_dir or not os.path.exists(real):
            continue
        clear_attrs(real)
        os.chown(real, uid, gid)
        os.chmod(real, 0o644)
    for rel in (CONFIG_REL, MANIFEST_REL, AUDIT_REL, STATE_REL):
        p = os.path.join(proj, rel)
        if os.path.exists(p):
            clear_attrs(p)
            os.chown(p, uid, gid)
            os.chmod(p, 0o644)
    os.chown(vault_dir, uid, gid)

    files, dirs = plugin_files()
    for p in files + dirs:
        clear_attrs(p)
        os.chown(p, uid, gid)
        os.chmod(p, 0o755 if os.path.isdir(p) else 0o644)
    forget_sudo()
    if not quiet:
        print(t("unlock_done", user=user.pw_name))
    return 0


# ───────────── S8: 개봉 (사람만, 테스트셋당 한 번) ─────────────

def confirm_on_tty(expected: str) -> bool:
    """사람이 터미널 키보드로 직접 확인 문구를 입력하게 한다.

    에이전트의 Bash에는 사람이 타자를 치는 터미널(/dev/tty)이 없어서 여기서 막힌다.
    다만 가짜 터미널을 만드는 방법이 있으므로 진짜 자물쇠는 sudo이고, 이건 사람의 실수를 막는 장치다.
    """
    try:
        # 읽기용과 쓰기용을 따로 연다 ("r+" 하나로 열면 터미널은 not seekable 오류가 남)
        tty_in = open("/dev/tty", "r", encoding="utf-8")
        tty_out = open("/dev/tty", "w", encoding="utf-8")
    except OSError:
        print(t("unseal_no_tty"))
        return False
    with tty_in, tty_out:
        tty_out.write(t("unseal_prompt", name=expected))
        tty_out.flush()
        answer = tty_in.readline().strip()
    if answer != expected:
        print(t("unseal_cancel"))
        return False
    return True


def append_history(record: dict) -> None:
    """사용 기록 파일에 한 줄 덧붙인다 (관리자 소유, 추가 전용)."""
    os.makedirs(HISTORY_DIR, mode=0o755, exist_ok=True)
    clear_attrs(HISTORY_PATH)
    with open(HISTORY_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    os.chown(HISTORY_PATH, 0, 0)
    os.chmod(HISTORY_PATH, 0o644)
    chattr("+a", HISTORY_PATH)


def unseal(proj: str) -> int:
    # ① 사람인지 확인: 관리자 권한 (에이전트는 sudo를 못 씀, S6 L3) + 터미널 확인 문구
    if not need_root("unseal"):
        return 1
    user = real_user()
    manifest_path = os.path.join(proj, MANIFEST_REL)
    if not os.path.exists(manifest_path):
        print(t("not_sealed"))
        return 1
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    name = os.path.basename(os.path.abspath(proj))
    print(t("unseal_head", proj=proj, when=manifest["sealed_at"], n=len(manifest["files"])))
    if not confirm_on_tty(name):
        return 1

    # ② 마지막 전체 확인 (관리자라 잠긴 파일도 읽을 수 있음)
    problems = {}
    for entry, info in manifest["files"].items():
        path = os.path.join(proj, entry)
        if not os.path.isfile(path):
            problems[entry] = "deleted"
        elif sha256_of(path) != info["sha256"]:
            problems[entry] = "changed"
    intact = not problems

    # ③ 잠금이 걸려 있으면 풂 (S6). 2층을 못 쓰는 환경이면 chattr가 없으니 건너뜀
    if lock_supported(proj) is None:
        unlock(proj, quiet=True)

    # ④ 사용 기록 (프로젝트 밖, 지울 수 없음)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    append_history({
        "project": os.path.abspath(proj),
        "sealed_at": manifest["sealed_at"],
        "unsealed_at": now,
        "unsealed_by": user.pw_name,
        "intact": intact,
        "problems": problems,
        "reused": manifest.get("reused", {}),
        "files": {e: {"sha256": i["sha256"], "size": i["size"]} for e, i in manifest["files"].items()},
    })

    # ⑤ 봉인 목록·장부를 개봉 기록 폴더로 옮김 → 이제 봉인 안 된 프로젝트 (훅들도 통과시킴)
    dest = os.path.join(proj, ".vault", "unsealed", time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(dest)
    for rel in (CONFIG_REL, MANIFEST_REL, STATE_REL):
        src = os.path.join(proj, rel)
        if os.path.exists(src):
            shutil.move(src, os.path.join(dest, os.path.basename(rel)))
    for root, dirs, files in os.walk(os.path.join(proj, ".vault", "unsealed")):
        for n in dirs + files:
            os.chown(os.path.join(root, n), user.pw_uid, user.pw_gid)
    os.chown(os.path.join(proj, ".vault", "unsealed"), user.pw_uid, user.pw_gid)

    print(t("unseal_done", when=now))
    if intact:
        print(t("unseal_intact"))
    else:
        for entry, p in problems.items():
            print(t("unseal_tampered", entry=entry, problem=p))
    print(t("unseal_tail", history=HISTORY_PATH, dest=os.path.relpath(dest, proj)))
    return 0


def status(proj: str) -> int:
    def line(entry, p):
        if not os.path.lexists(p):
            return t("status_missing", entry=entry)
        st = os.stat(p)
        return t("status_line", entry=entry, owner=pwd.getpwuid(st.st_uid).pw_name,
                 mode=f"{stat.S_IMODE(st.st_mode):03o}",
                 readable=t("yes") if os.access(p, os.R_OK) else t("no"))

    sealed_now = os.path.exists(os.path.join(proj, MANIFEST_REL))
    print(t("status_seal", state=t("state_sealed") if sealed_now else t("state_unsealed"),
            n=len(load_history())))
    if os.path.exists(os.path.join(proj, CONFIG_REL)):
        print(t("status_lock_head", user=pwd.getpwuid(os.geteuid()).pw_name))
        for entry, real, is_dir in load_sealed(proj):
            print(line(entry, real))
        for rel in (MANIFEST_REL, AUDIT_REL):
            print(line(rel, os.path.join(proj, rel)))
        print(line("(plugin) guard_files.py", os.path.join(PLUGIN_ROOT, "hooks", "guard_files.py")))
    # 사람이 복사해 쓸 명령: 플러그인이 어디에 설치됐든 절대 경로로 (R1)
    print(t("status_cmds"))
    print(f"  cd {os.path.abspath(proj)}")
    for action in ("lock", "verify", "unlock", "unseal"):
        print(f"  {cli_cmd(action, sudo=True)}")
    return 0


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    args = sys.argv[2:]
    proj = project_dir()
    if command == "init":
        sys.exit(init(proj, args))
    if command == "seal":
        code = seal(proj, reuse="--reuse" in args)
    elif command in ("verify", "status", "lock", "unlock", "unseal"):
        code = {"verify": verify, "status": status, "lock": lock,
                "unlock": unlock, "unseal": unseal}[command](proj)
    else:
        print(t("usage"))
        sys.exit(1)
    forget_sudo()          # sudo로 실행한 모든 명령 뒤에 비밀번호 기억을 지움
    sys.exit(code)


if __name__ == "__main__":
    main()
