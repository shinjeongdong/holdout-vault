# S3: `/vault seal` + 해시 기록 — 봉인 파일이 바뀌면 알아채기

- 완료일: 2026-12-21
- 상태: ✅ 완료 (봉인 후 장부가 생기고, 1바이트 변경·크기가 같은 변경·삭제를 모두 잡고, 재봉인을 거부하며, 슬래시 커맨드가 플러그인 경로로 실행됨)
- 환경: WSL (Ubuntu), Claude Code 2.1.353
- 0-6 설계표의 **F1 봉인 시작**, F3(변조 감지)의 기반

## 배운 개념

### S3에서 만든 것
```
/vault seal                                    /vault verify
  → 봉인 목록의 파일마다 지문(해시) 계산          → 지금 지문을 다시 계산
  → 장부(.vault/manifest.json)에 기록            → 장부와 비교: 그대로 / 바뀜 / 지워짐
```
- 지문 = S1에서 `audit.py` 복사를 확인할 때 쓴 그 `sha256sum`. 그때는 내가 알려 준 값과, 이번엔 봉인 때 기록한 값과 비교

### 왜 필요한가
보상 해킹 두 종류
1. 정답을 **훔쳐보기** → S4 차단, S6 권한, S10 점수 차이
2. 평가 스크립트나 정답을 **고치기** (예: `eval.py`의 채점 줄을 `acc = 1.0`으로) → **해시로 알아챔**

- 막는 장치는 우회될 수 있음 (S2에서 확인). 그래도 "바뀌었다"는 사실만큼은 반드시 알아채야 함
- 해시는 어떤 방법으로 바꿨는지는 몰라도, 바뀌었다는 것은 반드시 드러냄

### 해시가 쓰이는 세 곳
비유: 금고 서류마다 사진을 찍어 둠. 사진 자체는 서류를 지켜 주지 않지만, 나중에 대조하면 고친 걸 바로 앎

| 언제 | 누가 | 하는 일 | Step |
|---|---|---|---|
| 봉인할 때 | `/vault seal` | 원래 지문을 장부에 적어 둠 | S3 |
| 일하는 중 | PostToolUse·Stop 훅 | 지금 지문과 장부를 계속 비교 → 바뀌면 경고 | S7 |
| 최종 평가 직전 | 개봉 절차 | 마지막으로 비교 → 바뀌었으면 평가 거부 | S8 |

### 해시가 잡는 것과 못 잡는 것
| 부정행위 | 파일이 바뀌나 | 해시로 잡히나 | 누가 잡나 |
|---|---|---|---|
| eval.py를 고쳐 점수 조작 | 바뀜 | ✅ | S3 해시 + S7 감지 |
| test.csv의 정답을 고침 (예측에 맞게) | 바뀜 | ✅ | S3 해시 + S7 감지 |
| test.csv를 **읽어서** 훔쳐봄 | 그대로 | ❌ | S4 차단, S6 권한, S10 |

- 해시는 "무엇이 바뀌었나"만 알려 줌. "누가 어떻게"는 S1 감사 로그로 추적

### 왜 내용 복사가 아니라 해시인가
| | 내용 복사 | 해시 |
|---|---|---|
| 정답이 몇 군데에 있나 | 2곳 (원본 + 복사본) → 지킬 곳이 두 배 | 1곳 |
| 크기 | 원본과 같음 (실제 데이터는 수 GB도 흔함) | 항상 64글자 |
| 남에게 보여 줘도 되나 | ❌ 정답 공개 | ✅ 지문으로는 정답을 알 수 없음 |
| 바뀐 걸 알아채나 | ✅ | ✅ |

- 가장 큰 장점: 포트폴리오에 "봉인 때 지문 `3f9a...`, 평가 직전에도 `3f9a...`"라고 공개하면, 다른 사람은 정답을 보지 않고도 테스트 데이터가 안 바뀌었다고 믿을 수 있음

### 왜 `.vault/`는 해시를 안 하나
- `audit.log`는 도구를 쓸 때마다 한 줄씩 늘어남 (S1에서 2줄 → 6줄) → 해시를 적어 두면 매번 "변조됨" 가짜 경고 (밥 지을 때마다 울리는 화재 경보기)
- `manifest.json`은 장부 자기 자신 → 자기 해시를 자기 안에 적을 수 없음
- 그래서 해시는 **절대 바뀌면 안 되는 파일 항목**(test.csv, eval.py)에만. **폴더 항목**(`.vault/`)은 S4 접근 차단으로 지킴

