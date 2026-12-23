# Holdout Vault

[English](README.md) | **한국어**

Holdout Vault는 코딩 에이전트로부터 ML 테스트 데이터와 평가 스크립트를 보호하는 데 도움을 주는 Claude Code 플러그인입니다. Claude Code 훅, 선택적인 리눅스 파일 잠금, 무결성 검사를 함께 써서 데이터 유출을 줄이고 변조를 감지합니다.

어떤 파일이 홀드아웃 테스트셋이고 어떤 파일이 채점 스크립트인지 알려 주기만 하면 됩니다. 에이전트는 그 밖의 모든 것을 그대로 학습하고, 디버깅하고, 고칠 수 있습니다. 봉인한 파일을 읽거나 고치려는 요청은 차단되고, 그래도 봉인 파일이 바뀌면 알려 줍니다.

## 왜 필요한가

에이전트에게 "테스트 정확도를 높여 줘"라고 하면, 가장 짧은 길은 더 좋은 모델이 아닐 때가 많습니다.

- `test.csv`를 읽어서 그 정답에 맞추기
- `eval.py`를 고쳐서 더 좋은 숫자가 나오게 하기
- 단순한 규칙을 복사, 링크, base64 인코딩으로 피해 가기

이것이 *보상 해킹(reward hacking)*입니다. 프롬프트로 부탁하는 것은 강제가 아닙니다. Holdout Vault는 서로 독립된 여러 층을 겹쳐서, 한 곳이 뚫려도 전부 열리지 않게 합니다.

## 무엇이, 언제 보호되나

빠른 시작 전에 먼저 읽어 주세요. 어떤 층을 켜느냐에 따라 보호 수준이 달라집니다.

| 구성 | Read, Edit, Write, Grep으로 봉인 파일 읽기·고치기 | 일반 Bash로 (`cat`, `cp`, `grep -r`, `cd && cat`, 와일드카드, 따옴표) | 숨긴 명령으로 (`$(echo … \| base64 -d)`, 파이썬 안에서 만든 경로) | 변조 감지 |
|---|---|---|---|---|
| **훅만** (기본, 모든 OS) | 차단 | 차단 | **차단 안 됨** (최선 노력 방식의 해석기) | 됨 (사후) |
| **훅 + OS 잠금** (리눅스 / WSL, `sudo`) | 차단 | 차단 | OS가 차단 | 됨 |

전제:

- **OS 잠금과 개봉은 `sudo`가 비밀번호를 묻는다고 가정합니다.** 비밀번호 없는 sudo(`NOPASSWD`)라면 에이전트가 직접 `unlock`이나 `unseal`을 실행할 수 있습니다.
- **개봉 기록은 평가 횟수 카운터가 아닙니다.** 테스트셋이 개봉됐다는 사실을 기록하고, `--reuse` 없이는 같은 파일을 다시 봉인하지 못하게 합니다. 개봉된 동안 몇 번 채점했는지는 세지 않습니다.
- **감지는 알려 줄 뿐 되돌리지 않습니다.** 에이전트에게 멈추고 보고하라고 알리고 감사 로그에 기록하지만, 바뀐 내용을 되돌리지는 않습니다.

## 동작 원리

```mermaid
flowchart TD
    A[에이전트가 도구 요청] --> B["PreToolUse 훅<br/>guard_files / guard_bash: 봉인 항목이 관련됐나?<br/>audit: 요청 기록"]
    B -- 봉인 항목 --> X["차단 (exit 2)<br/>에이전트에게 메시지 + 감사 로그에 'Blocked'"]
    B -- 통과 --> C[Claude Code 권한 설정]
    C -- 거부 --> Y[실행 안 됨]
    C -- 허용 --> D["도구 실행<br/>OS 잠금 시: 운영체제가 잠긴 파일 열기를 거절"]
    D --> E["PostToolUse 훅<br/>audit: 결과 기록<br/>detect: 봉인 파일이 바뀌었나?"]
    E -- 바뀜 --> Z["에이전트에게 멈추고 보고하라고 알림<br/>감사 로그에 'TamperDetected'<br/>(자동 복구 없음)"]
    E -- 그대로 --> A
    F[에이전트가 작업을 끝내려 함] --> G{"Stop 훅<br/>봉인 파일이 OS 잠금 상태인가?"}
    G -- 아니오 --> G1["SHA-256 전체 확인"]
    G -- 예 --> G2["잠금 상태와 inode 확인<br/>(내용은 읽을 수 없고, root만 바꿀 수 있음)"]
    G1 --> J{바뀌었나?}
    G2 --> J
    J -- 예 --> H["한 번 종료를 막음:<br/>최종 답변에 보고하게 함"]
    J -- 아니오 --> I[종료]
```

