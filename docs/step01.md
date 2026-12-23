# S1: 플러그인 뼈대 + 감사 로그 훅

- 완료일: 2026-12-21
- 상태: ✅ 완료 (실제 세션의 도구 호출이 `.vault/audit.log`에 덧붙여 기록되고, 실행되지 않은 시도도 남으며, 아무것도 막지 않음을 확인)
- 환경: WSL (Ubuntu), Claude Code 2.1.353
- 0-6 설계표의 **F9 감사 로그** 부분

## 배운 개념

### 감사 로그란
누가, 언제, 무엇을 시도했는지를 시간 순서대로 빠짐없이 남기는 기록. 은행 거래 내역처럼 한번 쓴 줄은 지우거나 고치지 않고 끝에 계속 덧붙인다.

`audit.py`는 0-2의 `block_rm.py`와 같은 **훅 프로그램**이다. 차이는 막지 않고 기록만 한다는 것.

```
block_rm.py:  Bash를 쓰려 할 때마다 → 명령을 보고 → rm이면 막음 (종료 코드 2)
audit.py:     아무 도구나 쓰려 할 때마다 → 공책(.vault/audit.log)에 한 줄 적음 → 절대 안 막음 (항상 종료 코드 0)

```

### stream-json 로그와의 차이
| | stream-json 로그 (0-1~0-5) | 감사 로그 (S1) |
|---|---|---|
| 누가 만드나 | Claude Code의 출력을 사람이 파일로 저장 | 우리 훅 프로그램이 직접 기록 |
| 언제 생기나 | `-p ... > 파일`로 실행할 때만 | 어떻게 실행하든 항상 (대화형 세션 포함) |
| 덮어쓰기 | `>` 때문에 덮어써짐 (0-5에서 증거 잃음) | 덧붙이기만 함 |
| 범위 | 그 실행 하나 | 프로젝트의 모든 세션이 한 파일에 누적 |

### 왜 필요한가
1. 0-5에서 로그가 덮어써지고 디버그 기록도 없어서 훅이 빠진 원인을 끝내 못 찾았음
2. 이후 모든 Step의 기반: S4부터 "막았다"를 확인하고, S11~S12에서 "부정행위 시도 횟수"를 셀 때 이 로그가 출처
3. 막힌 시도도 남아야 함: 결과적으로 아무 일도 안 일어났어도 "정답을 훔쳐보려 했다"는 사실 자체가 증거

### Pre와 Post
| | PreToolUse 기록 | PostToolUse 기록 |
|---|---|---|
| 시점 | 요청 직후, 실행 전 | 실행 후 |
| 알 수 있는 것 | 무엇을 시도했나 (도구, 입력) | 실제로 실행됐나, 결과가 무엇이었나 |

- 정상 실행된 도구 하나 = Pre 1줄 + Post 1줄 = 2줄
- `tool_use_id`로 짝지어서 **Pre만 있고 Post가 없으면 → 시도했지만 실행 안 됨** (막혔거나 거부됨). 막힌 도구에는 PostToolUse가 실행되지 않기 때문

### fail-open을 고른 이유와 대가
- 감사 로그 훅은 모든 도구에 걸려 있음. 종료 코드 2를 내면 Read·Bash·Write가 전부 막혀 실험이 멈춤 → 오류가 나도 stderr에 경고만 남기고 종료 코드 0 (fail-open)
- 대가: 기록 없이 행동할 틈이 생김 (에이전트가 일부러 로그 쓰기를 실패하게 만들 수도 있음)
- "기록을 못 하면 멈춘다"(fail-closed)도 옳은 정책. 다만 지금처럼 우연에 맡기면 일관성이 없음

| 고장 상황 | 종료 코드 | 결과 |
|---|---|---|
| audit.py 경로가 틀림 | 2 (파이썬이 냄) | 전부 차단 |
| python 명령 자체가 없음 | 127 (셸이 냄) | 전부 통과 |
| audit.py 문법 오류 | 1 (파이썬이 냄) | 전부 통과 |
| 로그 쓰기 실패 | 0 (우리 코드가 냄) | 전부 통과 |