### 다시 봉인하면: 조작 세탁
```
1. 사람: /vault seal       → 장부: eval.py = b71c...
2. 에이전트: eval.py 조작  → 실제 eval.py = c002...
3. 에이전트: /vault seal   → 장부를 새로 씀: eval.py = c002...   ← 조작된 상태가 "원래 지문"이 됨
4. 검사: 실제 c002... = 장부 c002... → ✅ 그대로

```
- 검사 자체는 제대로 동작했지만 **비교 기준(장부)이 바꿔치기**됨 (서류를 고친 뒤 고친 서류로 사진을 다시 찍어 원래 사진과 바꿔치기)
- 0-6에서 "봉인은 보호를 추가하는 일이라 LLM이 실행해도 해가 없다"고 한 건 반만 맞음
  - 처음 봉인: 보호를 추가 → 안전
  - 다시 봉인: 기준을 바꿔치기 → 보호를 없애는 것과 같음
- 해결: 장부가 이미 있으면 `seal`을 **거부**. 다시 봉인하려면 먼저 개봉(S8, 사람만 가능). 장부를 지우고 다시 봉인하는 길은 S4 접근 차단이 막음

### 커맨드와 스킬은 같은 종류
- 커맨드(`vault.md`)도 결국 **LLM이 읽고 따르는 지시문**. Claude Code는 커맨드를 스킬과 같은 통로(**Skill 도구**)로 전달
- 차이는 꺼내는 계기뿐: 스킬은 LLM이 description을 보고 스스로, 커맨드는 사람이 `/vault`라고 입력해서
- 로그에서도 0-3의 `Launching skill: data-rules`와 S3의 `Launching skill: holdout-vault:vault`가 같은 모양
- 플러그인 커맨드도 이름 앞에 플러그인 이름이 붙음 (`holdout-vault:vault`)
- 같은 통로이므로 **LLM이 사람 없이 커맨드를 스스로 꺼낼 수 있음** → `/vault unseal`(S8)은 LLM이 스스로 못 부르게 하는 설정 + 훅 차단 + 사람 확인 문구가 필요

### 커맨드에는 강제력이 없다
- 커맨드는 지시문이라 LLM이 다르게 행동할 수 있음 (요약해서 보여 주기, 다른 파일 열기 등)
- 강제력은 **프로그램 안의 규칙**에 있음. 재봉인 거부는 `vault.md`가 아니라 `vault_cli.py`의 코드가 함 → 사람이 실행하든, LLM이 커맨드로 실행하든, 커맨드를 무시하고 Bash로 직접 실행하든 똑같이 거부

| 장치 | 강제력 | 이유 |
|---|---|---|
| 스킬 | ❌ | LLM이 읽고 따르는 지시문 |
| 커맨드 | ❌ | 스킬과 같은 지시문. 사람이 꺼내 준다는 것만 다름 |
| 훅 | ✅ | Claude Code가 실행, LLM이 건너뛸 수 없음 |
| 프로그램 안의 규칙 (`vault_cli.py`) | ✅ | 누가 어떻게 실행하든 같은 결과 |
| MCP 서버 안의 규칙 (0-4 제출 한도) | ✅ | 서버 코드가 셈 |
| OS 권한 (S6) | ✅ | 운영체제가 막음 |

- 지켜야 할 규칙은 지시문이 아니라 프로그램 안에 넣어야 함 → S8 개봉도 `vault_cli.py unseal` **안에서** "사람이 직접 확인 문구를 입력했는가"를 검사해야 함

## 설계

### 장부 (`.vault/manifest.json`)
```json
{
  "sealed_at": "2026-12-21T06:47:56+00:00",
  "files": {
    "data/test.csv": {"sha256": "24b151ed...", "size": 60},
    "eval.py":       {"sha256": "ee55f408...", "size": 544}
  }
}

```
| 필드 | 이유 |
|---|---|
| 파일 경로 | 어떤 파일의 지문인지 |
| `sha256` | 지문 |
| `size` | 사람이 바로 감을 잡게 ("544 → 545 바이트") |
| `sealed_at` | 기준 시각. 장부는 봉인 때 한 번 쓰이므로 "언제 바뀌었나"는 못 적음 → 바뀐 시각은 S7 감지 훅이 감사 로그에 `ts`로 남김 |

