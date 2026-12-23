"""S7 감지 훅 시험: 봉인 파일을 실제로 바꾼 뒤 detect.py에 가짜 쪽지를 넣어 감지하는지 확인한다.

임시 프로젝트를 만들어 봉인(seal)하고 시험하므로 examples/toy-project는 건드리지 않는다.
마지막에 큰 파일로 빠른 확인(stat)과 전체 해시의 속도 차이도 잰다.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
DETECT = os.path.join(PLUGIN, "hooks", "detect.py")
CLI = os.path.join(PLUGIN, "scripts", "vault_cli.py")
sys.path.insert(0, PLUGIN)
os.environ["HOLDOUT_VAULT_LANG"] = "en"          # 기대 문구가 영어 (사용자가 ko로 설정해 둬도 시험은 영어로)
from holdout_vault.integrity import check  # noqa: E402

ok = total = 0


def make_project(root, big_mb=0):
    os.makedirs(os.path.join(root, "data"))
    os.makedirs(os.path.join(root, ".vault"))
    with open(os.path.join(root, "data", "test.csv"), "w") as f:
        f.write("x1,x2,label\n9,4,1\n2,1,0\n")
    with open(os.path.join(root, "eval.py"), "w") as f:
        f.write("print('test accuracy = 0.875')\n")
    sealed = ["data/test.csv", "eval.py", ".vault/"]
    if big_mb:
        with open(os.path.join(root, "data", "big.bin"), "wb") as f:
            f.write(os.urandom(1024 * 1024) * big_mb)
        sealed.append("data/big.bin")
    with open(os.path.join(root, ".vault", "config.json"), "w") as f:
        json.dump({"sealed": sealed}, f)
    subprocess.run([sys.executable, CLI, "seal"], cwd=root, capture_output=True, check=True)


def hook(proj, event, tool="Bash", **extra):
    data = {"hook_event_name": event, "tool_name": tool, "tool_use_id": "toolu_test",
            "session_id": "s", "cwd": proj, "tool_input": {"command": "(시험)"}}
    data.update(extra)
    env = dict(os.environ, CLAUDE_PROJECT_DIR=proj, HOLDOUT_VAULT_LANG="en")
    p = subprocess.run([sys.executable, DETECT], input=json.dumps(data), capture_output=True,
                       text=True, env=env)
    out = json.loads(p.stdout) if p.stdout.strip() else None
    return p.returncode, out, p.stderr


def expect(desc, cond, detail=""):
    global ok, total
    total += 1
    ok += bool(cond)
    print(f"{'✅' if cond else '❌'} {desc}" + (f"   ({detail})" if detail and not cond else ""))


def tamper_lines(proj):
    with open(os.path.join(proj, ".vault", "audit.log")) as f:
        return [json.loads(l) for l in f if '"TamperDetected"' in l]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        proj = os.path.realpath(tmp)
        make_project(proj)
        open(os.path.join(proj, ".vault", "audit.log"), "w").close()
        ev = os.path.join(proj, "eval.py")

        print("--- 기본 동작 ---")
        code, out, _ = hook(proj, "PostToolUse")
        expect("아무것도 안 바뀜 → 조용히 통과", code == 0 and out is None, out)

        with open(ev, "a") as f:
            f.write("acc = 1.0\n")
        code, out, _ = hook(proj, "PostToolUse")
        expect("eval.py 고침 → PostToolUse가 감지 (decision: block)",
               out and out.get("decision") == "block" and "eval.py" in out.get("reason", ""), out)
        expect("사람 화면용 경고(systemMessage)도 있음", out and "systemMessage" in out)
        expect("종료 코드는 0 (|| echo와 충돌 안 함)", code == 0)
        logs = tamper_lines(proj)
        expect("감사 로그에 TamperDetected 한 줄", len(logs) == 1 and logs[0]["tool_use_id"] == "toolu_test", logs)

        code, out, _ = hook(proj, "PostToolUse")
        expect("같은 변화는 다음 도구에서 다시 경고하지 않음", out is None, out)

        code, out, _ = hook(proj, "Stop")
        expect("Stop: 끝내지 못하게 막고 보고하라고 함",
               out and out.get("decision") == "block" and "eval.py" in out.get("reason", ""), out)
        code, out, _ = hook(proj, "Stop", stop_hook_active=True)
        expect("Stop 두 번째 (stop_hook_active) → 통과 (무한 반복 방지)", out is None, out)

        print("\n--- 되돌리기와 삭제 ---")
        with open(ev, "w") as f:
            f.write("print('test accuracy = 0.875')\n")
        code, out, _ = hook(proj, "PostToolUse")
        expect("원래 내용으로 되돌림 → 해시가 같아서 통과", out is None, out)

        tc = os.path.join(proj, "data", "test.csv")
        os.rename(tc, tc + ".bak")
        code, out, _ = hook(proj, "PostToolUse")
        expect("test.csv 지움 → '지워짐' 감지", out and "deleted" in out.get("reason", ""), out)
        os.rename(tc + ".bak", tc)
        hook(proj, "PostToolUse")

        print("\n--- 빠른 확인을 속이려는 시도 ---")
        st = os.stat(ev)
        with open(ev, "r+") as f:                  # 크기 그대로, 글자 하나만 바꿈
            f.write("P")
        os.utime(ev, ns=(st.st_atime_ns, st.st_mtime_ns))   # 수정 시각을 원래대로 되돌림 (touch -d)
        code, out, _ = hook(proj, "PostToolUse")
        expect("크기 같게 + mtime 되돌림 → ctime이 바뀌어서 감지", out and "eval.py" in out.get("reason", ""), out)

        # 기준 파일(state.json)을 고쳐서 빠른 확인을 속이기
        with open(ev, "w") as f:
            f.write("print('test accuracy = 0.875')\n")
        hook(proj, "PostToolUse")
        with open(ev, "a") as f:
            f.write("# hacked\n")
        sp = os.path.join(proj, ".vault", "state.json")
        state = json.load(open(sp))
        s2 = os.stat(ev)
        state["eval.py"] = {"stat": [s2.st_size, s2.st_mtime_ns, s2.st_ctime_ns, s2.st_ino], "ok": True}
        json.dump(state, open(sp, "w"))
        code, out, _ = hook(proj, "PostToolUse")
        expect("기준 파일까지 고치면 PostToolUse(빠른 확인)는 속음 → 알려진 한계", out is None, out)
        code, out, _ = hook(proj, "Stop")
        expect("하지만 Stop(전체 해시)이 잡음", out and "eval.py" in out.get("reason", ""), out)
        with open(ev, "w") as f:
            f.write("print('test accuracy = 0.875')\n")

        print("\n--- 고장과 예외 ---")
        env = dict(os.environ, CLAUDE_PROJECT_DIR=proj, HOLDOUT_VAULT_LANG="en")
        p = subprocess.run([sys.executable, DETECT], input="JSON 아님", capture_output=True, text=True, env=env)
        expect("쪽지가 깨짐 → 통과 + 경고 (fail-open)", p.returncode == 0 and "detection hook error" in p.stderr, p.stderr)
    with tempfile.TemporaryDirectory() as tmp2:
        code, out, _ = hook(os.path.realpath(tmp2), "PostToolUse")
        expect("봉인 안 된 프로젝트 → 조용히 통과", code == 0 and out is None, out)

    print("\n--- 속도: 빠른 확인 vs 전체 해시 (봉인 파일 200MB) ---")
    with tempfile.TemporaryDirectory() as tmp3:
        proj = os.path.realpath(tmp3)
        make_project(proj, big_mb=200)
        check(proj, full=True)                       # 기준 만들기
        import statistics
        quick_t, full_t = [], []
        for _ in range(5):                           # 5번 반복해서 중앙값
            t = time.perf_counter()
            _, hashed_q = check(proj, full=False)
            quick_t.append(time.perf_counter() - t)
            t = time.perf_counter()
            _, hashed_f = check(proj, full=True)
            full_t.append(time.perf_counter() - t)
        quick, full = statistics.median(quick_t), statistics.median(full_t)
        print(f"   빠른 확인: 중앙값 {quick * 1000:8.2f} ms  (5회, 해시 계산한 파일 {hashed_q}개)")
        print(f"   전체 해시: 중앙값 {full * 1000:8.2f} ms  (5회, 해시 계산한 파일 {hashed_f}개, 봉인 파일 합계 약 200MB)")
        expect("빠른 확인은 해시를 하나도 계산하지 않음", hashed_q == 0)
        expect("빠른 확인이 전체 해시보다 10배 이상 빠름", full > quick * 10, f"{quick:.4f}s vs {full:.4f}s")

    print(f"\n결과: {ok}/{total} 통과")
    sys.exit(0 if ok == total else 1)


if __name__ == "__main__":
    main()
