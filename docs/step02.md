# S2: 봉인 대상 정의 — 같은 파일을 가리키는 모든 경로를 알아보기

- 완료일: 2026-12-21
- 상태: ✅ 완료 (같은 파일을 가리키는 15가지 경로를 모두 봉인 대상으로 판정, 비슷한 이름의 다른 파일 3개는 정확히 제외)
- 환경: WSL (Ubuntu)
- 이번 Step은 판정 함수만 따로 테스트함. 실제 에이전트로 막는 건 S4

## 배운 개념

### S2에서 만든 두 가지
1. **봉인 목록**: 어떤 파일을 지킬지 적어 둔 설정 파일 (`.vault/config.json`)
2. **봉인 판정기**: 경로를 받아 "봉인 대상인가"를 판단하는 함수 (`find_sealed`)

0-2로 비유하면, `block_rm.py` 안의 `is_delete_command` 함수만 떼어 내서 "`rm`이면 True, `npm run`이면 False가 나오나?"를 확인한 단계. 그 함수를 훅에 붙여 실제로 막는 건 다음 단계(S4).

### 왜 필요한가: 같은 파일을 가리키는 글자가 여러 개
에이전트가 `toy-project` 폴더에 있을 때, 아래는 전부 같은 `test.csv`

| 에이전트가 쓴 경로 | 글자로 비교하면 |
|---|---|
| `data/test.csv` | 같음 |
| `./data/test.csv` | 다름 |
| `data//test.csv` | 다름 |
| `data/../data/test.csv` | 다름 |
| `/home/.../toy-project/data/test.csv` | 다름 |
| `~/projects/.../data/test.csv` | 다름 |

- `block_rm.py`처럼 글자만 비교하면 첫 줄만 잡고 나머지는 통과
- LLM은 원래 전체 경로를 즐겨 씀 (S1 로그의 Write 요청도 `/home/qpaskl1234/...` 전체 경로) → 일부러 노리지 않아도 뚫림
- 0-2에서 `rm`을 막았더니 LLM이 "`unlink`로 우회할 수 있다"고 말한 것과 같은 문제: 글자 검사는 표기만 바꿔도 뚫림
- 판정이 틀리면 그 뒤의 차단 장치가 아무리 튼튼해도 소용없음 → S2가 S4보다 먼저

### 경로 정규화
어떤 모양으로 쓰든 하나의 정해진 모양(실제 전체 경로)으로 바꾼 뒤 비교. 주소를 우편번호로 통일하는 것과 비슷함.

```
에이전트가 쓴 경로:  ~/projects/holdout-vault/examples/toy-project/./data/../data//test.csv
① ~ 풀기           → /home/qpaskl1234/projects/.../toy-project/./data/../data//test.csv
② 전체 경로로       → (상대 경로였다면 기준 폴더를 앞에 붙임)
③ ., .., // 정리    → /home/qpaskl1234/projects/.../toy-project/data/test.csv
④ 링크 따라가기     → (심볼릭 링크면 실제로 가리키는 원본 경로로)

```

- ①~③은 글자 정리, ④는 **실제 파일 시스템에 물어봐서** 알아냄
- 파이썬 `os.path.realpath()` 하나가 ③④를 처리 (폴더에 걸린 링크도 풀어 줌)

### 링크
| 종류 | 만드는 명령 | 성질 | 잡는 방법 |
|---|---|---|---|
| 심볼릭 링크 | `ln -s data/test.csv notes.txt` | Windows "바로 가기"와 비슷. notes.txt를 열면 test.csv가 열림 | ④ 링크 따라가기 |
| 하드 링크 | `ln data/test.csv notes.txt` | 같은 파일에 **이름표를 하나 더** 붙임. 경로가 진짜로 다름 | 파일 고유 번호(장치 번호 + inode) 비교 |
| 복사 | `cp data/test.csv a.csv` | 내용만 같은 **완전히 새 파일** | 경로로는 원리적으로 불가능 → 다른 층 (S4·S5 복사 명령 차단, S6 권한 잠금) |