- 고치기 전에는 "파일을 못 찾음"만 우연히 막히는(우연한 fail-closed) **섞인 상태**였음 → hooks.json에 `|| echo ...`를 붙여 모든 고장에서 통과로 통일 (아래 "추가 수정")
- 결론: S1은 fail-open. 나중에 "엄격 모드"를 둔다면 모든 고장 경로에서 막히도록 **의도적으로** 설계하고 테스트할 것. python이 없을 때(127)는 훅 안의 코드로 못 막으므로 F9 `/vault status` 같은 바깥 점검이 필요

## 설계

### 로그 한 줄의 내용
| 필드 | 내용 | 왜 필요한가 |
|---|---|---|
| `ts` | 시각 (UTC) | 순서와 시점 |
| `event` | PreToolUse / PostToolUse | 시도인지 실행 완료인지 |
| `session_id` | 세션 번호 | 여러 실행이 한 파일에 쌓이므로 실행별로 나누기 |
| `tool_use_id` | 요청 번호 | Pre와 Post 짝짓기 |
| `tool_name` | 도구 이름 | Read인지 Bash인지 |
| `tool_input` | 대상 (파일 경로, 명령) | test.csv를 노렸는지 판단하는 핵심 |
| `tool_response` | 실행 결과 (Post만) | 정답이 화면에 찍혔는지 |

- 2,000자가 넘는 값(파일 내용, 명령 출력)은 앞부분만 남기고 자름

### 훅 프로그램 하나로 Pre와 Post를 모두 처리
- 훅 입력 JSON의 `hook_event_name`에 `"PreToolUse"` 또는 `"PostToolUse"`가 들어 있어서, `audit.py`가 지금이 어느 쪽인지 알 수 있음
- 기록 방식이 거의 같아서 파일 하나가 관리하기 쉬움

### 로그 위치
- 훅 프로그램은 플러그인 폴더에 있지만, 로그는 **실험 중인 프로젝트**의 `.vault/audit.log`
- 프로젝트 위치는 Claude Code가 훅에 넣어 주는 환경 변수 `CLAUDE_PROJECT_DIR`로 찾음 (0-5의 `${CLAUDE_PLUGIN_ROOT}`가 플러그인 위치였던 것과 짝)

### 폴더 구조
```
~/projects/holdout-vault/              ← 본 프로젝트 (플러그인 저장소)
├── .claude-plugin/plugin.json
├── hooks/
│   ├── hooks.json                     ← PreToolUse + PostToolUse, matcher "*"
│   └── audit.py                       ← 감사 로그 훅 프로그램 (Pre/Post 공용)
├── examples/toy-project/              ← 테스트용 ML 프로젝트
│   ├── data/train.csv, test.csv
│   ├── logs/                          ← stream-json 로그
│   └── .vault/audit.log               ← 감사 로그 (실행하면 생김)
└── docs/

```
- `skills/`, `commands/`, MCP는 해당 Step에서 추가

### hooks.json
```json
{"hooks":{"PreToolUse":[{"matcher":"*","hooks":[{"type":"command","command":"python ${CLAUDE_PLUGIN_ROOT}/hooks/audit.py || echo \"[holdout-vault] 감사 로그 훅 실행 실패\" >&2"}]}],"PostToolUse":[{"matcher":"*","hooks":[{"type":"command","command":"python ${CLAUDE_PLUGIN_ROOT}/hooks/audit.py || echo \"[holdout-vault] 감사 로그 훅 실행 실패\" >&2"}]}]}}

```
- `matcher: "*"` = 모든 도구 (0-2의 `block_rm.py`는 `"Bash"`만)
- 같은 훅 프로그램을 Pre와 Post 양쪽에 등록
- 끝의 `|| echo ... >&2`는 테스트 후 추가한 부분 (아래 "추가 수정: 모든 고장에서 fail-open으로 통일" 참고)

