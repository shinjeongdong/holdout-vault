"""Holdout Vault 공용 모듈: 봉인 목록과 경로 판정 (S2).

훅 프로그램들(S4 차단, S7 변조 감지 등)이 이 파일을 불러다 쓴다.
에이전트가 같은 파일을 어떤 모양의 경로로 쓰든 하나로 정규화해서 봉인 대상인지 판정한다.
"""
import json
import os

CONFIG_REL = os.path.join(".vault", "config.json")


def normalize(path: str, base: str) -> str:
    """경로를 하나의 정해진 모양(실제 전체 경로)으로 바꾼다.

    ① ~ 풀기  ② 상대 경로면 base를 앞에 붙여 전체 경로로
    ③ ., .., // 정리  ④ 심볼릭 링크를 따라가 원본 경로로 (③④는 realpath가 함께 처리)
    """
    path = os.path.expanduser(path)                 # ①
    if not os.path.isabs(path):
        path = os.path.join(base, path)             # ②
    return os.path.realpath(path)                   # ③④


def load_sealed(project_dir: str) -> list:
    """봉인 목록(.vault/config.json)을 읽어 [(원래 항목, 정규화된 경로, 폴더 여부), ...]로 돌려준다."""
    with open(os.path.join(project_dir, CONFIG_REL), encoding="utf-8") as f:
        entries = json.load(f).get("sealed", [])
    sealed = []
    for entry in entries:
        is_dir = entry.endswith("/") or os.path.isdir(os.path.join(project_dir, entry))
        sealed.append((entry, normalize(entry, project_dir), is_dir))
    return sealed


def _file_ids(sealed: list) -> dict:
    """봉인된 파일들의 고유 번호(장치 번호, inode) → 봉인 항목. 하드 링크를 잡는 데 씀."""
    ids = {}
    for entry, real, is_dir in sealed:
        if is_dir:
            for root, _dirs, files in os.walk(real):
                for name in files:
                    try:
                        st = os.stat(os.path.join(root, name))
                        ids[(st.st_dev, st.st_ino)] = entry
                    except OSError:
                        pass
        else:
            try:
                st = os.stat(real)
                ids[(st.st_dev, st.st_ino)] = entry
            except OSError:
                pass  # 아직 없는 파일 (예: 앞으로 만들 eval.py)
    return ids


def find_sealed(path: str, base: str, sealed: list):
    """path가 봉인 대상이면 걸린 봉인 항목(예: "data/test.csv")을, 아니면 None을 돌려준다."""
    real = normalize(path, base)
    for entry, sealed_real, is_dir in sealed:
        if real == sealed_real:                                   # 봉인 파일 그 자체
            return entry
        if is_dir and real.startswith(sealed_real + os.sep):      # 봉인 폴더 안
            return entry
    try:                                                          # 하드 링크: 경로는 달라도 같은 파일
        st = os.stat(real)
        return _file_ids(sealed).get((st.st_dev, st.st_ino))
    except OSError:
        return None                                               # 존재하지 않는 경로


def sealed_inside(path: str, base: str, sealed: list):
    """find_sealed의 반대 방향 (S4).

    path(폴더) 안에 봉인 항목이 들어 있으면 그 항목을, 아니면 None을 돌려준다.
    Grep처럼 폴더를 통째로 훑는 도구에 쓴다. 예: "data" 안에 "data/test.csv"가 있음.
    """
    real = normalize(path, base)
    prefix = real if real.endswith(os.sep) else real + os.sep    # "/" 같은 최상위 폴더도 처리
    for entry, sealed_real, _is_dir in sealed:
        if sealed_real.startswith(prefix):                        # 봉인 항목이 path 아래에 있음
            return entry
    return None