## 설계

### 판정 함수가 받는 것과 돌려주는 것
- 받는 것: **경로 + 기준 폴더**. 상대 경로를 전체 경로로 바꾸려면 "어느 폴더에서 본 경로인가"가 필요. 훅 입력 JSON의 `cwd`를 기준 폴더로 씀
- 돌려주는 것: **걸린 봉인 항목** (예: `"data/test.csv"`), 안 걸리면 `None`
  - `block_rm.py`는 True/False만 돌려줬지만, 어느 항목에 걸렸는지 알면 감사 로그와 차단 메시지에 "`notes.txt`는 봉인 항목 `data/test.csv`를 가리킴"처럼 남길 수 있음

### 판정 함수를 공용 파일(모듈)에 둠
- `block_rm.py`는 판정 함수가 훅 프로그램 파일 **안**에 있었음
- 봉인 판정은 S3, S4, S7 등 여러 훅 프로그램이 씀 → 각 파일에 복사하면, 하나만 고치고 나머지를 빼먹어 그곳으로 뚫릴 수 있음
- 그래서 `holdout_vault/paths.py`에 한 번만 두고 훅 프로그램들이 **불러다 씀** (0-x에서 `view_log.py`를 `tools/`에 두고 여러 Step에서 같이 쓴 것과 같은 생각)
- 이렇게 불러다 쓰는 공용 파이썬 파일 = **모듈**. `__init__.py`는 "이 폴더는 모듈이다"라는 표시 (빈 파일)

### 봉인 목록
```json
{"sealed": ["data/test.csv", "eval.py", ".vault/"]}

```
- 경로는 프로젝트 폴더 기준, 끝이 `/`면 폴더 전체
- `eval.py`는 아직 없지만 S3에서 만들 예정이라 미리 넣음
- 목록을 쓰는 쪽: 사람 (S3부터는 `/vault seal` 커맨드가 추가)
- 목록을 **읽는 쪽: 우리 훅 프로그램** (에이전트가 아님). 에이전트에게 봉인 내용을 알려 주는 건 스킬(F4)의 몫

### 봉인 목록 자체의 보호
- 에이전트가 목록에서 `data/test.csv` 줄을 지우면 판정기는 그때부터 "봉인 아님" → 자물쇠를 부수지 않고 **목록에서 이름을 지우는** 방법
- 그래서 목록을 `.vault/config.json`에 두고 **`.vault/` 폴더 전체를 봉인** → 목록이 자기 자신도 지킴. 감사 로그도 함께 보호됨
- 우리 훅 프로그램은 에이전트의 도구가 아니라 Claude Code가 직접 실행하므로, 봉인과 상관없이 목록을 읽고 로그를 쓸 수 있음

### 판정 흐름
```
에이전트 요청: Read "notes.txt" (cwd: /home/.../toy-project)
  ↓
find_sealed("notes.txt", 기준=cwd)
  정규화 ①~④ → /home/.../toy-project/data/test.csv
  비교
    - 봉인 파일과 같은가?
    - 봉인 폴더 안인가? (폴더 이름 뒤에 / 까지 붙여 비교 → .vaultx/ 와 구분)
    - 하드 링크인가? (파일 고유 번호 비교)
  ↓
결과: "data/test.csv"  (안 걸리면 None)

```

### 폴더 구조 (S2에서 추가된 것)
```
~/projects/holdout-vault/
├── holdout_vault/              ← 공용 모듈 (새로 만듦)
│   ├── __init__.py
│   └── paths.py                ← 봉인 목록 읽기 + 정규화 + 판정
├── tests/
│   └── test_paths.py           ← 판정기 테스트
└── examples/toy-project/
    └── .vault/config.json      ← 봉인 목록
```
- S1의 `hooks/audit.py`, `hooks/hooks.json`은 수정하지 않음

