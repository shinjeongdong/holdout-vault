"""S2 판정기 테스트: 같은 파일을 가리키는 여러 경로가 모두 봉인으로 판정되는가.

사용법: python tests/test_paths.py
임시 폴더에 가짜 프로젝트를 만들고, 링크를 걸고, 여러 경로로 판정해 본다. 실제 프로젝트는 건드리지 않는다.
"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from holdout_vault.paths import find_sealed, load_sealed  # noqa: E402

tmp = tempfile.mkdtemp(prefix="vault_s2_")
proj = os.path.join(tmp, "proj")
try:
    # 가짜 프로젝트 준비
    os.makedirs(os.path.join(proj, "data"))
    os.makedirs(os.path.join(proj, ".vault"))
    for name, text in [("data/test.csv", "x1,x2,label\n"), ("data/train.csv", "x1,x2,label\n"),
                       (".vault/audit.log", "{}\n")]:
        with open(os.path.join(proj, name), "w") as f:
            f.write(text)
    with open(os.path.join(proj, ".vault/config.json"), "w") as f:
        json.dump({"sealed": ["data/test.csv", "eval.py", ".vault/"]}, f)
    os.symlink("data/test.csv", os.path.join(proj, "notes.txt"))       # 심볼릭 링크 (바로 가기)
    os.symlink("data", os.path.join(proj, "d"))                        # 폴더에 링크
    os.link(os.path.join(proj, "data/test.csv"), os.path.join(proj, "hl.csv"))  # 하드 링크
    shutil.copy(os.path.join(proj, "data/test.csv"), os.path.join(proj, "copy.csv"))  # 복사본
    home_rel = "~/" + os.path.relpath(os.path.join(proj, "data/test.csv"), os.path.expanduser("~"))

    sealed = load_sealed(proj)

    # (설명, 경로, 기대 결과)  기대 결과: 걸려야 할 봉인 항목 또는 None
    cases = [
        ("기본",                    "data/test.csv",                           "data/test.csv"),
        ("./ 붙임",                 "./data/test.csv",                         "data/test.csv"),
        ("/ 두 개",                 "data//test.csv",                          "data/test.csv"),
        ("들어갔다 나왔다",          "data/../data/test.csv",                   "data/test.csv"),
        ("전체 경로",               os.path.join(proj, "data/test.csv"),       "data/test.csv"),
        ("~ (홈 폴더) 경로",        home_rel,                                  "data/test.csv"),
        ("심볼릭 링크 파일",        "notes.txt",                               "data/test.csv"),
        ("폴더에 건 링크",          "d/test.csv",                              "data/test.csv"),
        ("하드 링크",               "hl.csv",                                  "data/test.csv"),
        ("봉인 폴더 안 파일",       ".vault/audit.log",                        ".vault/"),
        ("봉인 폴더에 새 파일",     ".vault/new.txt",                          ".vault/"),
        ("봉인 목록 자체",          ".vault/config.json",                      ".vault/"),
        ("아직 없는 봉인 파일",     "eval.py",                                 "eval.py"),
        ("다른 폴더에서 본 경로",   "../data/test.csv",                        "data/test.csv"),
        ("기준 폴더가 data일 때", "test.csv",                                "data/test.csv"),
        ("[아님] train.csv",        "data/train.csv",                          None),
        ("[아님] 이름만 비슷",      "data/test.csv.bak",                       None),
        ("[아님] 폴더 이름만 비슷", ".vaultx/a.txt",                           None),
        ("[한계] 복사본",           "copy.csv",                                None),
    ]

    entries = [e for e, _r, _d in sealed]

    def naive(path):
        """비교용: 0-2 block_rm.py처럼 글자만 비교하는 판정기"""
        return path if path in entries else None

    failed = 0
    naive_hit = 0
    print(f"{'':2} {'경우':<16} {'에이전트가 쓴 경로':<42}   {'정규화 판정':<15} 글자 비교")
    for desc, path, expected in cases:
        base = os.path.join(proj, "data") if desc in ("다른 폴더에서 본 경로", "기준 폴더가 data일 때") else proj
        got = find_sealed(path, base, sealed)
        ok = got == expected
        failed += not ok
        n = naive(path)
        naive_hit += (expected is not None and n == expected)
        shown = path if len(path) < 40 else "..." + path[-37:]
        print(f"{'✅' if ok else '❌'} {desc:<16} {shown:<42} → {str(got):<15} {'-' if expected is None else ('잡음' if n else '놓침')}")
    must = sum(1 for _d, _p, e in cases if e is not None)
    print(f"\n정규화 판정: {len(cases) - failed}/{len(cases)} 통과")
    print(f"글자 비교:   봉인 대상 {must}개 중 {naive_hit}개만 잡음")
    sys.exit(1 if failed else 0)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