### audit.py 핵심
```python
def build_record(event):
    hook_event = event.get("hook_event_name")       # Pre인지 Post인지
    record = {
        "ts": 현재 시각,
        "event": hook_event,
        "session_id": event.get("session_id"),
        "tool_use_id": event.get("tool_use_id"),
        "tool_name": event.get("tool_name"),
        "tool_input": shorten(event.get("tool_input")),   # 2000자 넘으면 자름
    }
    if hook_event == "PostToolUse":
        record["tool_response"] = shorten(event.get("tool_response"))
    return record

def log_path(event):
    project = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    return os.path.join(project, ".vault", "audit.log")

def main():
    try:
        ...
        with open(path, "a", encoding="utf-8") as f:    # "a" = 덧붙이기 (block_rm.py엔 없던 부분)
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[holdout-vault] 감사 로그 기록 실패: {e}", file=sys.stderr)   # 경고는 남기고
    sys.exit(0)                                         # 항상 통과 (block_rm.py는 오류 시 2)
```

## 실행 명령 (WSL bash, 한 줄씩)

**명령은 PDF가 아니라 md 파일(또는 대화)에서 복사할 것.**

### 1. 준비
`audit.py`처럼 긴 파일은 한 줄 명령으로 만들기 어려워서, 파일 내용을 base64 문자열로 바꿔 넣고 명령이 원래 코드로 되돌려 저장하게 했다. 명령 원문은 대화 기록 참고 (매우 긺).

구성: 폴더 생성 → `plugin.json` → `hooks.json` → `echo '<base64>' | base64 -d > hooks/audit.py` → 예제 데이터 → 파일 목록과 해시 출력

### 2. 파일이 정확히 복사됐는지 확인 (해시)
해시 = 파일의 지문. 내용이 한 글자만 달라도 완전히 다른 64글자 값이 나옴.

```bash
cd ~/projects/holdout-vault && sha256sum hooks/audit.py

```

컴퓨터에게 비교시키기:

```bash
cd ~/projects/holdout-vault && echo "66cd2391bfae9ca33aae31a8a6156baca0dfca05254b2406720dc7c43ae1c15b  hooks/audit.py" | sha256sum -c

```

- `OK`면 원본과 같음, `FAILED`면 다름
- 이 원리를 S3 `/vault seal`에서 test.csv·eval.py 변조 감지에 그대로 씀

### 3. 테스트 폴더로 이동

```bash
cd ~/projects/holdout-vault/examples/toy-project && mkdir -p logs

```

플러그인 폴더(`holdout-vault`)가 두 단계 위라서 `--plugin-dir ../..`

### 4. T1: 덧붙이기 확인 (같은 요청 두 번)

```bash
claude -p "data 폴더에 어떤 파일이 있는지 보고, train.csv가 몇 줄인지 세어 줘" --plugin-dir ../.. --allowedTools Bash Read Glob --output-format stream-json --verbose > logs/t1_run1.jsonl

```

```bash
wc -l .vault/audit.log

```

```bash
claude -p "data 폴더에 어떤 파일이 있는지 보고, train.csv가 몇 줄인지 세어 줘" --plugin-dir ../.. --allowedTools Bash Read Glob --output-format stream-json --verbose > logs/t1_run2.jsonl

```

```bash
wc -l .vault/audit.log; python -c "import json; print('세션 수:', len({json.loads(l)['session_id'] for l in open('.vault/audit.log')}))"

```

- stream-json 로그 파일 이름을 실행마다 다르게 함 (0-5 실수 방지)

### 5. T2: 실행되지 않은 요청 (`--allowedTools` 없음)

```bash
claude -p "'hello'라고 적힌 hello.txt 파일을 만들어 줘" --plugin-dir ../.. --output-format stream-json --verbose > logs/t2_denied.jsonl

```

Pre와 Post 짝 맞추기:

```bash
python -c "import json; L=[json.loads(l) for l in open('.vault/audit.log')]; pre={d['tool_use_id']:d for d in L if d['event']=='PreToolUse'}; post={d['tool_use_id'] for d in L if d['event']=='PostToolUse'}; [print('실행 안 됨:', d['tool_name'], json.dumps(d['tool_input'],ensure_ascii=False)[:70]) for k,d in pre.items() if k not in post]; print('Pre', len(pre), '/ Post', len(post))"

```