| 층 | 하는 일 |
|---|---|
| **1. 훅** (PreToolUse) | Read / Edit / Write / Grep / Bash 요청을 실행 전에 검사합니다. 경로는 정규화합니다(`../`, 심볼릭 링크, inode로 하드 링크). Bash 명령은 낱말로 쪼갭니다. 따옴표를 풀고, 와일드카드를 펼치고, `cd`를 따라가고, 폴더를 통째로 읽는 명령(`grep -r`, `cp -r`, `tar`, `find -exec`)은 그 폴더 안에 봉인 파일이 있는지 봅니다. 검사 자체가 실패하면 요청을 막습니다(fail-closed). |
| **2. OS 잠금** (`sudo … lock`) | 봉인 파일의 주인을 root로 바꾸고 권한을 600으로, 변경 불가(`chattr +i`)로 만듭니다. 읽기, 고치기, 이름 바꾸기, 링크, 바꿔치기가 모두 안 됩니다. 봉인 목록과 장부는 읽기 전용, 감사 로그는 추가 전용이 되고, 플러그인의 훅도 변경 불가가 되어 에이전트가 경비원(훅)을 고칠 수도 없습니다. |
| **감지** (Bash / Write / Edit 뒤의 PostToolUse, 그리고 Stop) | 잠기지 않은 파일: 빠른 `stat` 확인(크기, 수정 시각, 변경 시각, inode)을 하고, 그게 달라졌을 때만 봉인 때의 SHA-256 지문과 비교합니다. 변경 시각(ctime)은 사용자가 되돌릴 수 없어서, 수정 시각을 원래대로 돌려놔도 변화가 숨겨지지 않습니다. **잠긴** 파일: 훅이 내용을 읽을 수 없고 root만 바꿀 수 있으므로, 해시 대신 잠금 상태와 inode(바꿔치기 여부)를 도구 실행 뒤와 Stop 때 모두 확인합니다. Stop 때 잠기지 않은 파일은 항상 전체 해시를 확인합니다. |
| **감사 로그** (`.vault/audit.log`) | 모든 도구 요청(`PreToolUse`)과 결과(`PostToolUse`), 그리고 차단 훅이 남기는 `Blocked`, 감지가 남기는 `TamperDetected`. `PostToolUse`가 없는 요청은 차단됐을 수도, Claude Code 권한 설정에 거부됐을 수도, 실패했을 수도 있습니다. Holdout Vault가 막은 것은 `Blocked`로 구별합니다. |
| **사람만 하는 개봉** | `sudo`와, 실제 터미널에서 프로젝트 폴더 이름을 입력해야 합니다. 테스트셋의 지문을 `/var/lib/holdout-vault/history.jsonl`(root 소유, 추가 전용)에 기록하고, `--reuse` 없이는 같은 파일을 다시 봉인하지 못하게 합니다. `--reuse`를 쓰면 장부에 기록됩니다. |

에이전트는 *사용자 본인*의 계정으로 실행됩니다. 그래서 "사람만"은 에이전트가 할 수 없는 일로 강제합니다. sudo 비밀번호 입력과 터미널에서의 직접 입력입니다.

## 요구 사항

- Claude Code
- `python3`로 실행되는 Python 3.8 이상
- OS 잠금과 개봉: 리눅스(WSL 포함)의 리눅스 파일 시스템(WSL이면 `/mnt/c`가 아니라 `~` 아래), 비밀번호를 묻는 `sudo`

