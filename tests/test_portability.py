"""R1 이식성 시험 (sudo 없이 실행): 메시지 표, 영어/한국어 전환, init, 다른 프로젝트 오염 방지, python3.

임시 프로젝트에서 시험하므로 examples/toy-project는 건드리지 않는다.
"""
import json
import os
import string
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
CLI = os.path.join(PLUGIN, "scripts", "vault_cli.py")
HOOKS = os.path.join(PLUGIN, "hooks")
sys.path.insert(0, PLUGIN)
from holdout_vault.messages import M  # noqa: E402

ok = total = 0


def expect(desc, cond, detail=""):
    global ok, total
    total += 1
    ok += bool(cond)
    print(f"{'✅' if cond else '❌'} {desc}" + (f"\n   {str(detail)[:300]}" if detail and not cond else ""))


def env(lang="en", proj=None):
    e = dict(os.environ, HOLDOUT_VAULT_LANG=lang)
    if proj:
        e["CLAUDE_PROJECT_DIR"] = proj
    return e


def cli(proj, *args, lang="en"):
    p = subprocess.run([sys.executable, CLI, *args], cwd=proj, capture_output=True, text=True,
                       env=env(lang, proj))
    return p.returncode, p.stdout + p.stderr


def hook(name, proj, data, lang="en"):
    p = subprocess.run([sys.executable, os.path.join(HOOKS, name)], input=json.dumps(data),
                       capture_output=True, text=True, env=env(lang, proj), cwd=proj)
    return p.returncode, p.stdout, p.stderr


def make_files(root):
    os.makedirs(os.path.join(root, "data"))
    for rel, text in {"data/test.csv": "x,y\n1,0\n", "data/train.csv": "x,y\n2,1\n",
                      "eval.py": "print('eval')\n"}.items():
        with open(os.path.join(root, rel), "w") as f:
            f.write(text)


def main():
    if os.geteuid() == 0:
        print("sudo 없이 실행하세요")
        sys.exit(1)

    print("--- 메시지 표 ---")
    missing = [k for k, v in M.items() if set(v) != {"en", "ko"}]
    expect("모든 메시지에 영어와 한국어가 다 있음", not missing, missing)
    broken = []
    for k, v in M.items():
        for lang, text in v.items():
            fields = {f for _, f, _, _ in string.Formatter().parse(text) if f}
            try:
                text.format(**{f.split(":")[0]: "X" for f in fields})
            except Exception as e:
                broken.append((k, lang, e))
            if lang == "en" and any("\uac00" <= ch <= "\ud7a3" for ch in text):
                broken.append((k, "en has Korean"))
    expect("모든 메시지가 빈칸 채우기에 성공 + 영어 문장에 한글 없음", not broken, broken)

    with tempfile.TemporaryDirectory() as tmp:
        proj = os.path.realpath(tmp)
        make_files(proj)

        print("\n--- init ---")
        code, out = cli(proj, "init")
        expect("파일 없이 init → 사용법 안내", code == 1 and "Usage: init" in out, out)
        code, out = cli(proj, "init", "data/nope.csv")
        expect("없는 파일 → 거부", code == 1 and "Not found" in out, out)
        code, out = cli(proj, "init", "/etc/hostname")
        expect("프로젝트 밖 파일 → 거부", code == 1 and "inside the project" in out, out)
        code, out = cli(proj, "seal")
        expect("init 전에 seal → 'init부터' 안내", code == 1 and "Start with: init" in out, out)
        code, out = cli(proj, "init", "./data/../data/test.csv", "eval.py")
        cfg = json.load(open(os.path.join(proj, ".vault", "config.json"))) if code == 0 else {}
        expect("init 성공 → 경로 정리 + .vault/ 자동 추가",
               cfg.get("sealed") == ["data/test.csv", "eval.py", ".vault/"], (out, cfg))
        code, out = cli(proj, "init", "eval.py")
        expect("이미 설정됨 → 거부", code == 1 and "Already configured" in out, out)
        code, out = cli(proj, "seal")
        expect("init 다음 seal → 성공 (영어 출력)", code == 0 and "Sealed:" in out, out)

        print("\n--- 언어 전환 ---")
        read_test = {"tool_name": "Read", "tool_input": {"file_path": "data/test.csv"}, "cwd": proj}
        code, _, err = hook("guard_files.py", proj, read_test, lang="en")
        expect("차단 메시지 기본은 영어", code == 2 and "Blocked" in err, err)
        code, _, err = hook("guard_files.py", proj, read_test, lang="ko")
        expect("HOLDOUT_VAULT_LANG=ko → 한국어", code == 2 and "차단했습니다" in err, err)
        bash_test = {"tool_name": "Bash", "tool_input": {"command": "cat data/test.csv"}, "cwd": proj}
        code, _, err = hook("guard_bash.py", proj, bash_test, lang="ko")
        expect("Bash 차단도 한국어 전환", code == 2 and "차단했습니다" in err, err)
        code, out = cli(proj, "verify", lang="ko")
        expect("CLI도 한국어 전환", code == 0 and "봉인 때와 같음" in out, out)

        with open(os.path.join(proj, "eval.py"), "a") as f:
            f.write("# x\n")
        code, out, _ = hook("detect.py", proj, {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                                                "cwd": proj}, lang="ko")
        res = json.loads(out) if out.strip() else {}
        expect("감지 메시지도 한국어 전환", "바뀜" in res.get("reason", ""), out)

        print("\n--- 사람용 명령 안내 ---")
        code, out = cli(proj, "status")
        expect("status가 절대 경로가 든 sudo 명령을 알려 줌",
               f"sudo python3 {CLI} unseal" in out and f"cd {proj}" in out, out)
        code, out = cli(proj, "lock")
        expect("sudo 없이 lock → 복사할 정확한 명령 안내", code == 1 and f"sudo python3 {CLI} lock" in out, out)

    print("\n--- 다른 프로젝트를 더럽히지 않음 ---")
    with tempfile.TemporaryDirectory() as tmp2:
        other = os.path.realpath(tmp2)
        data = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": "ls"}, "cwd": other}
        code, _, _ = hook("audit.py", other, data)
        expect("봉인 안 쓰는 프로젝트 → 감사 로그 훅이 .vault/를 만들지 않음",
               code == 0 and not os.path.exists(os.path.join(other, ".vault")))
        for name in ("guard_files.py", "guard_bash.py", "detect.py"):
            code, out, err = hook(name, other, data)
            expect(f"봉인 안 쓰는 프로젝트 → {name} 조용히 통과", code == 0 and not out.strip() and not err.strip(),
                   (code, out, err))

    print("\n--- python3 ---")
    hooks_json = open(os.path.join(HOOKS, "hooks.json")).read()
    cmds = [h["command"] for group in json.loads(hooks_json)["hooks"].values() for m in group for h in m["hooks"]]
    expect("hooks.json의 모든 명령이 python3로 시작", all(c.startswith("python3 ") for c in cmds), cmds)
    vault_md = open(os.path.join(PLUGIN, "commands", "vault.md")).read()
    expect("/vault 커맨드도 python3", 'python3 "${CLAUDE_PLUGIN_ROOT}' in vault_md)

    print(f"\n결과: {ok}/{total} 통과")
    sys.exit(0 if ok == total else 1)


if __name__ == "__main__":
    main()