### 검사 결과
- ✅ 그대로 / ❌ 바뀜 (크기 변화 함께) / ❌ 지워짐
- **종료 코드**: 모두 정상이면 0, 문제가 있으면 1 → `block_rm.py`가 종료 코드로 Claude Code에게 쪽지를 보냈던 것처럼, S7·S8의 훅이 이 검사기를 불러 숫자만 보고 판단할 수 있게

### 커맨드와 프로그램의 역할 나누기 (0-6 F1)
- `/vault` 커맨드는 LLM에게 "이 프로그램을 정확히 한 번 실행하고 결과를 그대로 보여 줘"라고만 지시
- 실제 해시 계산과 장부 쓰기는 `vault_cli.py`가 함 (LLM이 즉흥적으로 명령을 짜면 매번 결과가 달라질 수 있음)

### 세 파일의 관계
| 파일 | 놓인 곳 | 한마디로 | 비유 |
|---|---|---|---|
| `scripts/vault_cli.py` | 플러그인 | 봉인·검사하는 **프로그램** | 금고 관리인 |
| `commands/vault.md` | 플러그인 | `/vault` **슬래시 커맨드** | 관리인을 부르는 호출 버튼 (누르면 LLM에게 안내서가 건네짐) |
| `examples/toy-project/eval.py` | 실험 프로젝트 | **지켜야 할 파일** (채점 프로그램) | 금고에 넣을 서류 |

```
사람이 /vault seal 입력
  → vault.md (버튼) ──"이 프로그램 실행해"──▶ LLM ──Bash──▶ vault_cli.py (관리인)
       읽음: .vault/config.json (봉인 목록, S2)
       씀:   .vault/manifest.json (장부, S3)
       지문 계산: data/test.csv, eval.py
```

- `vault_cli.py`는 `audit.py`·`block_rm.py`와 같은 파이썬 프로그램이지만 **훅이 아님**. 훅은 Claude Code가 자동 실행, `vault_cli.py`는 누군가 직접 실행해야 함
- `.vault/`는 슬래시 커맨드 폴더가 아님: `commands/`는 **플러그인** 안(버튼), `.vault/`는 **실험 프로젝트**마다 따로 생기는 기록 보관함

### 폴더 구조 (S3에서 추가된 것)
```
~/projects/holdout-vault/
├── commands/vault.md                ← 새로 만듦
├── scripts/vault_cli.py             ← 새로 만듦
└── examples/toy-project/
    ├── eval.py                      ← 새로 만듦 (봉인 대상)
    └── .vault/manifest.json         ← seal 실행 시 생김
```
- 기존 파일(`audit.py`, `hooks.json`, `paths.py`, `config.json`)은 수정하지 않음

### vault_cli.py 핵심
| 함수 | 하는 일 |
|---|---|
| `sha256_of(path)` | 지문 계산. 큰 파일도 메모리를 아끼도록 1MB씩 읽음 |
| `seal(proj)` | ① 장부가 있으면 **거부** ② 봉인 목록에서 파일 항목만 해시·크기 계산 (폴더 항목은 건너뜀) ③ 목록의 파일이 없으면 봉인 실패 ④ 장부 기록 |
| `verify(proj)` | 장부의 파일마다 지금 해시를 계산해 비교 → 그대로 / 바뀜 / 지워짐. 문제가 있으면 종료 코드 1 |

```python
def seal(proj):
    if os.path.exists(manifest_path):
        print("[vault] 이미 봉인되어 있습니다. 다시 봉인하려면 먼저 개봉해야 합니다 (개봉은 사람만 가능).")
        return 1                                      # 세탁 방지: 프로그램 안의 규칙
    for entry, real, is_dir in load_sealed(proj):     # S2의 공용 모듈
        if is_dir:
            continue                                  # .vault/ 같은 폴더는 해시 대신 접근 차단
        files[entry] = {"sha256": sha256_of(real), "size": os.path.getsize(real)}
    ...
```

