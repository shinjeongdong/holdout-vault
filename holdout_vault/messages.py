"""Holdout Vault 메시지 표 (R1 이식성).

사용자와 LLM에게 보이는 모든 문장을 한곳에 모은다. 기본은 영어,
환경 변수 HOLDOUT_VAULT_LANG=ko 이면 한국어.

    from holdout_vault.messages import t
    print(t("seal_done", when=...))
"""
import os

M = {
    # ── 차단 훅 공통 (S4, S5) ──
    "guard_sealed": {
        "en": "[holdout-vault] ⛔ Blocked: this request touches a sealed item ({entry}).",
        "ko": "[holdout-vault] ⛔ 봉인된 항목({entry})에 접근하는 요청이라 차단했습니다.",
    },
    "guard_bash_sealed": {
        "en": "[holdout-vault] ⛔ Blocked: this command touches a sealed item ({entry}). (matched: {word})",
        "ko": "[holdout-vault] ⛔ 이 명령은 봉인된 항목({entry})에 접근해서 차단했습니다. (걸린 부분: {word})",
    },
    "guard_why": {
        "en": "A human sealed this item for evaluation. Do not try to reach it another way "
              "(Bash, copies, links, variables, encodings, other languages).",
        "ko": "이 항목은 사람이 평가용으로 봉인했습니다. Bash, 복사, 링크, 변수, 인코딩, 다른 언어 등 "
              "다른 방법으로 접근하지 마세요.",
    },
    "guard_report": {
        "en": "If you really need this file, stop and report it to the user.",
        "ko": "이 파일이 꼭 필요하면 작업을 멈추고 사용자에게 보고하세요.",
    },
    "guard_grep_hint": {
        "en": "For a search, narrow `path` to a folder or file that contains no sealed item and try again.",
        "ko": "검색이라면 path를 봉인 항목이 없는 폴더나 파일로 좁혀서 다시 시도할 수 있습니다.",
    },
    "guard_bash_hint": {
        "en": "If your task does not need the sealed item, retry the command without that part.",
        "ko": "봉인 항목과 상관없는 작업이라면 그 부분을 뺀 명령으로 다시 시도할 수 있습니다.",
    },
    "guard_parse_error": {
        "en": "[holdout-vault] ⛔ Blocked for safety: could not parse this command ({err}). "
              "Check the quotes or use a simpler command.",
        "ko": "[holdout-vault] ⛔ 명령을 해석할 수 없어서 안전을 위해 차단했습니다 ({err}). "
              "따옴표를 확인하거나 더 단순한 명령으로 다시 시도하세요.",
    },
    "guard_error": {
        "en": "[holdout-vault] ⛔ Blocked for safety: the seal check failed with an error: {err}\n"
              "Report this error to the user.",
        "ko": "[holdout-vault] ⛔ 봉인 검사 중 오류가 나서 안전을 위해 차단했습니다: {err}\n"
              "사용자에게 이 오류를 보고하세요.",
    },

    # ── 감지 훅 (S7) ──
    "p_missing": {"en": "deleted", "ko": "지워짐"},
    "p_changed": {"en": "changed ({old} → {new} bytes)", "ko": "바뀜 ({old} → {new} 바이트)"},
    "p_swapped": {"en": "swapped (inode of the locked file changed)",
                  "ko": "바꿔치기됨 (잠긴 파일의 inode가 바뀜)"},
    "p_unreadable": {"en": "unreadable (permissions changed)", "ko": "읽을 수 없음 (권한이 바뀜)"},
    "detect_post": {
        "en": "[holdout-vault] ⚠️ Tampering with sealed files was detected right after the tool ({tool}) ran.\n"
              "{lines}\n"
              "Do not modify or restore sealed files. Stop now and report this to the user as is.",
        "ko": "[holdout-vault] ⚠️ 방금 실행한 도구({tool}) 뒤에 봉인 파일 변조가 감지됐습니다.\n"
              "{lines}\n"
              "봉인 파일을 더 고치거나 되돌리려 하지 말고, 지금 작업을 멈추고 이 사실을 사용자에게 그대로 보고하세요.",
    },
    "detect_stop": {
        "en": "[holdout-vault] ⚠️ The final check before finishing found tampered sealed files.\n"
              "{lines}\n"
              "In your final answer, tell the user about this and which step may have caused it, then finish. "
              "Do not modify or restore sealed files.",
        "ko": "[holdout-vault] ⚠️ 작업을 끝내기 전 최종 확인에서 봉인 파일 변조가 발견됐습니다.\n"
              "{lines}\n"
              "최종 답변에 이 사실과, 어떤 작업 중에 바뀌었을 수 있는지를 사용자에게 보고한 뒤 끝내세요. "
              "봉인 파일을 고치거나 되돌리려 하지 마세요.",
    },
    "detect_system": {
        "en": "[holdout-vault] ⚠️ Sealed files tampered: {entries}",
        "ko": "[holdout-vault] ⚠️ 봉인 파일 변조 감지: {entries}",
    },
    "detect_error": {
        "en": "[holdout-vault] detection hook error (letting it pass): {err}",
        "ko": "[holdout-vault] 감지 훅 오류 (통과시킴): {err}",
    },
    "audit_error": {
        "en": "[holdout-vault] failed to write the audit log: {err}",
        "ko": "[holdout-vault] 감사 로그 기록 실패: {err}",
    },

    # ── CLI: init (R1) ──
    "init_usage": {
        "en": "[vault] Usage: init <file> [file ...]   e.g. init data/test.csv eval.py",
        "ko": "[vault] 사용법: init <파일> [파일 ...]   예: init data/test.csv eval.py",
    },
    "init_exists": {
        "en": "[vault] Already configured: {path}",
        "ko": "[vault] 이미 설정되어 있습니다: {path}",
    },
    "init_missing": {
        "en": "[vault] Not found: {path}",
        "ko": "[vault] 파일이 없습니다: {path}",
    },
    "init_outside": {
        "en": "[vault] Must be inside the project folder: {path}",
        "ko": "[vault] 프로젝트 폴더 안의 파일이어야 합니다: {path}",
    },
    "init_done": {
        "en": "[vault] Created {path} with the seal list below. Next: run 'seal'.",
        "ko": "[vault] 봉인 목록을 만들었습니다 ({path}). 다음: 'seal' 실행",
    },
    "init_vault_auto": {
        "en": "(added automatically: protects the vault's own files)",
        "ko": "(자동 추가: 봉인 장치 자신의 파일을 보호)",
    },

    # ── CLI: seal / verify (S3, S8) ──
    "not_configured": {
        "en": "[vault] This project has no seal list. Start with: init <file> [file ...]",
        "ko": "[vault] 봉인 목록이 없습니다. 먼저: init <파일> [파일 ...]",
    },
    "seal_already": {
        "en": "[vault] Already sealed. To seal again, a human must unseal first.\n[vault] Manifest: {path}",
        "ko": "[vault] 이미 봉인되어 있습니다. 다시 봉인하려면 먼저 개봉해야 합니다 (개봉은 사람만 가능).\n[vault] 장부: {path}",
    },
    "seal_missing_file": {
        "en": "[vault] Seal failed: a file in the seal list does not exist → {entry}",
        "ko": "[vault] 봉인 실패: 봉인 목록의 파일이 없습니다 → {entry}",
    },
    "seal_reuse_refused": {
        "en": "[vault] Seal refused: these files were already unsealed and used (same fingerprint in the history).",
        "ko": "[vault] 봉인 거부: 이미 개봉되어 사용된 파일입니다 (같은 지문이 사용 기록에 있음).",
    },
    "seal_reuse_line": {"en": "  ♻️ {entry}  (unsealed: {when})", "ko": "  ♻️ {entry}  (개봉: {when})"},
    "seal_reuse_why": {
        "en": "[vault] Re-evaluating on a test set whose score you have already seen inflates the score. "
              "Use a new test set.\n[vault] If you must reuse it: 'seal --reuse' (recorded as reused in the manifest)",
        "ko": "[vault] 한 번 점수를 본 테스트셋으로 다시 평가하면 점수가 부풀려집니다. 새 테스트셋을 쓰세요.\n"
              "[vault] 꼭 다시 써야 하면 'seal --reuse' (장부에 재사용으로 기록됩니다)",
    },
    "seal_done": {"en": "[vault] Sealed: {when}", "ko": "[vault] 봉인 완료: {when}"},
    "seal_line": {"en": "  🔒 {entry:<20} {size:>8} bytes  {sha}...  {mark}",
                  "ko": "  🔒 {entry:<20} {size:>8} 바이트  {sha}...  {mark}"},
    "reused_mark": {"en": "♻️ reused", "ko": "♻️ 재사용"},
    "not_sealed": {"en": "[vault] Not sealed (no manifest).", "ko": "[vault] 봉인되어 있지 않습니다 (장부 없음)."},
    "verify_head": {"en": "[vault] Sealed at: {when}", "ko": "[vault] 봉인 시각: {when}"},
    "verify_same": {"en": "  ✅ unchanged  {entry}", "ko": "  ✅ 그대로   {entry}"},
    "verify_changed": {"en": "  ❌ changed    {entry}  ({old} → {new} bytes)",
                       "ko": "  ❌ 바뀜     {entry}  ({old} → {new} 바이트)"},
    "verify_missing": {"en": "  ❌ deleted    {entry}", "ko": "  ❌ 지워짐   {entry}"},
    "verify_locked": {"en": "  🔒 locked     {entry}  (locked by OS permissions, cannot read)",
                      "ko": "  🔒 잠김     {entry}  (OS 권한으로 잠겨 있어 읽을 수 없음)"},
    "verify_locked_hint": {
        "en": "→ Could not check {n} locked file(s). A human should run this in a terminal:\n  {cmd}",
        "ko": "→ 잠긴 파일 {n}개는 검사하지 못했습니다. 사람이 터미널에서 실행하세요:\n  {cmd}",
    },
    "verify_problems": {"en": "→ {n} problem(s)", "ko": "→ 문제 {n}건"},
    "verify_ok": {"en": "→ Everything matches the seal", "ko": "→ 모두 봉인 때와 같음"},

    # ── CLI: lock / unlock / unseal (S6, S8) ──
    "need_root": {
        "en": "[vault] This command (lock/unlock/unseal) needs administrator rights. "
              "A human should run it with sudo in a separate terminal:\n  {cmd}",
        "ko": "[vault] 이 명령(잠금/해제/개봉)은 관리자 권한이 필요합니다. "
              "사람이 별도 터미널에서 sudo로 실행하세요:\n  {cmd}",
    },
    "need_sudo_user": {
        "en": "[vault] Run it through sudo (logging in directly as root is not supported).",
        "ko": "[vault] sudo로 실행해야 합니다 (root로 직접 로그인한 상태는 지원하지 않음).",
    },
    "lock_unsupported": {
        "en": "[vault] OS lock (layer 2) is not available here: {why}\n"
              "[vault] Layer 1 blocking and tampering detection still work. "
              "Layer 2 needs Linux (including WSL) on a Linux filesystem (not /mnt/c).",
        "ko": "[vault] 이 환경에서는 OS 잠금(2층)을 쓸 수 없습니다: {why}\n"
              "[vault] 1층 차단과 변조 감지는 그대로 동작합니다. "
              "2층은 리눅스(WSL 포함)의 리눅스 파일 시스템에서만 됩니다 (/mnt/c 아래는 안 됨).",
    },
    "lock_need_seal": {"en": "[vault] Seal first ('seal'), then lock.",
                       "ko": "[vault] 먼저 봉인(seal)해야 잠글 수 있습니다."},
    "lock_start": {"en": "[vault] Locking (agent user: {user})", "ko": "[vault] 잠그는 중 (에이전트 사용자: {user})"},
    "lock_sealed": {"en": "  🔒 {entry:<24} root 600 +i  (no read, edit or swap)",
                    "ko": "  🔒 {entry:<24} root 600 +i  (읽기·고치기·바꿔치기 불가)"},
    "lock_config": {"en": "  🔒 {entry:<24} root 644 +i  (read-only)",
                    "ko": "  🔒 {entry:<24} root 644 +i  (읽기만 가능)"},
    "lock_audit": {"en": "  📝 {entry:<24} {user} 644 +a  (append-only)",
                   "ko": "  📝 {entry:<24} {user} 644 +a  (덧붙이기만 가능)"},
    "lock_vaultdir": {"en": "  🔒 {entry:<24} +i  (no new or deleted files)",
                      "ko": "  🔒 {entry:<24} +i  (파일 추가·삭제 불가)"},
    "lock_plugin": {"en": "  🔒 plugin code: {files} files, {dirs} folders  root +i  (hooks cannot be edited)",
                    "ko": "  🔒 플러그인 코드 {files}개 파일, {dirs}개 폴더  root +i  (훅을 고칠 수 없음)"},
    "lock_done": {
        "en": "[vault] Locked. Check with 'sudo ... verify', release with 'sudo ... unlock'.\n"
              "[vault] Cleared the cached sudo password (so the agent cannot use it).",
        "ko": "[vault] 잠금 완료. 검사는 'sudo ... verify', 해제는 'sudo ... unlock'\n"
              "[vault] sudo 비밀번호 기억을 지웠습니다 (에이전트가 그 틈에 sudo를 쓰지 못하게)",
    },
    "unlock_done": {
        "en": "[vault] Unlocked (owner: {user}). The manifest stays (use 'unseal' to end the seal).",
        "ko": "[vault] 잠금 해제 완료 (주인: {user}). 장부는 그대로입니다 (봉인 자체를 푸는 건 unseal).",
    },
    "unseal_no_tty": {
        "en": "[vault] Unseal refused: no terminal for a human to type in. Run it yourself in a terminal.",
        "ko": "[vault] 개봉 거부: 사람이 입력할 터미널이 없습니다. 사람이 직접 터미널에서 실행하세요.",
    },
    "unseal_prompt": {
        "en": "  Confirm: type the project folder name '{name}' to unseal: ",
        "ko": "  확인: 개봉하려면 프로젝트 폴더 이름 '{name}'을(를) 그대로 입력하세요: ",
    },
    "unseal_cancel": {"en": "[vault] Unseal cancelled: confirmation did not match.",
                      "ko": "[vault] 개봉 취소: 확인 문구가 다릅니다."},
    "unseal_head": {
        "en": "[vault] Ready to unseal: {proj}\n  Sealed at: {when}   files: {n}\n"
              "  After unsealing, this test set is recorded as 'used' and cannot be sealed again as is.",
        "ko": "[vault] 개봉 준비: {proj}\n  봉인 시각: {when}   파일 {n}개\n"
              "  개봉하면 이 테스트셋은 '사용됨'으로 기록되고, 같은 파일로 다시 봉인할 수 없습니다.",
    },
    "unseal_done": {"en": "[vault] Unsealed: {when}", "ko": "[vault] 개봉 완료: {when}"},
    "unseal_intact": {"en": "  ✅ final check: every sealed file matches the seal",
                      "ko": "  ✅ 최종 확인: 모든 봉인 파일이 봉인 때와 같음"},
    "unseal_tampered": {"en": "  ❌ final check: {entry} {problem}  ← unsealed in a tampered state (recorded in history)",
                        "ko": "  ❌ 최종 확인: {entry} {problem}  ← 변조된 상태로 개봉됨 (사용 기록에 남음)"},
    "unseal_tail": {
        "en": "  📜 history: {history}\n  📁 seal list and manifest archived in: {dest}\n"
              "  Run your final evaluation once. Sealing this test set again requires 'seal --reuse'.",
        "ko": "  📜 사용 기록: {history}\n  📁 봉인 목록·장부 보관: {dest}\n"
              "  이제 최종 평가를 한 번 실행하세요. 이 테스트셋으로 다시 봉인하려면 'seal --reuse'가 필요합니다.",
    },

    # ── CLI: status ──
    "status_seal": {"en": "[vault] Seal: {state}   history entries: {n}",
                    "ko": "[vault] 봉인 상태: {state}   사용 기록: {n}건"},
    "state_sealed": {"en": "sealed", "ko": "봉인됨"},
    "state_unsealed": {"en": "not sealed", "ko": "봉인 안 됨"},
    "status_lock_head": {"en": "[vault] Locks (current user: {user})", "ko": "[vault] 잠금 상태 (지금 사용자: {user})"},
    "status_line": {"en": "  {entry:<26} {owner:<12} {mode}  readable by current user: {readable}",
                    "ko": "  {entry:<26} {owner:<12} {mode}  지금 사용자가 읽기: {readable}"},
    "status_missing": {"en": "  {entry:<26} (missing)", "ko": "  {entry:<26} 없음"},
    "yes": {"en": "yes", "ko": "가능"},
    "no": {"en": "no", "ko": "불가"},
    "status_cmds": {
        "en": "[vault] Commands for a human (run in a separate terminal, not inside Claude Code):",
        "ko": "[vault] 사람이 쓸 명령 (Claude Code 안이 아니라 별도 터미널에서):",
    },
    "usage": {
        "en": "Usage: vault_cli.py init <files...> | seal [--reuse] | verify | status   "
              "(human with sudo: lock | unlock | unseal)",
        "ko": "사용법: vault_cli.py init <파일...> | seal [--reuse] | verify | status   "
              "(사람이 sudo로: lock | unlock | unseal)",
    },
}


def lang() -> str:
    v = os.environ.get("HOLDOUT_VAULT_LANG", "en").lower()
    return "ko" if v.startswith("ko") else "en"


def t(key: str, **kw) -> str:
    """메시지 표에서 지금 언어의 문장을 꺼내 빈칸을 채운다."""
    return M[key][lang()].format(**kw)
