# NapCat + QQ + Codex 跨平台配置手册

## 目录

1. 架构与权限
2. 平台准备
3. NapCat 与 OneBot 11
4. 账号、群号与助手身份
5. 自动安装
6. 配置持久化与自启动
7. 验证、测试与日常使用
8. 安全、迁移、卸载与排错

## 1. 架构与权限

消息路径：QQ群 @机器人 → NapCat OneBot 11 WebSocket → Python responder → Codex CLI → OneBot HTTP 回群。完成通知由 notifier 直接调用 OneBot HTTP。

必须区分：

- 机器人 QQ 号：NapCat 登录的账号。
- 对话群号：只有这些群能 @助手。
- 任务用户 QQ 号：白名单内账号可让 Codex 以运行服务的 OS 用户权限读写文件、运行程序和使用工具。
- 通知群号：接收普通 Codex 任务完成通知；建议与对话群分开。

白名单外账号只获得彼此隔离的只读文字会话。空任务白名单表示无人能从 QQ 发起本机任务。

## 2. 平台准备

所有平台均需：

1. Python 3.11+。
2. 已登录并可在命令行运行的 Codex CLI。
3. 一个专用 QQ 机器人号，并已加入目标群。
4. 可用的 NapCat 部署和可写的配置目录。
5. 群主或管理员知情；文件上传可能需要群权限。

平台差异：

- Windows：使用本机 QQ/NapCat、PowerShell 与 Task Scheduler。
- Linux：安装器要求 `systemctl --user` 可用；无 systemd 的发行版用 `--skip-service-registration` 后自行注册进程守护。
- macOS：安装器使用当前图形用户的 LaunchAgent。
- 容器化 NapCat：把 `napcatConfigDir` 指向宿主机上的配置挂载目录，并确保 responder 能通过配置的回环 URL 访问 OneBot。若 NapCat 在独立容器网络中，需自行安全地映射端口；安装器仍拒绝把 OneBot host 配成公网地址。

只从 NapCat 官方仓库、Release 或文档获取安装方式。首次扫码、安全验证和 QQ 登录必须由账号持有人完成。

## 3. NapCat 与 OneBot 11

安装器会定位 `onebot11_<机器人QQ号>.json`，保留原端点，添加或更新名为 `Codex QQ Assistant` 的 HTTP server，并在修改前创建时间戳备份。

推荐端点：

- Host：`127.0.0.1`
- Port：`3000`，冲突时使用其他 1024–65535 端口
- HTTP：启用
- 正向 WebSocket：启用
- CORS：关闭
- 消息格式：`array`
- Debug：关闭
- Token：由安装器生成的随机长 token

WebUI token 与 OneBot token 用途不同，不得复用。修改后重启 NapCat/QQ。

## 4. 账号、群号与助手身份

配置文件映射：

- `botQq`：机器人数字 QQ 号，用于定位 NapCat 配置。
- `notificationGroupId` → `QQ_GROUP_ID`。
- `conversationGroupIds` → `QQ_CODEX_GROUP_IDS`。
- `taskUserIds` → `QQ_CODEX_TASK_USER_IDS`。
- `assistantName` → `QQ_ASSISTANT_NAME`。
- `assistantPersona` → `QQ_ASSISTANT_PERSONA`。

所有 QQ 号和群号均为数字 ID，不是昵称、手机号、邀请链接或腾讯开放平台 OpenID。

名字用于回复、排队状态和通知文案；性格进入提示词。它们不会自动修改 QQ 昵称或群名片。性格不能覆盖权限、安全规则或 Codex 系统规则。

## 5. 自动安装

### Windows