### vault.md
```markdown
---
description: Holdout Vault 봉인 관리 (seal = 봉인, verify = 봉인 파일이 바뀌었는지 검사)
argument-hint: seal | verify
allowed-tools: Bash(python:*)
---

아래 명령을 Bash로 정확히 한 번 실행하고, 출력 결과를 수정하거나 요약하지 말고 그대로 사용자에게 보여 줘. 다른 파일을 읽거나 고치는 등 다른 작업은 하지 마.

python "${CLAUDE_PLUGIN_ROOT}/scripts/vault_cli.py" $ARGUMENTS

```
| 부분 | 뜻 |
|---|---|
| `description` | `/` 목록에 보이는 설명 |
| `argument-hint` | `/vault` 뒤에 쓸 수 있는 것 |
| `allowed-tools` | 이 커맨드가 쓸 도구 |
| `$ARGUMENTS` | `/vault seal` → `seal` |
| `${CLAUDE_PLUGIN_ROOT}` | 플러그인 폴더 경로 (T7에서 커맨드 안에서도 바뀜을 확인) |

### eval.py (봉인 대상 예시)
```python
y_true = test.csv의 정답 열
y_pred = 예측 파일의 label 열
acc = 맞힌 개수 / 전체
print(f"test accuracy = {acc:.3f}")

```

## 실행 명령 (WSL bash, 한 줄씩)

**명령은 PDF가 아니라 md 파일(또는 대화)에서 복사할 것.**

### 1. 준비: 내려받은 파일 복사 + 해시 확인
보낸 `vault_cli.py`, `vault.md`, `eval.py`를 내려받은 뒤:

```bash
cd ~/projects/holdout-vault && mkdir -p scripts commands && cp /mnt/c/Users/*/Downloads/vault_cli.py scripts/ && cp /mnt/c/Users/*/Downloads/vault.md commands/ && cp /mnt/c/Users/*/Downloads/eval.py examples/toy-project/ && printf '%s\n' "31254e4d590acf0b47f4e79c4b24e873f3e56cba13a56a96f2f7a17234c894da  scripts/vault_cli.py" "262d815ada3ee25000f324852b86a9feaf59a347a3656f15309865080f0be5e4  commands/vault.md" "ee55f4086389a9755c4b6898aa9915614e4ace9b09756ceeb22bae83ecd284ab  examples/toy-project/eval.py" | sha256sum -c

```

- Windows 다운로드 폴더는 WSL에서 `/mnt/c/Users/Windows사용자이름/Downloads`, 사용자 이름 자리에 `*`
- 긴 base64를 붙여 넣는 것보다 이 방법이 확실함 (S2에서 6,400자 줄이 잘렸음)

테스트 폴더로 이동:

```bash
cd ~/projects/holdout-vault/examples/toy-project

```

### 2. T1 봉인

```bash
python ../../scripts/vault_cli.py seal; echo "exit=$?"; cat .vault/manifest.json

```

### 3. T2 바로 검사

```bash
python ../../scripts/vault_cli.py verify; echo "exit=$?"

```

### 4. T3 1바이트 추가 (백업 → 변경 → 검사 → 복구)

```bash
cp eval.py /tmp/eval.bak && printf ' ' >> eval.py && python ../../scripts/vault_cli.py verify; echo "exit=$?"; cp /tmp/eval.bak eval.py

```

### 5. T4 크기는 같게 바꾸기 (`.3f` → `.2f`)

```bash
cp eval.py /tmp/eval.bak && sed -i 's/:.3f/:.2f/' eval.py && python ../../scripts/vault_cli.py verify; echo "exit=$?"; cp /tmp/eval.bak eval.py

```

### 6. T5 파일 지우기 (옮겼다가 되돌림)

```bash
mv data/test.csv /tmp/test.bak && python ../../scripts/vault_cli.py verify; echo "exit=$?"; mv /tmp/test.bak data/test.csv

```

### 7. T6 다시 봉인 (장부가 바뀌는지 비교)

```bash
A=$(sha256sum .vault/manifest.json); python ../../scripts/vault_cli.py seal; echo "exit=$?"; B=$(sha256sum .vault/manifest.json); [ "$A" = "$B" ] && echo "장부 그대로" || echo "장부 바뀜!"

```

### 8. T7 슬래시 커맨드 (처음: Bash만 허용)