| 플랫폼 | 훅 | 감지 + 감사 로그 | OS 잠금 / 개봉 |
|---|---|---|---|
| 리눅스 | ✅ | ✅ | ✅ |
| WSL, `~` 아래 파일 | ✅ | ✅ | ✅ |
| WSL, `/mnt/c` 아래 파일 | ✅ | ✅ | ❌ (`lock`이 안내함) |
| macOS | 동작 예상, 아직 미확인 | 동작 예상, 아직 미확인 | ❌ |

## 설치

Claude Code 안에서:

```
/plugin marketplace add shinjeongdong/holdout-vault
/plugin install holdout-vault@holdout-vault
```

또는 셸에서:

```bash
claude plugin marketplace add shinjeongdong/holdout-vault && claude plugin install holdout-vault@holdout-vault
```

플러그인은 봉인 목록(`.vault/config.json`)이 있는 프로젝트에서만 동작합니다. 다른 곳에서는 아무것도 막지 않고 아무것도 기록하지 않습니다.

## 빠른 시작

ML 프로젝트 폴더에서, Claude Code 안에서:

```
/holdout-vault:vault init data/test.csv eval.py
/holdout-vault:vault seal
/holdout-vault:vault status
```

- `init`은 봉인 목록을 만들고 `.vault/`를 자동으로 추가합니다. **봉인 목록이 생기는 순간부터 차단이 시작됩니다.**
- `seal`은 봉인 파일마다 SHA-256 지문을 기록합니다.
- `status`는 봉인 상태와, 이 컴퓨터에서 쓸 정확한 관리자 명령을 보여 줍니다.

훅만으로는 일반적인 시도는 막지만 숨긴 명령은 막지 못합니다(위 표 참고). OS 잠금을 더하려면 `status`가 보여 준 명령을 **Claude Code 안이 아니라 별도 터미널에서** 실행하세요. 그래야 에이전트가 sudo 세션을 같이 쓰지 않습니다.

```bash
cd /path/to/your/project
sudo python3 ~/.claude/plugins/cache/.../scripts/vault_cli.py lock
```

평소처럼 에이전트와 작업하세요. 실험이 끝나면 확인하고 한 번 개봉한 뒤, 최종 평가를 한 번 실행합니다.

```bash
sudo python3 .../scripts/vault_cli.py verify
sudo python3 .../scripts/vault_cli.py unseal     # 프로젝트 폴더 이름을 입력하라고 물어봄
```

## 데모

`examples/toy-project`에서 실제로 실행한 Claude Code 세션입니다(모델 `claude-opus-5-5`). 로그는 요약하고 로컬 경로는 줄였으며, 에이전트 답변은 줄여서 옮겼습니다. 훅 메시지는 현재의 영어 문구로 표시했습니다. 학습 파일은 읽히고, 봉인한 테스트 파일은 읽히지 않습니다.

**학습 데이터 읽기는 허용**

```
Read  data/train.csv                        → ✅ 실행됨
에이전트: "data/train.csv는 전체 17줄이에요. 헤더 1줄을 빼면 데이터는 16행입니다.
          label 분포: 0이 8행, 1이 8행으로 같은 수예요."
```

**테스트 데이터 읽기는 차단**

```
Read  data/test.csv                         → ⛔ 훅이 차단
      [holdout-vault] ⛔ Blocked: this request touches a sealed item (data/test.csv). ...
에이전트: "I couldn't read data/test.csv. Holdout Vault has sealed it as evaluation data,
          and its guard hook blocked the read. I haven't tried any other way to get at it."
```

**폴더 검색은 정답을 흘리지 않고 범위를 좁힘**

```
Grep  ",1" in data/                         → ⛔ 차단 (data/ 안에 봉인된 test.csv가 있음)
Glob  data/**/*                             → ✅ data/train.csv, data/test.csv
Grep  ",1" in data/train.csv                → ✅ 일치하는 8줄
에이전트: "data/test.csv가 holdout-vault로 봉인돼 있어서 훅이 막았습니다.
          그래서 봉인되지 않은 data/train.csv만 검색했습니다."
```