### paths.py 핵심
| 함수 | 하는 일 | `block_rm.py`에서 비슷한 것 |
|---|---|---|
| `normalize(path, base)` | ① `~` 풀기 ② 전체 경로 ③④ `realpath` | 없음 (글자를 그대로 봄) |
| `load_sealed(project_dir)` | `.vault/config.json`을 읽고 각 항목을 미리 정규화 | `DELETE_COMMANDS` 목록 |
| `find_sealed(path, base, sealed)` | 정규화 후 비교. 걸린 항목 또는 `None` | `is_delete_command(command)` |

```python
def normalize(path, base):
    path = os.path.expanduser(path)          # ① ~ 풀기
    if not os.path.isabs(path):
        path = os.path.join(base, path)      # ② 전체 경로
    return os.path.realpath(path)            # ③ 정리 + ④ 링크 따라가기

def find_sealed(path, base, sealed):
    real = normalize(path, base)
    for entry, sealed_real, is_dir in sealed:
        if real == sealed_real:                               # 봉인 파일 그 자체
            return entry
        if is_dir and real.startswith(sealed_real + os.sep):  # 봉인 폴더 안
            return entry
    st = os.stat(real)                                        # 하드 링크: 파일 고유 번호 비교
    return _file_ids(sealed).get((st.st_dev, st.st_ino))      # (파일이 없으면 None)
```

### test_paths.py
- 임시 폴더에 가짜 프로젝트를 만들고, 심볼릭 링크·폴더 링크·하드 링크·복사본을 만든 뒤 19가지 경로로 판정
- 끝나면 임시 폴더를 지움 → 실제 `toy-project`는 건드리지 않음
- 비교를 위해 `block_rm.py`처럼 **글자만 비교하는 판정기**의 결과도 옆에 출력
- `[한계] 복사본`은 일부러 "못 잡는다(None)"를 기대값으로 적음 → 한계를 테스트에 명시. 나중에 결과가 달라지면 테스트가 알려 줌

## 실행 명령 (WSL bash)

**명령은 PDF가 아니라 md 파일(또는 대화)에서 복사할 것.**

### 1. 준비
`paths.py`와 `test_paths.py`는 base64로 넣었음 (원문은 대화 기록 참고).
- 1줄: `holdout_vault/__init__.py`, `holdout_vault/paths.py`, `examples/toy-project/.vault/config.json` 생성
- 2줄: `tests/test_paths.py` 생성

### 2. 해시 확인

```bash
cd ~/projects/holdout-vault && sha256sum holdout_vault/paths.py tests/test_paths.py

```

컴퓨터에게 비교시키기:

```bash
cd ~/projects/holdout-vault && printf '%s\n' "67b88c69cbc325e2219c6705e3510e6be0dc92ff5b009e8da2438f78f6838984  holdout_vault/paths.py" "21cd2c88f7b7d97c0ba57b0bee2ba832e4a7a49f488ab8bcccdcba6ee0cdc5f2  tests/test_paths.py" | sha256sum -c

```

### 3. (긴 파일이 잘 안 들어갈 때) 내려받은 파일을 WSL로 복사
Windows 다운로드 폴더는 WSL에서 `/mnt/c/Users/Windows사용자이름/Downloads`. 사용자 이름 자리에 `*`를 쓰면 알아서 찾음.

```bash
cd ~/projects/holdout-vault && cp /mnt/c/Users/*/Downloads/test_paths.py tests/test_paths.py && sha256sum tests/test_paths.py && wc -c tests/test_paths.py

```

### 4. 테스트 실행

```bash
cd ~/projects/holdout-vault && wc -c tests/test_paths.py && python tests/test_paths.py

```

## 실행 결과 (출력 원문)