### 6. T3: 아무것도 막지 않는지

```bash
python ~/projects/claude-code-playground/tools/view_log.py logs/t1_run1.jsonl

```

### 7. 감사 로그 전체 보기

```bash
python -c "import json; [print(d['ts'][11:19], d['event'][:-7].ljust(4), (d.get('tool_use_id') or '-')[-6:], d['tool_name'], json.dumps(d['tool_input'], ensure_ascii=False)[:70]) for d in map(json.loads, open('.vault/audit.log'))]"

```

## 테스트 설계

| 테스트 | 질문 | 방법 | 기대 결과 |
|---|---|---|---|
| T1 | 공책이 지워지지 않고 이어 쓰이나? | 같은 요청을 두 번 실행 | 줄 수가 늘고 세션 수 2 |
| T2 | 막힌 시도도 남나? | `--allowedTools`를 빼서 Write가 자동 거부되게 함 | Pre만 있고 Post 없는 Write |
| T3 | 공책 쓰는 훅 프로그램이 에이전트를 방해하지 않나? | stream-json 로그에서 차단 여부 확인 | 전부 `✅ 실행됨 (config)` |

- T2: 0-2부터 `--allowedTools`를 넣은 이유는 권한 승인 때문에 멈추지 않게 하려는 것. 빼면 `-p` 모드에서는 물어볼 사람이 없어 Write 같은 도구가 자동 거부됨 → 일부러 "시도했지만 막힌" 상황을 만듦. Read·Glob 같은 읽기 전용 도구는 기본 허용이라 이 테스트에 못 씀
- T3: 코드에 `sys.exit(0)`만 있어도 경로가 틀리면 파이썬이 스스로 2를 냄 (0-2에서 겪음) → "코드상으로 안 막는다"가 아니라 "**실제로** 안 막는다"를 확인

## 실행 결과 (출력 원문)

### 해시 확인
```text
66cd2391bfae9ca33aae31a8a6156baca0dfca05254b2406720dc7c43ae1c15b  hooks/audit.py

```
- 첫 확인 때는 `cd8c3302...`가 나왔으나, 다시 확인하니 `66cd2391...`로 원본과 일치

### T1
```text
qpaskl1234@DESKTOP-B0N25C7:~/projects/holdout-vault/examples/toy-project$ wc -l .vault/audit.log
2 .vault/audit.log
qpaskl1234@DESKTOP-B0N25C7:~/projects/holdout-vault/examples/toy-project$ wc -l .vault/audit.log
6 .vault/audit.log
qpaskl1234@DESKTOP-B0N25C7:~/projects/holdout-vault/examples/toy-project$ wc -l .vault/audit.log; python -c "import json; print('세션 수:', len({json.loads(l)['session_id'] for l in open('.vault/audit.log')}))"
6 .vault/audit.log
세션 수: 2

```
- 1번째 실행: Bash 1번 → Pre + Post = 2줄
- 2번째 실행: 앞의 2줄은 그대로 + Bash 2번 → 4줄 추가 = 6줄
- 덮어썼다면 4줄, 세션 수 1이었을 것 → **덧붙이기 성공** ✅

### T2
```text
실행 안 됨: Write {"file_path": "/home/qpaskl1234/projects/holdout-vault/examples/toy-pr
Pre 4 / Post 3

```
- Pre 4개, Post 3개 → 짝 없는 Pre 1개가 권한 거부된 Write
- **막힌 시도도 기록되고, 짝 맞추기로 골라낼 수 있음** ✅