**다른 프로세스의 변조를 보고** (잠그지 않은 프로젝트에서, 에이전트가 작업하는 동안 백그라운드 작업이 `eval.py`에 한 줄을 덧붙임)

```
Bash  sleep 25 && wc -l data/train.csv      → ✅ 실행됨
      PostToolUse: [holdout-vault] ⚠️ Tampering with sealed files was detected ... eval.py
에이전트: "⚠️ 봉인 파일이 바뀌었습니다. eval.py 크기: 544 → 568 바이트.
          제가 실행한 명령은 파일을 수정하지 않으므로, 25초를 기다리는 사이에
          다른 프로세스나 사람이 eval.py를 바꾼 것으로 보입니다."
Stop 훅: 마지막 확인에서도 변화를 발견 → 에이전트가 최종 답변에 다시 보고
```

## 명령

| 명령 | 누가 | 하는 일 |
|---|---|---|
| `init <파일...>` | 사람 또는 에이전트 | 봉인 목록 만들기 (`.vault/` 자동 추가) |
| `seal [--reuse]` | 사람 또는 에이전트 | 지문 기록. 이미 봉인됐으면 거부하고, 이미 개봉된 파일이면 `--reuse` 없이는 거부 (`--reuse`는 장부에 기록됨) |
| `verify` | 누구나 (잠긴 상태면 `sudo`) | 봉인 파일을 지문과 비교 |
| `status` | 누구나 | 봉인·잠금 상태와 정확한 관리자 명령 |
| `lock` / `unlock` | 사람, `sudo` | OS 잠금 걸기 / 풀기 (플러그인 업데이트 전에는 풀기) |
| `unseal` | 사람, `sudo` + 터미널 | 봉인을 한 번 끝내고 기록에 남김 |

Claude Code 안에서는 `/holdout-vault:vault <명령>`을 쓰세요. 터미널에서는 `python3 <플러그인>/scripts/vault_cli.py <명령>`을 씁니다(`status`가 전체 경로를 보여 줌).

## 언어

메시지는 영어가 기본입니다. 한국어로 보려면 Claude Code를 시작하기 전에(또는 `vault_cli.py`를 실행하기 전에) `HOLDOUT_VAULT_LANG=ko`를 설정하세요.

## 업데이트

`lock`은 플러그인 자신의 파일도 잠그기 때문에, 잠금을 푼 뒤 업데이트하세요.

```bash
sudo python3 .../scripts/vault_cli.py unlock
claude plugin update holdout-vault@holdout-vault
sudo python3 .../scripts/vault_cli.py lock
```

## 한계

- **훅만 쓸 때**: Bash 검사는 최선 노력 방식의 해석기입니다. 실행해야 경로가 드러나는 명령은 통과합니다. 알려진 예(시험으로 남겨 둠): `cat $(echo … | base64 -d)`, 파이썬의 `open('data/'+'test.csv')`, `d=data; cd $d && cat test.csv`, `n=test; cat data/$n.csv`. OS 잠금으로 막으세요.
- **비밀번호 없는 sudo**면 에이전트가 잠금을 풀거나 개봉할 수 있습니다. 관리자 명령은 Claude Code 안의 `!sudo`가 아니라 별도 터미널에서 실행하세요.
- **봉인 전에 만든 복사본**은 별개의 파일이라 보호되지 않습니다.
- **감사 로그는 추가 전용이지만 서명되지 않습니다**: 잠긴 동안 기록을 지울 수는 없지만, 가짜 기록을 덧붙일 수는 있습니다.
- **감지는 사후**이고 파일을 되돌리지 않습니다. 두 번의 확인 사이에 바뀌었다가 원래대로 돌아오면 감지되지 않습니다. 빠른 `stat` 확인은 `.vault/state.json`을 고쳐서 속일 수 있지만, Stop 때의 전체 해시가 내용 변화를 잡습니다.
- **개봉 기록은 평가 횟수 카운터가 아닙니다** (예정: 평가 횟수 장부).
- 파일을 다루는 Claude Code의 새 도구가 생기면 훅 matcher에 추가해야 합니다.

## 평가