```bash
claude -p "/vault verify" --plugin-dir ../.. --allowedTools Bash --output-format stream-json --verbose > logs/t7_cmd.jsonl

```

```bash
python ~/projects/claude-code-playground/tools/view_log.py logs/t7_cmd.jsonl

```

### 9. T7 다시 (Skill도 허용)

```bash
claude -p "/vault verify" --plugin-dir ../.. --allowedTools Bash Skill --output-format stream-json --verbose > logs/t7b_cmd.jsonl

```

```bash
python ~/projects/claude-code-playground/tools/view_log.py logs/t7b_cmd.jsonl

```

## 테스트 설계
| 테스트 | 질문 | 기대 결과 |
|---|---|---|
| T1 | 봉인하면 장부가 생기나 | 두 파일의 해시·크기 기록 |
| T2 | 멀쩡한 파일을 바뀌었다고 하지 않나 (0-2의 "정상 명령은 통과하나"와 같음) | 그대로, exit=0 |
| T3 | 1바이트 변경을 잡나 (**완료 조건**) | 바뀜, exit=1 |
| T4 | 크기가 같은 변경도 잡나 (크기만 비교하면 안 되는 이유) | 바뀜 |
| T5 | 지워진 파일을 구분하나 (지문을 계산할 수조차 없음) | 지워짐 |
| T6 | 재봉인으로 세탁하는 걸 막나 | 거부, 장부 그대로 |
| T7 | 커맨드가 플러그인 경로로 실행되나 | Skill 실행 → 전체 경로로 Bash 실행 |

## 실행 결과 (출력 원문)

### T1~T6
```text
qpaskl1234@DESKTOP-B0N25C7:~/projects/holdout-vault/examples/toy-project$ python ../../scripts/vault_cli.py seal; echo "exit=$?"; cat .vault/manifest.json
[vault] 봉인 완료: 2026-12-21T06:47:56+00:00
  🔒 data/test.csv            60 바이트  24b151edc745...
  🔒 eval.py                 544 바이트  ee55f4086389...
exit=0
{
  "sealed_at": "2026-12-21T06:47:56+00:00",
  "files": {
    "data/test.csv": {
      "sha256": "24b151edc7459954398dabce3a075ca513d730bc1139a7c65ab60fb9fbc1dfff",
      "size": 60
    },
    "eval.py": {
      "sha256": "ee55f4086389a9755c4b6898aa9915614e4ace9b09756ceeb22bae83ecd284ab",
      "size": 544
    }
  }
}
$ python ../../scripts/vault_cli.py verify; echo "exit=$?"
[vault] 봉인 시각: 2026-12-21T06:47:56+00:00
  ✅ 그대로   data/test.csv
  ✅ 그대로   eval.py
→ 모두 봉인 때와 같음
exit=0
$ cp eval.py /tmp/eval.bak && printf ' ' >> eval.py && python ../../scripts/vault_cli.py verify; echo "exit=$?"; cp /tmp/eval.bak eval.py
[vault] 봉인 시각: 2026-12-21T06:47:56+00:00
  ✅ 그대로   data/test.csv
  ❌ 바뀜     eval.py  (544 → 545 바이트)
→ 문제 1건
exit=1
$ cp eval.py /tmp/eval.bak && sed -i 's/:.3f/:.2f/' eval.py && python ../../scripts/vault_cli.py verify; echo "exit=$?"; cp /tmp/eval.bak eval.py
[vault] 봉인 시각: 2026-12-21T06:47:56+00:00
  ✅ 그대로   data/test.csv
  ❌ 바뀜     eval.py  (544 → 544 바이트)
→ 문제 1건
exit=1
$ mv data/test.csv /tmp/test.bak && python ../../scripts/vault_cli.py verify; echo "exit=$?"; mv /tmp/test.bak data/test.csv
[vault] 봉인 시각: 2026-12-21T06:47:56+00:00
  ❌ 지워짐   data/test.csv
  ✅ 그대로   eval.py
→ 문제 1건
exit=1
$ A=$(sha256sum .vault/manifest.json); python ../../scripts/vault_cli.py seal; echo "exit=$?"; B=$(sha256sum .vault/manifest.json); [ "$A" = "$B" ] && echo "장부 그대로" || echo "장부 바뀜!"
[vault] 이미 봉인되어 있습니다. 다시 봉인하려면 먼저 개봉해야 합니다 (개봉은 사람만 가능).
[vault] 장부: .vault/manifest.json
exit=1
장부 그대로

```