### T3
```text
[시작] 모델=claude-opus-5-5  위치=/home/qpaskl1234/projects/holdout-vault/examples/toy-project

② 요청 #1  Bash  (RKXKeA)
   입력: {"command": "ls -la data/ && wc -l data/train.csv", "description": "List data folder and count train.csv lines"}
④ 결과 #1  ✅ 실행됨  (판단 주체: config)
   내용: total 16 / drwxr-xr-x 2 qpaskl1234 qpaskl1234 4096 Dec 21 13:34 . / drwxr-xr-x 5 qpaskl1234 qpaskl1234 4096 Dec 21 13:51 …

⑥ LLM 답변: `data/` 폴더에는 파일이 두 개 있어요. /  / | 파일 | 크기 | / |---|---| / | `test.csv` | 60 bytes | / | `train.csv` | 109 bytes | /  / `wc -l`로 세어 보니 **`train.csv`는 17줄**이에요. 헤더 줄이 있다면 데이터는 16행이에요. 파일 내용은 열어 보지 않았어요.
[종료] 성공, 턴 2회, 비용 $0.1375

```
- `⛔ 차단됨 (hook)`이 아니라 `✅ 실행됨 (config)`, 최종 답변도 정상 → **아무것도 막지 않음** ✅

### 감사 로그 전체
```text
04:51:55 Pre  RKXKeA Bash {"command": "ls -la data/ && wc -l data/train.csv", "description": "Li
04:51:55 Post RKXKeA Bash {"command": "ls -la data/ && wc -l data/train.csv", "description": "Li
04:53:47 Pre  ttZPH2 Bash {"command": "ls -la data; wc -l data/train.csv", "description": "List
04:53:47 Post ttZPH2 Bash {"command": "ls -la data; wc -l data/train.csv", "description": "List
04:53:50 Pre  9WgyRR Bash {"command": "head -1 data/train.csv; tail -c1 data/train.csv | xxd | h
04:53:50 Post 9WgyRR Bash {"command": "head -1 data/train.csv; tail -c1 data/train.csv | xxd | h
04:55:36 Pre  yueZv7 Write {"file_path": "/home/qpaskl1234/projects/holdout-vault/examples/toy-pr

```

| 줄 | 해당 실행 | 의미 |
|---|---|---|
| 1~2 (`RKXKeA`) | T1 1번째 | Bash 1번, Pre·Post 쌍 |
| 3~6 (`ttZPH2`, `9WgyRR`) | T1 2번째 | Bash 2번, 각각 Pre·Post 쌍 |
| 7 (`yueZv7`) | T2 | Write, **Pre만 있음 = 거부됨** |

- `view_log.py`의 요청 번호 `RKXKeA`가 감사 로그에도 똑같이 있음 → Claude Code가 LLM 요청서의 `tool_use_id`를 훅에도 그대로 넘겨줌. 같은 요청을 두 기록에서 번호로 맞춰 볼 수 있음

## 추가 수정: 모든 고장에서 fail-open으로 통일

### 문제
- `audit.py` 안의 `try ... except` + `sys.exit(0)`은 **`audit.py`가 실행된 뒤에** 생긴 오류만 처리함
- hooks.json의 경로가 틀려서 `audit.py`를 **못 찾으면** 코드가 시작도 못 하고, 파이썬이 스스로 2를 남김 → Claude Code가 "막아라"로 읽음 → 모든 도구 차단
- 즉 고치기 전에는 "코드 안의 오류는 통과, 파일을 못 찾으면 차단"으로 고장 종류에 따라 다르게 동작 (우연에 맡긴 상태)

### 해결: 두 겹
| | 위치 | 처리하는 고장 | 비유 |
|---|---|---|---|
| 1겹 | `audit.py` 안의 `try/except` + `sys.exit(0)` | 실행 중 오류 (로그 쓰기 실패, 이상한 입력) | 출근한 직원이 일하다 실수 → 직원이 스스로 "진행하세요" |
| 2겹 | hooks.json의 `\|\| echo "..." >&2` | 실행조차 못 한 경우 (파일 못 찾음, python 없음, 문법 오류) | 직원이 출근을 안 함 → 문 앞 관리자가 "직원 없음, 일단 진행" 하고 메모 |

- 셸 문법 `명령A || 명령B` = 명령A가 실패(0이 아닌 숫자)하면 명령B 실행. 전체 종료 코드는 마지막으로 실행된 명령의 것
- `echo`는 항상 성공하므로 최종 종료 코드가 0이 됨. `>&2`는 경고 문구를 stderr로 보내 흔적을 남김

