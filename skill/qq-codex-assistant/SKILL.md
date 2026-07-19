---
name: qq-codex-assistant
description: Configure, operate, verify, and troubleshoot a Windows QQ group assistant backed by NapCat OneBot 11 and Codex CLI, including completion notifications, multi-group @ replies, full-access task-user allowlists, restricted chat, persistent sessions, attachments, interruption, scheduled startup, and customizable assistant name/persona. Use when Codex needs to install this packaged framework, change QQ/group permissions or persona, send a completion notice, or diagnose the responder.
---

# QQ Codex Assistant

Keep secrets in user environment variables and NapCat's local configuration. Never print tokens, cookies, passwords, or private identifiers in logs or final answers.

## Install or reconfigure

1. Read `references/configuration.md` completely.
2. From the package root, obtain or create `config/setup.answers.json` from the example. Store no token in this file.
3. Run `scripts/Install-QQCodexAssistant.ps1 -ConfigPath <absolute-path>` from PowerShell.
4. Restart NapCat/QQ when the installer reports that its OneBot configuration changed.
5. Run `scripts/Verify-QQCodexAssistant.ps1` and fix every failed required check.
6. Send a live test only with the user's authorization:

   ```powershell
   python scripts/send_qq_notification.py --title "连接测试" --summary "QQ Codex 助手配置成功。"
   ```

7. Report configured non-secret values, verification, exact remaining manual steps, and the warning that task-allowlisted QQ accounts have full Windows-user authority.

## Completion notices

After genuinely completing a task, run:

```powershell
python scripts/send_qq_notification.py --title "简短标题" --summary "真实、简洁的完成摘要"
```

With OneBot 11, add repeatable `--image` or `--file` arguments for authorized local artifacts. Retry once only for a transient network/server failure. Never notify for blocked or incomplete work.

## Responder

Use `scripts/qq_codex_responder.py`. It accepts @ mentions only from `QQ_CODEX_GROUP_IDS`, serializes requests through one worker, and persists sessions outside the skill folder. QQ accounts in `QQ_CODEX_TASK_USER_IDS` receive full Codex task access; all others receive isolated read-only text chat.

Exact messages `中断`, `停止`, `/stop`, and `/cancel` interrupt an authorized active request. Privileged tasks may deliver authorized artifacts with standalone `::qq-image{path="..."}` and `::qq-file{path="...",name="..."}` directives.

## Configuration

Required OneBot variables: `QQ_NOTIFY_PROVIDER=onebot11`, `QQ_ONEBOT_BASE_URL`, `QQ_ONEBOT_ACCESS_TOKEN`, `QQ_GROUP_ID`, and `QQ_CODEX_GROUP_IDS`. Keep `QQ_GROUP_ID` as the single completion-notification group. Keep `QQ_CODEX_TASK_USER_IDS` empty to grant nobody task authority.

Identity variables: `QQ_ASSISTANT_NAME` changes generated text; `QQ_ASSISTANT_PERSONA` changes the system prompt. Changing the visible QQ nickname or group card is a separate manual QQ operation.

Optional variables include `QQ_ONEBOT_WS_URL`, `QQ_CODEX_COMMAND`, `QQ_CODEX_MODEL`, `QQ_CODEX_REASONING_EFFORT`, `QQ_CODEX_WORKDIR`, `QQ_CODEX_SESSION_FILE`, `QQ_CODEX_MAX_REPLY_CHARS`, `QQ_ATTACHMENT_MAX_BYTES`, and `QQ_ATTACHMENT_ROOTS`.

## Guardrails

- Bind NapCat OneBot to `127.0.0.1` unless remote access is intentionally secured.
- Use a long random OneBot token; do not reuse the NapCat WebUI token.
- Never place an untrusted QQ number in the full-access task allowlist.
- Keep notification delivery separate from normal group replies.
- Do not attach credentials, browser profiles, private keys, cookies, unrelated files, or private logs.
