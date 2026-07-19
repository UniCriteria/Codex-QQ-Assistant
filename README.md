# QQ Codex 助手一键交接包

## 项目介绍

这是一个支持 Windows、macOS 与 Linux 的 QQ 群 Codex 助手交接包。它把 NapCat 提供的 OneBot 11 QQ 消息接口、Codex CLI 的本机任务能力和 Python responder 连接起来，让 QQ 群成员可以通过 @机器人进行对话；经过白名单授权的 QQ 账号还可以提交本机 Codex 任务。

交接包不包含 QQ 号、群号、OneBot token、Cookie 或其他私密配置。使用者需要填写自己的账号与群信息，安装脚本会生成独立 token。

## 核心功能

- QQ 群 @助手、自动 @原请求者。
- 白名单用户可提交完整 Codex 任务；其他用户仅能使用隔离的只读文字会话。
- 单独通知群、持久会话、串行队列和高优先级中断。
- 将受权任务生成的图片或文件交付回原群。
- 自定义助手名字与性格。
- 增量修改并备份 NapCat 配置，安装 Codex skill。
- Windows Task Scheduler、Linux systemd 用户服务、macOS LaunchAgent 自启动。
- 不展示 token 的本机验证。

## 架构

| 组件 | 作用 |
| --- | --- |
| QQ + NapCat | 登录机器人 QQ，把消息转换为 OneBot 11 事件与 API |
| OneBot HTTP + 正向 WebSocket | 发送群消息/附件并接收 @事件 |
| Python responder | 群过滤、权限判断、单任务队列、会话与附件路由 |
| Codex CLI | 执行受限对话或经过授权的本机任务 |
| Codex skill | 约束通知、安装、运行、排错和安全工作流 |
| 平台服务 | Windows 计划任务、systemd user 或 launchd 保持 responder 运行 |

```mermaid
flowchart LR
    U["QQ群成员"] -->|"@机器人"| Q["QQ + NapCat"]
    Q -->|"OneBot WebSocket"| R["Python responder"]
    R --> P{"任务用户白名单"}
    P -->|"命中"| F["Codex 完整任务"]
    P -->|"未命中"| C["Codex 受限聊天"]
    F --> R
    C --> R
    R -->|"OneBot HTTP"| Q
```

## 权限与安全

- `QQ_CODEX_GROUP_IDS` 决定允许呼叫助手的群。
- `QQ_CODEX_TASK_USER_IDS` 决定拥有当前操作系统用户完整权限的 QQ 账号。
- `QQ_GROUP_ID` 只指定完成通知群。
- OneBot 默认只监听 `127.0.0.1`。
- token 随机生成；Windows 存入用户环境变量，macOS/Linux 存入权限为 `0600` 的用户配置文件。
- 附件可限制到指定根目录并设置大小上限。

任务白名单等同于远程授予当前 OS 用户可访问的数据和程序权限。只加入完全可信的账号；留空最安全。

## 运行环境

- Windows 10/11；或带 systemd 用户会话的 Linux；或 macOS。
- Python 3.11 或更高版本。
- 已安装、已登录且可从命令行运行的 Codex CLI。
- 可用的 QQ/NapCat 部署，机器人已加入目标群。

NapCat/QQ 的可用安装方式取决于操作系统和 NapCat 当前发行版。macOS/Linux 可使用官方支持的本机、容器或兼容部署；安装器只要求能访问其本地/挂载配置目录和回环 OneBot 端口，不会替你完成 QQ 扫码登录。

## 快速开始

### Windows

1. 将 `config/setup.answers.example.json` 复制为 `config/setup.answers.json` 并填写非敏感内容。
2. 运行：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Install-QQCodexAssistant.ps1 -ConfigPath .\config\setup.answers.json
   ```

3. 重启 NapCat/QQ，再运行：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Verify-QQCodexAssistant.ps1
   ```

### macOS / Linux

1. 将 `config/setup.answers.unix.example.json` 复制为 `config/setup.answers.json` 并填写非敏感内容。
2. 运行：

   ```bash
   bash scripts/Install-QQCodexAssistant.sh --config "$PWD/config/setup.answers.json"
   ```

3. 重启 NapCat/QQ，再运行：

   ```bash
   bash scripts/Verify-QQCodexAssistant.sh
   ```

Unix 安装器会在 `${XDG_CONFIG_HOME:-~/.config}/qq-codex-assistant/` 建立私有配置和 Python 虚拟环境。Linux 注册 `codex-qq-responder.service`；macOS 注册 `com.codex.qq-responder` LaunchAgent。Linux 如需注销后继续运行，可由用户按需执行 `loginctl enable-linger "$USER"`，安装器不会自动改变该系统策略。

自动安装不会发送群消息。只有得到用户同意后才发送测试通知。

## 配置字段

- `botQq`：NapCat 登录的机器人数字 QQ 号。
- `notificationGroupId`：完成通知群号。
- `conversationGroupIds`：允许 @助手的群号列表。
- `taskUserIds`：拥有完整本机任务权限的 QQ 号列表；可留空。
- `assistantName` / `assistantPersona`：回复名字与表达风格。
- `napcatConfigDir`：NapCat 配置目录；容器部署填写宿主机挂载目录。
- `codexWorkdir`：受权任务的起始工作目录。
- `attachmentRoots`：允许发送附件的根目录列表。

完整字段、平台服务、迁移、卸载与排错见 `skill/qq-codex-assistant/references/configuration.md`。

## 目录结构

- `AGENTS.md`：交给 Codex 的自动配置规则。
- `config/`：Windows 与 Unix 非敏感问卷示例。
- `scripts/Install-QQCodexAssistant.ps1`：Windows 安装器。
- `scripts/Install-QQCodexAssistant.sh`：macOS/Linux 安装入口。
- `scripts/Verify-QQCodexAssistant.ps1`、`scripts/Verify-QQCodexAssistant.sh`：平台验证入口。
- `skill/qq-codex-assistant/`：可安装 skill、Python responder 与 notifier。
- `tests/`：Python 回归测试。

## 官方入口

- NapCat：<https://github.com/NapNeko/NapCatQQ>
- NapCat 文档：<https://napcat.napneko.icu/>
- OpenAI Codex：<https://developers.openai.com/codex/>

NapCat 与 QQ 的安装方式会随版本变化。只从官方入口获取发行物；不要从不明镜像下载注入器或配置文件。