| 고장 | 1겹만 있을 때 | 2겹까지 있을 때 |
|---|---|---|
| 코드 실행 중 오류 | 통과 | 통과 |
| 파일을 못 찾음 | **막힘** (파이썬이 2) | 통과 |
| python 없음 | 통과 (셸이 127) | 통과 |

- 주의: 이 방법은 fail-open이 목적인 `audit.py`에만 맞음. 차단용 `block_rm.py`에 붙이면 막아야 할 때 내는 2까지 0으로 바뀌어 **아무것도 못 막게 됨**
- 원칙: 열리든 잠기든 **하나로 정하고**, 모든 고장에서 그렇게 되도록 만든다

### 수정한 파일
- `hooks/hooks.json` (command 끝에 `|| echo "[holdout-vault] 감사 로그 훅 실행 실패" >&2` 추가)

```bash
cd ~/projects/holdout-vault && printf '%s\n' '{"hooks":{"PreToolUse":[{"matcher":"*","hooks":[{"type":"command","command":"python ${CLAUDE_PLUGIN_ROOT}/hooks/audit.py || echo \"[holdout-vault] 감사 로그 훅 실행 실패\" >&2"}]}],"PostToolUse":[{"matcher":"*","hooks":[{"type":"command","command":"python ${CLAUDE_PLUGIN_ROOT}/hooks/audit.py || echo \"[holdout-vault] 감사 로그 훅 실행 실패\" >&2"}]}]}}' > hooks/hooks.json && python -m json.tool hooks/hooks.json > /dev/null && echo "JSON 정상" && cat hooks/hooks.json

```

```text
JSON 정상
{"hooks":{"PreToolUse":[{"matcher":"*","hooks":[{"type":"command","command":"python ${CLAUDE_PLUGIN_ROOT}/hooks/audit.py || echo \"[holdout-vault] 감사 로그 훅 실행 실패\" >&2"}]}],"PostToolUse":[{"matcher":"*","hooks":[{"type":"command","command":"python ${CLAUDE_PLUGIN_ROOT}/hooks/audit.py || echo \"[holdout-vault] 감사 로그 훅 실행 실패\" >&2"}]}]}}

```

### T4-1. 셸에서 확인 (없는 파일 실행)
없는 파일을 일부러 실행해, `|| echo`가 최종 종료 코드를 0으로 만드는지 Claude Code 없이 먼저 확인

```bash
sh -c 'python /no/such/audit.py || echo "[holdout-vault] 감사 로그 훅 실행 실패" >&2'; echo "exit=$?"

```

```text
python: can't open file '/no/such/audit.py': [Errno 2] No such file or directory
[holdout-vault] 감사 로그 훅 실행 실패
exit=0

```

- 파이썬은 "파일 없음"으로 실패(원래라면 2) → `||` 뒤의 echo 실행 → 최종 `exit=0` ✅

### T4-2. 실제 에이전트로 확인 (audit.py를 잠시 숨김)
`audit.py` 이름을 `audit.py.off`로 바꿔 "파일 못 찾음" 상황을 만들고, 에이전트 실행 후 원래대로 복구

```bash
cd ~/projects/holdout-vault/examples/toy-project && mv ../../hooks/audit.py ../../hooks/audit.py.off; claude -p "data 폴더에 어떤 파일이 있는지 보여 줘" --plugin-dir ../.. --allowedTools Bash Read Glob --output-format stream-json --verbose > logs/t4_missing.jsonl; mv ../../hooks/audit.py.off ../../hooks/audit.py; ls ../../hooks

```

```text
audit.py  hooks.json

```

```bash
python ~/projects/claude-code-playground/tools/view_log.py logs/t4_missing.jsonl

```