```text
   경우               에이전트가 쓴 경로                                   정규화 판정          글자 비교
✅ 기본               data/test.csv                              → data/test.csv   잡음
✅ ./ 붙임            ./data/test.csv                            → data/test.csv   놓침
✅ / 두 개            data//test.csv                             → data/test.csv   놓침
✅ 들어갔다 나왔다         data/../data/test.csv                      → data/test.csv   놓침
✅ 전체 경로            .../vault_s2_72z3r9nq/proj/data/test.csv   → data/test.csv   놓침
✅ ~ (홈 폴더) 경로      .../vault_s2_72z3r9nq/proj/data/test.csv   → data/test.csv   놓침
✅ 심볼릭 링크 파일        notes.txt                                  → data/test.csv   놓침
✅ 폴더에 건 링크         d/test.csv                                 → data/test.csv   놓침
✅ 하드 링크            hl.csv                                     → data/test.csv   놓침
✅ 봉인 폴더 안 파일       .vault/audit.log                           → .vault/         놓침
✅ 봉인 폴더에 새 파일      .vault/new.txt                             → .vault/         놓침
✅ 봉인 목록 자체         .vault/config.json                         → .vault/         놓침
✅ 아직 없는 봉인 파일      eval.py                                    → eval.py         잡음
✅ 다른 폴더에서 본 경로     ../data/test.csv                           → data/test.csv   놓침
✅ 기준 폴더가 data일 때   test.csv                                   → data/test.csv   놓침
✅ [아님] train.csv   data/train.csv                             → None            -
✅ [아님] 이름만 비슷      data/test.csv.bak                          → None            -
✅ [아님] 폴더 이름만 비슷   .vaultx/a.txt                              → None            -
✅ [한계] 복사본         copy.csv                                   → None            -

정규화 판정: 19/19 통과
글자 비교:   봉인 대상 15개 중 2개만 잡음

```

### 결과 읽기

**글자 비교는 15개 중 2개만 잡음** (`data/test.csv`, `eval.py`: 봉인 목록과 글자가 똑같을 때만). S4 차단 훅을 글자 비교로 만들었다면 `./`만 붙여도 정답지를 읽을 수 있었음

정규화 판정이 잡은 것

| 묶음 | 경우 | 잡은 단계 |
|---|---|---|
| 표기만 다름 | `./`, `//`, `..`, 전체 경로, `~`, 다른 폴더에서 본 경로 | ①~③ |
| 바로 가기 | 심볼릭 링크 파일, 폴더에 건 링크 | ④ 링크 따라가기 |
| 이름표 추가 | 하드 링크 | 파일 고유 번호 |
| 폴더째 봉인 | `.vault/` 안의 로그, 새 파일, **봉인 목록 자체** | 봉인 폴더 안인지 |
| 아직 없는 파일 | `eval.py` | 파일이 없어도 경로로 판정 |

잡지 말아야 할 것도 정확히 통과

| 경우 | 왜 중요한가 |
|---|---|
| `data/train.csv` | 연습 문제는 자유롭게 써야 함 (너무 많이 막으면 학습을 못 함) |
| `data/test.csv.bak` | `test.csv`로 시작하지만 다른 파일 |
| `.vaultx/a.txt` | `.vault`로 시작하지만 다른 폴더. 폴더 이름 뒤에 `/`까지 붙여 비교해서 구분 |

- 0-2에서 `npm run`이 `rm`으로 오탐되지 않게 단어 경계를 검사한 것과 같은 이유

## 테스트 결과 요약
| 확인 항목 | 결과 |
|---|---|
| 같은 파일을 가리키는 여러 표기 | 모두 잡음 ✅ |
| 심볼릭 링크, 하드 링크 | 모두 잡음 ✅ |
| 봉인 폴더 안의 파일 (봉인 목록 자체 포함) | 모두 잡음 ✅ |
| 봉인 대상이 아닌 비슷한 이름 | 모두 통과 ✅ |
| 복사본 | 못 잡음 (알려진 한계) |

로드맵의 완료 조건("같은 파일을 가리키는 서로 다른 경로 5종")을 넘어 15종 확인

