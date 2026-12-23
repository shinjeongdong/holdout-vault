"""Holdout Vault 공용 모듈: Bash 명령 검사 (S5, 1층).

명령 문자열을 낱말로 쪼개서 경로처럼 보이는 것마다 S2·S4의 판정 함수에 넣는다.
Bash는 프로그래밍 언어라서 경로를 숨기는 방법이 끝없이 많다. 그래서 이 검사는
흔한 경우를 막는 "1층"이고, 숨긴 경로는 2층(S6, OS 권한)이 막는다.
"""
import glob
import os
import shlex

from holdout_vault.paths import find_sealed, normalize, sealed_inside

# 명령과 명령을 잇는 기호. 이 기호가 나오면 새 명령이 시작된다.
OPERATORS = {";", "&&", "||", "|", "&", "|&", "(", ")", "\n"}

# 폴더를 통째로 읽는 명령. 이 명령의 폴더 인자는 "안에 봉인 항목이 있나"도 본다.
RECURSIVE_READERS = {"grep", "egrep", "fgrep", "rg", "ag", "ack", "cp", "rsync", "scp",
                     "tar", "zip", "7z", "cat", "less", "more", "head", "tail", "xxd", "od"}
# find는 -exec 같은 실행 옵션이 있을 때만 내용을 읽는다 (이름 찾기만이면 통과)
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint"}
FIND_NAME_OPTS = {"-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-regex", "-iregex"}

GLOB_CHARS = set("*?[")


class ScanError(Exception):
    """명령을 낱말로 쪼갤 수 없음 (따옴표가 안 닫힘 등). 훅은 이때 차단한다."""


def split_words(command: str) -> list:
    """명령을 낱말로 쪼갠다. 따옴표는 풀리고(\"te\"\"st\" → test), 연결 기호는 따로 떨어진다."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>")
    lex.whitespace_split = True
    lex.commenters = ""                       # '#'을 주석으로 보지 않음 (URL 등)
    try:
        return list(lex)
    except ValueError as e:                   # No closing quotation 등
        raise ScanError(str(e))


def split_commands(words: list) -> list:
    """낱말 목록을 연결 기호 기준으로 명령 단위로 나눈다."""
    cmds, cur = [], []
    for w in words:
        if w in OPERATORS:
            if cur:
                cmds.append(cur)
            cur = []
        else:
            cur.append(w)
    if cur:
        cmds.append(cur)
    return cmds


def path_candidates(word: str) -> list:
    """낱말에서 경로 후보를 뽑는다."""
    if all(c in "<>&0123456789" for c in word):  # 2>&1 같은 리다이렉션 기호
        return []
    cands = []
    if word.startswith("-"):
        if "=" in word:                       # --file=data/test.csv
            cands.append(word.split("=", 1)[1])
        return cands                          # -la 같은 옵션은 경로가 아님
    if "=" in word:                           # f=data/test.csv (변수에 넣어 두기)
        cands.append(word.split("=", 1)[1])
    cands.append(word)
    return [os.path.expandvars(c) for c in cands if c]


def expand_glob(cand: str, base: str) -> list:
    """와일드카드를 실제 파일 목록으로 펼친다. 와일드카드가 없으면 그대로."""
    if not (GLOB_CHARS & set(cand)):
        return [cand]
    pattern = os.path.join(base, os.path.expanduser(cand))
    return glob.glob(pattern) or [cand]


def hidden_in_code(word: str, project_dir: str, sealed: list):
    """파이썬 코드 같은 긴 낱말 안에 봉인 경로 글자가 숨어 있나."""
    for entry, sealed_real, is_dir in sealed:
        rel = entry.rstrip("/")
        texts = [rel + "/" if is_dir else rel, sealed_real]
        if any(t and t in word for t in texts):
            return entry
    return None


def scan(command: str, cwd: str, project_dir: str, sealed: list):
    """명령에서 봉인 항목을 찾는다. 찾으면 (항목, 걸린 낱말), 없으면 None."""
    words = split_words(command)
    base = cwd                                # cd를 따라가며 바뀌는 기준 폴더
    for cmd in split_commands(words):
        # 맨 앞의 VAR=값 들을 건너뛰고 진짜 명령 이름을 찾음
        i = 0
        while i < len(cmd) and "=" in cmd[i] and not cmd[i].startswith("-") and "/" not in cmd[i].split("=")[0]:
            i += 1
        name = os.path.basename(cmd[i]) if i < len(cmd) else ""
        args = cmd[i + 1:] if i < len(cmd) else []

        for k, word in enumerate(cmd):
            # ① 낱말 안에 봉인 경로 글자가 숨어 있나 (python -c "open('data/test.csv')")
            hit = hidden_in_code(word, project_dir, sealed)
            if hit:
                return hit, word
            # find -name '*.py'의 패턴은 파일 이름 규칙이지 펼칠 경로가 아님
            is_find_pattern = name == "find" and k > 0 and cmd[k - 1] in FIND_NAME_OPTS
            # ② 경로로 바꿔서 판정 (따옴표 풀기, 와일드카드 펼치기, 정규화, inode)
            for cand in path_candidates(word):
                paths = [cand] if is_find_pattern else expand_glob(cand, base)
                for path in paths:
                    hit = find_sealed(path, base, sealed)
                    if hit:
                        return hit, word

        # ③ 폴더째 읽는 명령이면 "이 폴더 안에 봉인 항목이 있나"
        reads_dir = name in RECURSIVE_READERS or (name == "find" and FIND_EXEC & set(args))
        if reads_dir:
            targets = [a for a in args if not a.startswith("-")]
            if name in ("grep", "egrep", "fgrep", "rg", "ag", "ack") and not targets[1:]:
                targets = targets[1:] + ["."]  # grep -r 패턴 (폴더 생략) = 현재 폴더
            for t in targets:
                for path in expand_glob(os.path.expandvars(t), base):
                    if os.path.isdir(normalize(path, base)):
                        hit = sealed_inside(path, base, sealed)
                        if hit:
                            return hit, t

        # ④ cd 따라가기
        if name in ("cd", "pushd"):
            target = os.path.expandvars(args[0]) if args else "~"
            if "$" not in target and target != "-":
                base = normalize(target, base)   # 알 수 없는 이동($DIR, cd -)은 따라가지 못함
    return None