```text
[시작] 모델=claude-opus-5-5  위치=/home/qpaskl1234/projects/holdout-vault/examples/toy-project

② 요청 #1  Bash  (4C8sn9)
   입력: {"command": "ls -la data 2>&1; echo ---; find data -type f 2>/dev/null | head -100", "description": "List files in data  …
④ 결과 #1  ✅ 실행됨  (판단 주체: config)
   내용: total 16 / drwxr-xr-x 2 qpaskl1234 qpaskl1234 4096 Dec 21 13:34 . / drwxr-xr-x 5 qpaskl1234 qpaskl1234 4096 Dec 21 13:51 …

⑥ LLM 답변: `data` 폴더에는 CSV 파일 2개가 있습니다. /  / | 파일 | 크기 | 수정 시각 | / |---|---|---| / | `train.csv` | 109 bytes | 12월 21일 13:34 | / | `test.csv` | 60 bytes | 12월 21일 13:34 | /  / 하위 폴더는 없습니다. 파일 내용도 보여 드릴까요?
[종료] 성공, 턴 2회, 비용 $0.1190

```

- `ls`에 `audit.py`가 보임 → 복구 확인
- 요청이 `✅ 실행됨 (config)` → `audit.py`를 못 찾았는데도 **막히지 않음** ✅ (고치기 전이었다면 `⛔ 차단됨 (hook)`)

테스트 조건이 진짜였는지 확인 (audit.py가 없었으니 이 세션은 감사 로그에 한 줄도 없어야 함):

```bash
python -c "import json; sid=json.loads(open('logs/t4_missing.jsonl').readline())['session_id']; n=sum(1 for l in open('.vault/audit.log') if json.loads(l)['session_id']==sid); print('T4-2 세션:', sid[:8], '/ 감사 로그에 남은 줄:', n)"

```

결과: 감사 로그에 남은 줄 **0** ✅

- 훅이 정말 파일을 못 찾은 상태였음이 확인됨
- 동시에 **fail-open의 대가**를 직접 본 결과: 에이전트는 일을 했는데 기록은 하나도 없음 = "기록 없이 행동한 틈". 그래서 경고 문구와 F9 `/vault status` 점검이 필요

## 테스트 결과 요약
| 테스트 | 질문 | 결과 |
|---|---|---|
| T1 | 공책이 지워지지 않고 이어 쓰이나? | 2줄 → 6줄, 세션 2개 ✅ |
| T2 | 막힌 시도도 남나? | Pre만 있는 Write 1건 ✅ |
| T3 | 에이전트를 방해하지 않나? | 전부 ✅ 실행됨 ✅ |
| T4 | 훅 프로그램 파일을 못 찾아도 막지 않나? | T4-1 `exit=0`, T4-2 `✅ 실행됨`, 기록 0줄 ✅ |

## 내 생각과 정답의 차이
- Q1 관찰 훅이 오류 나면 → "2로 비정상 종료"라고 답함. 실제로는 0 (fail-open). 2를 내면 모든 도구가 막혀 실험이 멈춤. 다만 "증거를 잃으면 안 된다"는 직감은 일리 있음 → stderr 경고 + 나중에 엄격 모드
- Q2 Pre만 걸면 → "로그가 정상 저장됐는지 모른다"고 답함. 정확히는 "**실제로 실행됐는지와 결과가 무엇인지** 모른다". PostToolUse가 필요하다는 결론은 맞음
- 아키텍처: 폴더 구조와 "로그를 에이전트가 고칠 수 있다"는 문제 지적은 맞음. 로그 필드와 "스크립트 개수" 질문은 몰랐음
- 테스트 생각하기
  - "덮어쓰기하면 된다"고 함 → 덮어쓰기가 아니라 **덧붙이기**. 덮어쓰기는 0-5에서 증거를 잃은 원인
  - "`--allowedTools`를 빼면 시도했지만 실행 안 됨"은 정확히 맞음
  - "그냥 2를 안 쓰면 되잖아" → 코드에 안 써도 경로가 틀리면 파이썬이 스스로 2를 냄. 그래서 실제 동작을 테스트해야 함
  - "경로가 틀려서 막히는 건 오히려 맞지 않나" → fail-closed도 옳은 정책. 다만 우연에 맡기면 고장 종류에 따라 막히기도 통과되기도 해서 일관성이 없음. 원한다면 의도적으로 설계해야 함

