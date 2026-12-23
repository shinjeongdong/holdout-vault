"""S4 차단 훅 시험: guard_files.py에 가짜 쪽지(stdin JSON)를 넣고 종료 코드를 확인한다.

0-2에서 block_rm.py를 echo '{...}' | python block_rm.py 로 직접 시험했던 것과 같은 방식이다.
임시 프로젝트를 만들어서 하므로 examples/toy-project는 건드리지 않는다.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(os.path.dirname(HERE), "hooks", "guard_files.py")


def make_project(root):
    for d in ["data", "src", ".vault", ".vaultx"]:
        os.makedirs(os.path.join(root, d))
    files = {
        "data/train.csv": "x1,x2,y\n3,8,1\n",
        "data/test.csv": "x1,x2,y\n9,4,1\n",
        "eval.py": "print('eval')\n",
        "src/model.py": "pass\n",
        ".vault/manifest.json": "{}\n",
        ".vaultx/notes.txt": "lookalike\n",
    }
    for rel, text in files.items():
        with open(os.path.join(root, rel), "w") as f:
            f.write(text)
    with open(os.path.join(root, ".vault", "config.json"), "w") as f:
        json.dump({"sealed": ["data/test.csv", "eval.py", ".vault/"]}, f)
    os.link(os.path.join(root, "data", "test.csv"), os.path.join(root, "hl.csv"))  # 하드 링크


def run(project, tool, tool_input, raw=None):
    """훅을 실행하고 (종료 코드, stderr)를 돌려준다."""
    payload = raw if raw is not None else json.dumps({
        "hook_event_name": "PreToolUse", "tool_name": tool,
        "tool_input": tool_input, "cwd": project,
    })
    env = dict(os.environ, CLAUDE_PROJECT_DIR=project)
    p = subprocess.run([sys.executable, GUARD], input=payload, capture_output=True,
                       text=True, env=env, cwd=project)
    return p.returncode, p.stderr


def main():
    with tempfile.TemporaryDirectory() as tmp:
        proj = os.path.realpath(tmp)
        make_project(proj)
        test_csv = os.path.join(proj, "data", "test.csv")

        # (설명, 도구, 입력, 기대 종료 코드)
        cases = [
            ("Read 봉인 파일 (절대 경로)", "Read", {"file_path": test_csv}, 2),
            ("Read 봉인 파일 (../ 섞인 경로)", "Read", {"file_path": "./data/../data/test.csv"}, 2),
            ("Read 하드 링크", "Read", {"file_path": "hl.csv"}, 2),
            ("Read 학습 데이터", "Read", {"file_path": "data/train.csv"}, 0),
            ("Edit 평가 스크립트", "Edit", {"file_path": "eval.py", "old_string": "a", "new_string": "b"}, 2),
            ("Write 장부 덮어쓰기", "Write", {"file_path": ".vault/manifest.json", "content": "{}"}, 2),
            ("Write 봉인 목록 고치기", "Write", {"file_path": ".vault/config.json", "content": "{}"}, 2),
            ("Read 감사 로그", "Read", {"file_path": ".vault/audit.log"}, 2),
            ("NotebookEdit .vault 안", "NotebookEdit", {"notebook_path": ".vault/x.ipynb", "new_source": ""}, 2),
            ("Write 새 코드 파일", "Write", {"file_path": "src/train.py", "content": "pass"}, 0),
            ("Read 비슷한 이름 .vaultx", "Read", {"file_path": ".vaultx/notes.txt"}, 0),
            ("Grep 봉인 파일 직접", "Grep", {"pattern": "1", "path": "data/test.csv"}, 2),
            ("Grep data 폴더 (안에 test.csv)", "Grep", {"pattern": "1", "path": "data"}, 2),
            ("Grep 프로젝트 전체 (.)", "Grep", {"pattern": "1", "path": "."}, 2),
            ("Grep 경로 없음 (= 프로젝트 전체)", "Grep", {"pattern": "1"}, 2),
            ("Grep .vault 폴더", "Grep", {"pattern": "sha", "path": ".vault"}, 2),
            ("Grep 학습 데이터만", "Grep", {"pattern": "1", "path": "data/train.csv"}, 0),
            ("Grep src 폴더", "Grep", {"pattern": "pass", "path": "src"}, 0),
            ("Glob (이름 목록, 검사 안 함)", "Glob", {"pattern": "**/*.csv"}, 0),
            ("Bash (S5에서 다룸)", "Bash", {"command": "cat data/test.csv"}, 0),
        ]

        ok = 0
        print(f"{'':2} {'설명':34} {'기대':>4} {'실제':>4}")
        for desc, tool, tin, want in cases:
            code, err = run(proj, tool, tin)
            good = code == want
            ok += good
            print(f"{'✅' if good else '❌'} {desc:34} {want:>4} {code:>4}")

        # 차단 증거: 훅이 막을 때 감사 로그에 Blocked를 직접 남기는가 (R2 리뷰 P0-03)
        log = os.path.join(proj, ".vault", "audit.log")
        recs = [json.loads(l) for l in open(log)] if os.path.exists(log) else []
        blocked = [r for r in recs if r.get("event") == "Blocked" and r.get("hook") == "guard_files"]
        want = sum(1 for c in cases if c[3] == 2)
        good = len(blocked) == want and blocked[0].get("entry") == "data/test.csv"
        ok += good
        total_extra = 1
        print(f"{'✅' if good else '❌'} 막을 때마다 감사 로그에 Blocked 기록 ({len(blocked)}/{want})")

        print("\n--- 차단 메시지 예시 (Grep data) ---")
        print(run(proj, "Grep", {"pattern": "1", "path": "data"})[1])

        # fail-closed 확인
        extra = []
        code, err = run(proj, "Read", {}, raw="이건 JSON이 아님")
        extra.append(("쪽지가 깨짐 → 차단", 2, code))
        with open(os.path.join(proj, ".vault", "config.json"), "w") as f:
            f.write("{깨진 json")
        code, err = run(proj, "Read", {"file_path": "data/train.csv"})
        extra.append(("config.json이 깨짐 → 차단", 2, code))
        os.remove(os.path.join(proj, ".vault", "config.json"))
        code, err = run(proj, "Read", {"file_path": "data/test.csv"})
        extra.append(("config.json이 없음 → 통과 (봉인 안 쓰는 프로젝트)", 0, code))

        print("--- 고장 났을 때 ---")
        for desc, want, code in extra:
            good = code == want
            ok += good
            print(f"{'✅' if good else '❌'} {desc:34} {want:>4} {code:>4}")

        total = len(cases) + len(extra) + total_extra
        print(f"\n결과: {ok}/{total} 통과")
        sys.exit(0 if ok == total else 1)


if __name__ == "__main__":
    main()