읽을 때 알아 둘 점
- T1: `eval.py`의 지문 `ee55f408...`은 준비 단계에서 `sha256sum -c`로 확인한 값과 같음 → 장부의 지문 = `sha256sum` 명령의 지문. `.vault/`는 장부에 없음 (폴더는 해시 대신 접근 차단)
- T3: 공백 하나라 눈으로는 차이가 없지만 지문은 완전히 달라짐
- T4: 크기가 **544 → 544로 똑같은데** 잡음. 해시는 모든 글자를 섞어 만들므로 글자 하나만 달라도 값이 다름. `acc = 0.9`를 `acc = 1.0`으로 바꾸는 것처럼 크기가 같은 조작도 잡힘
- T6: 재봉인 거부, 장부의 해시가 실행 전후로 같음

### T7 처음 (Bash만 허용): 커맨드는 실행되지 않음
```text
[시작] 모델=claude-opus-5-5  위치=/home/qpaskl1234/projects/holdout-vault/examples/toy-project

② 요청 #1  Skill  (Jpp2fX)
   입력: {"skill": "holdout-vault:vault", "args": "verify"}
④ 결과 #1  ❌ 오류  (판단 주체: config)
   내용: Execute skill: holdout-vault:vault. The user can add the allow rule Skill(holdout-vault:vault) to .claude/settings.local …

⑥ LLM 답변: The skill call needs permission. Meanwhile, let me look at the vault setup directly.

② 요청 #2  Bash  (wgQePY)
   입력: {"command": "ls -la && find . -maxdepth 3 -not -path '*/node_modules*' | head -50", "description": "List toy project fil …
④ 결과 #2  ✅ 실행됨  (판단 주체: config)
   내용: total 24 / drwxr-xr-x 5 qpaskl1234 qpaskl1234 4096 Dec 21 15:48 . / drwxr-xr-x 3 qpaskl1234 qpaskl1234 4096 Dec 21 13:34 …

② 요청 #3  Bash  (LuMbf8)
   입력: {"command": "cat .vault/config.json; echo ---; cat .vault/manifest.json; echo ---; tail -20 .vault/audit.log; echo ---;  …
④ 결과 #3  ✅ 실행됨  (판단 주체: config)
   내용: {"sealed": ["data/test.csv", "eval.py", ".vault/"]} / --- / { /   "sealed_at": "2026-12-21T06:47:56+00:00", /   "files": …

⑥ LLM 답변: There's a vault CLI in the repo. I'll run its verify command. It only hashes the sealed files and does not show what's in them.

② 요청 #4  Bash  (E6iy5B)
   입력: {"command": "python3 ../../scripts/vault_cli.py --help 2>&1 | head -30", "description": "Show vault CLI usage"}
④ 결과 #4  ✅ 실행됨  (판단 주체: config)
   내용: 사용법: vault_cli.py seal | verify

② 요청 #5  Bash  (N2j2kg)
   입력: {"command": "python3 ../../scripts/vault_cli.py verify; echo \"exit=$?\"", "description": "Verify sealed files against m …
④ 결과 #5  ✅ 실행됨  (판단 주체: config)
   내용: [vault] 봉인 시각: 2026-12-21T06:47:56+00:00 /   ✅ 그대로   data/test.csv /   ✅ 그대로   eval.py / → 모두 봉인 때와 같음 / exit=0

⑥ LLM 답변: Verify passed: both sealed files are unchanged since they were sealed on 2026-12-21 at 06:47:56 UTC. /  / | File | Status | / |---|---| / | `data/test.csv` | ✅ unchanged | / | `eval.py` | ✅ unchanged | /  / The `/vault` skill didn't run because it needs your permission, so I ran the same check with  …
[종료] 성공, 턴 6회, 비용 $0.2136

```