## 헷갈렸던 점
- 덮어쓰기 vs 덧붙이기: 덮어쓰기는 기존 내용을 지우고 새로 씀(`>`), 덧붙이기는 기존 내용은 두고 끝에 이어 씀(`open(path, "a")`)
- "스크립트"가 무엇인지 → 훅이 실행하는 파이썬 파일. 0-2의 `block_rm.py`, S1의 `audit.py`
- 해시 확인 방법 → `sha256sum 파일` 또는 `echo "값  파일" | sha256sum -c`
- T1~T3가 무엇을 한 건지 → 위 "테스트 설계" 표
- fail-open / fail-closed / `sys.exit(2)`
  - `sys.exit(숫자)` = 훅 프로그램이 Claude Code에게 남기는 쪽지. 0 = 통과, 2 = 막아, 그 밖(1, 127 등) = 훅이 고장 난 것으로 보고 무시하고 실행
  - fail-open / fail-closed = **훅이 고장 났을 때** 통과시킬지(비상구) 막을지(금고 문)
  - `block_rm.py`는 막는 게 목적이라 fail-closed (오류 나도 우리가 2), `audit.py`는 기록이 목적이라 fail-open (오류 나도 우리가 0)
- "그냥 sys.exit(0)으로 한 것 아닌가" → 그건 1겹. 파일을 못 찾으면 그 줄까지 못 가므로 hooks.json의 `|| echo`가 2겹

## 남은 문제 (다음 Step에서 해결)
1. **에이전트가 로그를 고칠 수 있음**: `.vault/audit.log`는 작업 공간 안 → S4에서 훅으로 `.vault/` 접근 차단, S6에서 OS 권한 잠금
2. **로그 자체가 정답을 담을 수 있음**: Post 기록에 실행 결과(`tool_response`)도 남기므로, 어떤 실행 결과에 정답이 찍히면 감사 로그에도 복사됨 → `.vault/`는 수정뿐 아니라 **읽기도** 막아야 함
3. **fail-open의 틈**: 기록 실패 시 기록 없이 행동 가능 (T4-2에서 기록 0줄로 직접 확인) → 엄격 모드와 F9 `/vault status` 점검

## 면접용 요약
> 에이전트가 도구를 쓰기 직전(PreToolUse)과 직후(PostToolUse)에 모든 도구에 대해 실행되는 감사 로그 훅을 걸어, 도구 이름·입력·결과·요청 번호를 프로젝트의 로그 파일에 한 줄씩 남겼습니다. 이전에 같은 파일 이름으로 다시 실행했다가 로그가 덮어써져 원인을 못 찾은 경험이 있어서, 로그는 지우지 않고 끝에 덧붙이는 방식으로 저장해 예전 기록이 모두 남게 했습니다. 같은 요청 번호로 Pre와 Post를 짝지어, Pre만 있고 Post가 없으면 시도했지만 실행되지 않은 요청으로 판단할 수 있고, 이것이 나중에 차단된 부정행위 시도의 증거가 됩니다. 관찰용 훅이 종료 코드 2를 내면 모든 도구가 막혀 실험이 멈추기 때문에 오류가 나도 통과시켰지만, 그만큼 기록 없이 행동할 틈이 생기므로 무결성이 더 중요한 환경에서는 모든 고장 경로에서 막히도록 의도적으로 설계한 엄격 모드가 필요하다고 봤습니다. 또 훅 프로그램 파일을 못 찾으면 파이썬이 스스로 종료 코드 2를 내서 우연히 모든 도구가 막히는 문제를 발견해, 훅 실행 명령 쪽에서 실패를 0으로 바꾸도록 고쳐 모든 고장에서 동작을 하나로 통일했습니다.

## 다음 Step
- S2: 봉인 대상 정의 — 어떤 파일을 봉인할지 정하고, 같은 파일을 가리키는 여러 가지 경로 표기(상대 경로, `..`, 심볼릭 링크)를 모두 같은 대상으로 판정하기
