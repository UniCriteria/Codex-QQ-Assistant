---
name: qq-codex-assistant
description: Configure, operate, verify, and troubleshoot a Windows, macOS, or Linux QQ group assistant backed by NapCat OneBot 11 and Codex CLI, including completion notifications, multi-group @ replies, full-access task-user allowlists, restricted chat, persistent sessions, attachments, interruption, per-user background startup, and customizable assistant name/persona. Use when Codex needs to install this packaged framework, change QQ/group permissions or persona, send a completion notice, or diagnose the responder.
---

# QQ Codex Assistant

Keep secrets in the platform-specific private environment store and NapCat's local configuration. Never print tokens, cookies, passwords, or private identifiers in logs or final answers.

## Install or reconfigure

1. Read `references/configuration.md` completely.
2. From the package root, create `config/setup.answers.json` from the Windows or Unix example. Store no token in this file.
3. Run the platform installer:

   - Windows: `scripts/Install-QQCodexAssistant.ps1 -ConfigPath <absolute-path>`
   - macOS/Linux: `bash scripts/Install-QQCodexAssistant.sh --config <absolute-path>`

4. Restart NapCat/QQ when the installer reports that its OneBot configuration changed.
5. Run the matching `Verify-QQCodexAssistant.ps1` or `Verify-QQCodexAssistant.sh` and fix every failed required check.
6. Send a live test only with the user's authorization:

   ```bash
   python3 scripts/send_qq_notification.py --title "连接测试" --summary "QQ Codex 助手配置成功。"
   ```

7. Report configured non-secret values, verification, exact remaining manual steps, and the warning that task-allowlisted QQ accounts have full authority of the current OS user.

## Completion notices

After genuinely completing a task, run:

```bash
python3 scripts/send_qq_notification.py --title "简短标题" --summary "真实、简洁的完成摘要"
```

With OneBot 11, add repeatable `--image` or `--file` arguments for authorized local artifacts. Retry once only for a transient network/server failure. Never notify for blocked or incomplete work.

## Responder

Use `scripts/qq_codex_responder.py`. It accepts @ mentions only from `QQ_CODEX_GROUP_IDS`, serializes requests through one worker, and persists sessions in the platform's user-state directory. QQ accounts in `QQ_CODEX_TASK_USER_IDS` receive full Codex task access; all others receive isolated read-only text chat.

Exact messages `中断`, `停止`, `/stop`, and `/cancel` interrupt an authorized active request. Privileged tasks may deliver authorized artifacts with standalone `::qq-image{path="..."}` and `::qq-file{path="...",name="..."}` directives.

## Platform configuration

- Windows persists user environment variables and uses Task Scheduler.
- Linux stores private settings under `${XDG_CONFIG_HOME:-~/.config}/qq-codex-assistant/environment.json` and uses a systemd user service.
- macOS uses the same private settings file and a LaunchAgent.
- Unix installers create a private Python virtual environment for `websocket-client`; notifier code itself uses only the standard library.
- Set `QQ_ASSISTANT_ENV_FILE` only when a non-default Unix settings path is required.

Required OneBot variables: `QQ_NOTIFY_PROVIDER=onebot11`, `QQ_ONEBOT_BASE_URL`, `QQ_ONEBOT_ACCESS_TOKEN`, `QQ_GROUP_ID`, and `QQ_CODEX_GROUP_IDS`. Keep `QQ_GROUP_ID` as the single completion-notification group. Keep `QQ_CODEX_TASK_USER_IDS` empty to grant nobody task authority.

Identity variables: `QQ_ASSISTANT_NAME` changes generated text; `QQ_ASSISTANT_PERSONA` changes the system prompt. Changing the visible QQ nickname or group card is a separate manual QQ operation.

Optional variables include `QQ_ONEBOT_WS_URL`, `QQ_CODEX_COMMAND`, `QQ_CODEX_MODEL`, `QQ_CODEX_REASONING_EFFORT`, `QQ_CODEX_WORKDIR`, `QQ_CODEX_SESSION_FILE`, `QQ_CODEX_MAX_REPLY_CHARS`, `QQ_ATTACHMENT_MAX_BYTES`, and `QQ_ATTACHMENT_ROOTS`.

## Guardrails

- Bind NapCat OneBot to `127.0.0.1` unless remote access is intentionally secured.
- Use a long random OneBot token; do not reuse the NapCat WebUI token.
- Never place an untrusted QQ number in the full-access task allowlist.
- Keep notification delivery separate from normal group replies.
- Do not attach credentials, browser profiles, private keys, cookies, unrelated files, or private logs.