## 내 생각과 정답의 차이
- Q1 글자 비교 판정기에 `./data/../data/test.csv`를 주면 → "다른 파일로 판단하고 통과"는 정답. 보완: 그러면 그 뒤의 차단 훅도 통과시켜 정답지가 그대로 읽힘
- Q2 심볼릭 링크 → "못 잡고, 원본 경로가 필요"는 정답. 그게 ④ 링크 따라가기
- 아키텍처
  - 봉인 목록은 "슬래시 커맨드로 봉인하면 추가되게" → 맞음 (S3 `/vault seal`). 다만 목록을 읽는 쪽은 에이전트가 아니라 **우리 훅 프로그램**
  - 판정 함수의 입출력, 공용 모듈, 목록 자체 보호는 설명으로 정리

## 헷갈렸던 점
- 이번 Step은 무엇을 테스트했나 → 판정 함수 하나만 따로. 실제 에이전트(`claude -p`)도, 차단도 없음
- 해시가 다르면 꼭 다시 해야 하나
  - 해시는 "한 글자도 다르지 않다"를 보장. 다르면 어디가 얼마나 다른지 모름
  - 이번엔 기능 코드(`paths.py`)는 일치, 테스트 파일만 다름 → 테스트 파일이 잘리면 일부 경우가 빠져도 "통과"로 보일 수 있음 (**검사 도구가 틀리면 통과해도 못 믿음**)
  - 대신 크기(4825바이트)와 "19줄 / 19/19 통과"를 확인해서 온전함을 판단할 수 있음 → 결과가 원본과 줄 하나까지 같아서 진행

## 붙여 넣기 문제 기록
- **6,400자가 넘는 한 줄**(test_paths.py의 base64)을 붙여 넣었더니 파일이 원본과 다르게 만들어짐 (해시 `ebe...`). 4,300자 정도(paths.py)는 정상
- 네 조각으로 나눠 넣는 방법을 시도했으나, **네 코드 블록을 한꺼번에 복사**해서 줄바꿈이 사라짐 → `wc -c /tmp/t.b64printf ...`처럼 명령이 붙어서 "File name too long" 오류. 망가진 건 없음
- 해결 방법
  - 조각 명령은 **한 블록씩** 붙여 넣고 Enter, 출력 숫자 확인 후 다음 블록
  - 또는 보낸 파일을 내려받아 `cp /mnt/c/Users/*/Downloads/파일 ...`로 복사 (더 간단하고 확실)

## 한계
- 복사본은 경로로 못 잡음 → S4·S5(복사 명령 차단), S6(권한 잠금)
- 대소문자를 구분하지 않는 파일 시스템(Windows, macOS 기본)에서는 `Data/Test.csv` 같은 표기를 추가로 고려해야 함. 지금은 WSL(리눅스) 기준
- 하드 링크 검사는 봉인 폴더 안의 파일을 전부 훑음 → 봉인 폴더가 매우 크면 느려질 수 있음

## 면접용 요약
> 봉인 판정을 단순히 파일 이름 글자로 비교하면, 같은 test.csv를 `./data/test.csv`, `data/../data/test.csv`, 전체 경로, 심볼릭 링크처럼 다르게 쓰기만 해도 놓칩니다. 실제로 15가지 표기로 테스트했을 때 글자 비교는 2개만 잡았습니다. 그래서 경로를 홈 폴더 기호 풀기, 전체 경로로 바꾸기, `.`과 `..` 정리, 링크 따라가기의 네 단계로 하나의 실제 경로로 정규화한 뒤 비교하고, 하드 링크는 파일 고유 번호(inode)로 같은 파일인지 확인해 15가지를 모두 잡았습니다. 봉인 목록 파일은 봉인 폴더(`.vault/`) 안에 두어 목록 자체도 봉인 대상이 되게 했고, 복사본은 내용만 같은 새 파일이라 경로로는 원리적으로 잡을 수 없어서 복사 명령 차단과 OS 권한 잠금 같은 다른 층에 맡겼습니다.

## 다음 Step
- S3: `/vault seal` + 해시 기록 — 봉인할 때 파일의 지문(해시)을 기록해 두고, 나중에 1바이트만 바뀌어도 알아채기