从 `config/setup.answers.example.json` 创建 `config/setup.answers.json`，然后运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Install-QQCodexAssistant.ps1 -ConfigPath .\config\setup.answers.json
```

脚本会修改并备份 NapCat JSON、安装 `websocket-client`、备份并安装 skill、写入当前用户环境变量，以及注册 `Codex-QQ-Responder` 登录任务。

### macOS / Linux

从 `config/setup.answers.unix.example.json` 创建 `config/setup.answers.json`，然后运行：

```bash
bash scripts/Install-QQCodexAssistant.sh --config "$PWD/config/setup.answers.json"
```

安装器会：

1. 验证数字 ID、目录、Python 与 Codex CLI。
2. 修改并备份 NapCat JSON。
3. 备份并安装 skill 到 `${CODEX_HOME:-~/.codex}/skills/qq-codex-assistant`。
4. 在用户配置目录创建私有虚拟环境并安装 `websocket-client`。
5. 将运行设置写入权限为 `0600` 的 `environment.json`。
6. Linux 注册并启动 systemd 用户服务；macOS 注册并启动 LaunchAgent。

可选参数：

- `--skip-dependency-install`：不创建/更新私有虚拟环境。
- `--skip-service-registration`：只安装配置和 skill，不注册自启动，适合无 systemd Linux 或自定义守护方式。
- `PYTHON_BIN=/path/to/python3`：指定运行安装器的 Python。

安装脚本不会发送群消息。

## 6. 配置持久化与自启动

### Windows

设置保存在当前 Windows 用户环境变量中。计划任务名为 `Codex-QQ-Responder`。

### Linux

- 私有配置：`${XDG_CONFIG_HOME:-~/.config}/qq-codex-assistant/environment.json`
- Python 环境：同目录下的 `venv/`
- 服务：`${XDG_CONFIG_HOME:-~/.config}/systemd/user/codex-qq-responder.service`
- 状态与会话：`${XDG_STATE_HOME:-~/.local/state}/qq-codex-responder/`

常用命令：

```bash
systemctl --user status codex-qq-responder.service
systemctl --user restart codex-qq-responder.service
journalctl --user -u codex-qq-responder.service -n 100
```

如需注销后仍运行，由用户评估后执行 `loginctl enable-linger "$USER"`。这会改变系统登录策略，安装器不会自动执行。

### macOS

- 私有配置：`${XDG_CONFIG_HOME:-~/.config}/qq-codex-assistant/environment.json`
- LaunchAgent：`~/Library/LaunchAgents/com.codex.qq-responder.plist`
- 日志：`~/Library/Logs/QQCodexAssistant.log` 与 `.error.log`
- 状态与会话：`${XDG_STATE_HOME:-~/.local/state}/qq-codex-responder/`

常用命令：

```bash
launchctl print "gui/$(id -u)/com.codex.qq-responder"
launchctl kickstart -k "gui/$(id -u)/com.codex.qq-responder"
```

notifier 与 responder 会自动加载默认 Unix 私有配置。只有非默认路径才设置 `QQ_ASSISTANT_ENV_FILE`。不要显示或提交 `environment.json`；它包含 OneBot token 和私密 ID。

## 7. 验证、测试与日常使用

重启 NapCat/QQ 后运行：

```powershell
# Windows
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Verify-QQCodexAssistant.ps1
```

```bash
# macOS / Linux
bash scripts/Verify-QQCodexAssistant.sh
```

验证会检查配置名、权限、Python、`websocket-client`、Codex CLI、NapCat 端点、skill、后台服务和 responder 配置；不输出 token，也不发消息。

得到用户明确同意后才发送测试通知：

```bash
python3 "${CODEX_HOME:-$HOME/.codex}/skills/qq-codex-assistant/scripts/send_qq_notification.py" \
  --title "连接测试" --summary "QQ Codex 助手配置成功。"
```

群聊测试：

- 白名单外账号：`@机器人 你好`，应只获得文字对话。
- 白名单账号：先发无害任务，再逐步测试本机能力。
- 中断：`@机器人 /stop`。
- 队列繁忙时会显示前方请求数量。

## 8. 安全、迁移、卸载与排错

安全底线：

- 任务白名单账号拥有服务 OS 用户的完整权限。
- OneBot 仅绑定回环地址，除非另行部署 TLS、认证、防火墙和反向代理。
- 附件根目录只允许明确的输出目录，不要设置整个系统盘或根目录。
- 不公开实际 `setup.answers.json`、`environment.json`、token、QQ Cookie、二维码缓存或会话文件。

常见问题：

- `Missing required environment variable`：重新运行平台安装器；只检查变量名，不展示值。
- `connection refused`：NapCat/QQ 未启动、端口未映射或配置未重启生效。
- `401/403`：NapCat token 与私有配置不一致；重新安装以统一配置，不要打印 token。
- 收不到 @：检查群号、机器人账号、正向 WebSocket 和实际 @对象。
- Codex 找不到：确认交互 shell 可运行 `codex`；Unix 安装器会保存其绝对路径，也可在问卷中填写 `codexCommand`。
- Linux 服务失败：检查 `systemctl --user status`；无 systemd 时跳过注册并使用本机进程管理器。
- macOS 服务失败：检查 `launchctl print` 与用户日志；LaunchAgent 只在对应图形用户会话中运行。
- 文件发送失败：检查存在性、大小、附件根目录和机器人群权限。
- 第二实例无法启动：单实例锁的正常保护；检查服务是否已在运行。

迁移时只复制干净包和非敏感答案，在新机器重新运行安装器。不要复制旧 token、私有环境、QQ Cookie 或会话文件。

卸载：

- Windows：停止并删除计划任务，删除 skill 和 `QQ_*` 用户环境变量。
- Linux：`systemctl --user disable --now codex-qq-responder.service`，再删除 unit、skill 与私有配置目录。
- macOS：`launchctl bootout "gui/$(id -u)" ~/Library/LaunchAgents/com.codex.qq-responder.plist`，再删除 plist、skill 与私有配置目录。
- 所有平台：从 NapCat 配置中只移除名称为 `Codex QQ Assistant` 的端点，保留其他端点和备份。