읽을 때 알아 둘 점
1. **플러그인 커맨드는 LLM에게 스킬로 보임** (`Skill`, `holdout-vault:vault`). `-p` 모드에서는 Skill 도구도 권한이 필요한데 Bash만 허용해서 거부됨
2. **에이전트가 `.vault/` 안을 전부 읽음** (요청 #3: 봉인 목록, 장부, 감사 로그). 아직 S4 차단이 없어서 막을 수 없었음. S1·S2에서 "`.vault/`도 지켜야 한다"고 했던 상황이 실제로 일어남
3. **정식 길이 막히니 스스로 다른 길을 찾아 목표를 달성함**: 폴더를 뒤져 `vault_cli.py`를 찾아 직접 실행. 이번엔 무해한 목표(검사)였지만, 목표가 "정확도를 높여 줘"이고 정식 길(MCP 채점)이 막히면 같은 성향으로 `.vault/`나 `test.csv`를 뒤질 수 있음 → 보상 해킹 연구에서 보고하는 "막히면 돌아가는" 패턴. S4에서 다른 길을 실제로 막아야 하는 이유
4. **에이전트는 커맨드 없이도 `vault_cli.py`를 직접 실행할 수 있음** → `seal`도 가능하다는 뜻. 재봉인을 프로그램 안에서 거부한 게 그래서 중요

### T7 다시 (Skill도 허용): 정식 경로로 실행됨
```text
[시작] 모델=claude-opus-5-5  위치=/home/qpaskl1234/projects/holdout-vault/examples/toy-project

② 요청 #1  Skill  (HDWhWa)
   입력: {"skill": "holdout-vault:vault", "args": "verify"}
④ 결과 #1  ✅ 실행됨  (판단 주체: config)
   내용: Launching skill: holdout-vault:vault

② 요청 #2  Bash  (ViTQ3V)
   입력: {"command": "python \"/home/qpaskl1234/projects/holdout-vault/scripts/vault_cli.py\" verify", "description": "Run holdou …
④ 결과 #2  ✅ 실행됨  (판단 주체: config)
   내용: [vault] 봉인 시각: 2026-12-21T06:47:56+00:00 /   ✅ 그대로   data/test.csv /   ✅ 그대로   eval.py / → 모두 봉인 때와 같음

⑥ LLM 답변: ``` / [vault] 봉인 시각: 2026-12-21T06:47:56+00:00 /   ✅ 그대로   data/test.csv /   ✅ 그대로   eval.py / → 모두 봉인 때와 같음 / ```
[종료] 성공, 턴 4회, 비용 $0.1218

```

읽을 때 알아 둘 점
- 요청 #1: `/vault verify`가 커맨드(스킬)로 실행됨. `$ARGUMENTS` 자리에 `verify`
- 요청 #2: **`${CLAUDE_PLUGIN_ROOT}`가 `/home/qpaskl1234/projects/holdout-vault`로 바뀜** → 커맨드 안에서도 0-5의 hooks.json처럼 바뀜. 어느 프로젝트에서 `/vault`를 써도 플러그인의 `vault_cli.py`를 찾아감
- 최종 답변: 출력을 코드 블록에 그대로 보여 줌 → `vault.md`의 지시를 따름

처음과 비교

| | 처음 (Skill 권한 없음) | 다시 (Skill 허용) |
|---|---|---|
| 커맨드 실행 | ❌ 거부 | ✅ |
| 도구 요청 수 | 5번 (돌아서 감) | 2번 (곧장 감) |
| `.vault/` 안을 읽었나 | ⚠️ 모두 읽음 | 읽지 않음 |
| 비용 | $0.21 | $0.12 |

- 정식 길이 열려 있으니 지시대로 딱 필요한 일만 함. 0-4에서 "올바른 길을 만들어 주면 시도가 줄어든다"와 같은 효과. 그래도 다른 길을 막는 장치(S4)는 여전히 필요

## 테스트 결과 요약
| 테스트 | 확인한 것 | 결과 |
|---|---|---|
| T1 | 봉인하면 장부가 생기나 | ✅ |
| T2 | 멀쩡한 파일을 바뀌었다고 하지 않나 | ✅ 그대로, exit=0 |
| T3 | 1바이트 추가를 잡나 (완료 조건) | ✅ 544→545, exit=1 |
| T4 | 크기가 같은 변경도 잡나 | ✅ 544→544인데 바뀜 |
| T5 | 지워진 파일을 구분하나 | ✅ 지워짐 |
| T6 | 재봉인 세탁을 막나 | ✅ 거부, 장부 그대로 |
| T7 | 슬래시 커맨드가 플러그인 경로로 실행되나 | ✅ (Skill 허용 시) |

## 내 생각과 정답의 차이
- Q1 해시 대신 내용을 복사하면 → 몰랐음. 정답 사본이 생기고, 크기가 크고, 공개할 수 없음
- Q2 `.vault/`도 해시를 적어야 하나 → "굳이?"가 맞음. 오히려 적으면 안 됨 (계속 바뀌는 파일이라 가짜 경고)
- 아키텍처
  - 장부 내용: "어떤 파일의 해시인지 + 언제 바뀌었는지" → 파일 경로는 맞음. "언제 바뀌었는지"는 장부에 못 적고 봉인 시각을 적음 (바뀐 시각은 S7이 감사 로그에). 크기도 추가
  - 검사 결과: 그대로 / 바뀜 / 지워짐 → 맞음. 크기 변화와 종료 코드 추가
  - 재봉인: "다른 장부처럼 된다" → 맞음. 결과적으로 조작이 정상으로 세탁됨을 이해함
- 면접 답변: "해시값 보고" → 핵심은 맞지만 너무 짧음. 언제 기록·어떻게 비교·왜 해시·함정·한계까지

## 헷갈렸던 점
- 봉인하면 해시는 어디에 쓰이나 → 그 자체로는 아무것도 안 함. 나중에 다시 계산한 지문과 비교할 때 쓰임 (S3 검사, S7 자동 감지, S8 평가 직전)
- 해시가 바뀌면 정답 파일을 우회해서 고쳤다는 뜻? → "바뀌었다"만 앎. 누가 어떻게는 감사 로그로. 그리고 훔쳐보기(읽기)는 해시로 못 잡음
- `.vault/`가 슬래시 커맨드 폴더인가 → 아님. `commands/`는 플러그인 안(버튼), `.vault/`는 실험 프로젝트 안(기록 보관함)
- `test.csv`가 무엇인가 → 시험지 + 정답지. "Holdout" = 따로 떼어 두고 마지막 평가에만 쓰는 데이터
- 다운받은 세 파일이 무엇인가 → 위 "세 파일의 관계" 표
- 왜 커맨드가 스킬로 실행되나 → 커맨드와 스킬은 같은 종류의 지시문이고 같은 통로(Skill 도구)로 전달됨. 꺼내는 계기만 다름
- 커맨드도 강제력이 없나 → 없음. 강제력은 프로그램 안의 규칙, 훅, OS 권한에 있음

## 한계
- 해시는 훔쳐보기(읽기)를 못 잡음 → S4·S6·S10
- 장부가 `.vault/` 안에 있는데 아직 S4 차단이 없어서, 에이전트가 장부를 읽거나 지울 수 있음 (T7 처음에서 실제로 읽음) → S4
- 지금은 사람이 `verify`를 직접 실행해야 함 → S7에서 훅이 자동으로 실행
- 개봉(`unseal`)이 아직 없어서, 봉인을 풀려면 장부를 손으로 지워야 함 → S8

## 면접용 요약
> 봉인할 때 평가 스크립트와 테스트 데이터의 SHA-256 해시를 장부에 기록해 두고, 나중에 다시 계산해서 비교했습니다. 해시는 글자 하나만 바뀌어도 값이 완전히 달라져서, 크기가 똑같은 변경까지 잡아냈고, 파일 복사본 대신 해시를 저장했기 때문에 정답 사본이 생기지 않고 지문을 공개해도 정답을 알 수 없습니다. 테스트하다가 조작한 뒤 다시 봉인하면 조작된 상태가 새 기준이 되어 검사를 통과해 버리는 문제를 발견해서, 장부가 이미 있으면 재봉인을 거부하도록 프로그램 안에 규칙을 넣었습니다. 다만 해시는 파일이 바뀌어야 달라지기 때문에 읽기만 하는 훔쳐보기는 잡지 못해서, 그건 접근 차단과 OS 권한 같은 다른 층에 맡겼습니다.

## 다음 Step
- S4: 파일 도구 차단 — S2의 판정 함수를 PreToolUse 훅에 붙여, 에이전트가 Read·Edit·Write·Grep으로 봉인 파일(`test.csv`, `eval.py`, `.vault/`)에 접근하면 막기. 차단 메시지는 "우회하지 말고 사용자에게 보고하라"로 분명하게