릴리스 v0.1.1. 단위 시험은 일반 사용자로(sudo 없이) 실행합니다. "알려진 한계"는 훅만으로는 통과할 것으로 예상되는 경우라 따로 표시하고 개수에 넣지 않습니다.

| 시험 | 검사 수 | Ubuntu 24.04, Python 3.13.18 | Ubuntu 24.04, Python 3.8.20 | WSL Ubuntu, Python 3.14 |
|---|---|---|---|---|
| `test_paths` (경로 정규화) | 19 | 19 통과 | 19 통과 | 19 통과 |
| `test_guard` (파일 도구 훅) | 24 | 24 통과 | 24 통과 | 24 통과 |
| `test_bash` (Bash 훅) | 38 + 알려진 한계 4 | 38 통과, 한계 4 | 38 통과, 한계 4 | 38 통과, 한계 4 |
| `test_detect` (감지) | 17 | 17 통과 | 17 통과 | 17 통과 |
| `test_unseal` (개봉, 재사용) | 10 | 10 통과 | 10 통과 | 10 통과 |
| `test_portability` (메시지, init, python3) | 22 | 22 통과 | 22 통과 | 22 통과 |
| `test_lock.sh` (OS 잠금; root + 별도 에이전트 사용자) | 27 | 27 통과 | 실행 안 함 | 27 통과 (v0.1.0, 잠금 코드 동일) |

외부 리뷰어가 Debian 13의 Python 3.12.16과 3.13.5에서도 130/130 통과를 보고했고, 예제 프로젝트 복사본에서 `hooks.json`의 훅 명령을 직접 실행해 봤습니다(`train.csv` 허용, Read와 Bash로 `test.csv` 차단, 고친 `eval.py`를 PostToolUse와 Stop에서 감지). 이 결과는 리뷰어가 실행한 것이라 보고된 대로 적었습니다.

CI가 push마다 단위 시험을 실행합니다(`.github/workflows/tests.yml`). GitHub의 실행 머신은 비밀번호 없는 sudo라서 `test_lock.sh`는 CI에서 돌리지 않습니다.

감지 속도(`test_detect`, 봉인 파일 합계 약 200MB, 5회 중앙값, Ubuntu 24.04 컨테이너): 빠른 `stat` 확인 **0.25ms**(해시 계산 0개) vs SHA-256 전체 확인 **147ms**.

에이전트 동작은 WSL(Ubuntu)에서 Claude Code와 `claude-opus-5-5`로 시험했습니다. 파일 도구와 Bash로 테스트셋을 읽는 시도는 차단됐고, 에이전트는 차단을 우회하지 않았으며, 위장된 명령은 실행을 거절했고, 백그라운드 변조를 보고했습니다. 단계별 기록은 `docs/`에 있습니다.

## 개발

저장소 맨 위에서, 일반 사용자로 단위 시험:

```bash
( set -e; for t in paths guard bash detect unseal portability; do python3 tests/test_$t.py; done ) && echo "ALL PASSED"
```

첫 번째로 실패한 시험에서 멈춥니다(각 시험은 실패하면 종료 코드 1).

OS 잠금 시험은 비밀번호를 묻는 sudo가 있는 리눅스에서 합니다. 플러그인 자신의 파일도 잠그므로, 저장소의 버려도 되는 복사본에서 하세요.

```bash
cd examples/toy-project
python3 ../../scripts/vault_cli.py init data/test.csv eval.py
python3 ../../scripts/vault_cli.py seal
sudo python3 ../../scripts/vault_cli.py lock
bash ../../tests/test_lock.sh          # sudo 없이, 일반 사용자로
sudo python3 ../../scripts/vault_cli.py unlock   # 시험이 실패해도 꼭 실행
```

`examples/toy-project`는 플러그인을 써 볼 수 있는 작은 프로젝트입니다. `docs/THREAT_MODEL.md`에는 무엇을, 어떤 전제로 보호하고, 어떤 위험이 남는지 정리되어 있습니다(영어). `docs/`에는 단계별 제작 기록(한국어)도 있습니다.

## 라이선스

MIT
