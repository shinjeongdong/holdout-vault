"""S8 개봉 시험 (sudo 없이 실행).

관리자 권한이 필요한 실제 개봉은 사람이 터미널에서 따로 확인한다.
여기서는 "사람이 아니면 거부"와 "재사용 거부"를 확인한다.
사용 기록 파일은 진짜(/var/lib/holdout-vault)를 건드리지 않도록 임시 파일로 바꿔서 시험한다.
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile

os.environ["HOLDOUT_VAULT_LANG"] = "en"          # 기대 문구가 영어
HERE = os.path.dirname(os.path.abspath(__file__))
CLI_PATH = os.path.join(os.path.dirname(HERE), "scripts", "vault_cli.py")
spec = importlib.util.spec_from_file_location("vault_cli", CLI_PATH)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

ok = total = 0


def expect(desc, cond, detail=""):
    global ok, total
    total += 1
    ok += bool(cond)
    print(f"{'✅' if cond else '❌'} {desc}" + (f"\n   {detail}" if detail and not cond else ""))


def run(fn, *args, **kw):
    """함수를 실행하고 (반환값, 출력)을 돌려준다."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = fn(*args, **kw)
    return code, buf.getvalue()


def make_project(root, test_rows):
    os.makedirs(os.path.join(root, "data"))
    os.makedirs(os.path.join(root, ".vault"))
    with open(os.path.join(root, "data", "test.csv"), "w") as f:
        f.write(test_rows)
    with open(os.path.join(root, "eval.py"), "w") as f:
        f.write("print('eval')\n")
    with open(os.path.join(root, ".vault", "config.json"), "w") as f:
        json.dump({"sealed": ["data/test.csv", "eval.py", ".vault/"]}, f)


def main():
    if os.geteuid() == 0:
        print("sudo 없이 실행하세요 (에이전트와 같은 사용자로 시험해야 함)")
        sys.exit(1)

    with tempfile.TemporaryDirectory() as tmp:
        cli.HISTORY_PATH = os.path.join(tmp, "history.jsonl")      # 시험용 사용 기록
        a = os.path.join(tmp, "a")
        make_project(a, "x1,x2,label\n9,4,1\n2,1,0\n")

        print("--- 사람만 개봉 ---")
        code, out = run(cli.seal, a)
        expect("처음 봉인 → 성공", code == 0, out)
        code, out = run(cli.unseal, a)
        expect("관리자 권한 없이 개봉 → 거부 (에이전트는 sudo를 못 씀)", code == 1 and "administrator rights" in out, out)
        expect("거부되면 장부가 그대로 (여전히 봉인됨)", os.path.exists(os.path.join(a, cli.MANIFEST_REL)))

        print("\n--- 홀드아웃은 한 번만 ---")
        # 사람이 개봉했다고 치고, 사용 기록에 이 테스트셋의 지문을 남김
        man = json.load(open(os.path.join(a, cli.MANIFEST_REL)))
        with open(cli.HISTORY_PATH, "w") as f:
            f.write(json.dumps({"unsealed_at": "2026-12-23T06:00:00+00:00",
                                "files": man["files"]}) + "\n")

        b = os.path.join(tmp, "b")                # 같은 test.csv를 가진 새 프로젝트
        make_project(b, "x1,x2,label\n9,4,1\n2,1,0\n")
        code, out = run(cli.seal, b)
        expect("개봉된 테스트셋을 다시 봉인 → 거부", code == 1 and "already unsealed and used" in out, out)
        expect("거부되면 장부가 안 생김", not os.path.exists(os.path.join(b, cli.MANIFEST_REL)))

        code, out = run(cli.seal, b, reuse=True)
        man_b = json.load(open(os.path.join(b, cli.MANIFEST_REL))) if code == 0 else {}
        expect("--reuse로 봉인 → 허용", code == 0, out)
        expect("장부에 재사용이 기록됨 (data/test.csv, eval.py)",
               set(man_b.get("reused", {})) == {"data/test.csv", "eval.py"}, man_b)

        c = os.path.join(tmp, "c")                # 새 테스트셋 (eval.py는 같음)
        make_project(c, "x1,x2,label\n5,5,1\n1,1,0\n")
        code, out = run(cli.seal, c, reuse=True)
        man_c = json.load(open(os.path.join(c, cli.MANIFEST_REL))) if code == 0 else {}
        expect("새 test.csv + 같은 eval.py → eval.py만 재사용으로 기록",
               code == 0 and set(man_c.get("reused", {})) == {"eval.py"}, man_c)

        d = os.path.join(tmp, "d")
        make_project(d, "x1,x2,label\n7,7,1\n")
        with open(os.path.join(d, "eval.py"), "w") as f:
            f.write("print('eval v2')\n")
        code, out = run(cli.seal, d)
        expect("전부 새 파일 → --reuse 없이 정상 봉인", code == 0 and "reused" not in json.load(
            open(os.path.join(d, cli.MANIFEST_REL))), out)

        print("\n--- 사용 기록이 없을 때 ---")
        cli.HISTORY_PATH = os.path.join(tmp, "없는파일.jsonl")
        e = os.path.join(tmp, "e")
        make_project(e, "x1,x2,label\n9,4,1\n2,1,0\n")
        code, out = run(cli.seal, e)
        expect("사용 기록 파일이 없으면 → 정상 봉인", code == 0, out)

    print(f"\n결과: {ok}/{total} 통과")
    sys.exit(0 if ok == total else 1)


if __name__ == "__main__":
    main()
