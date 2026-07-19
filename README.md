# QQ Codex 助手一键交接包

## 项目介绍

这是一个支持 Windows、macOS 与 Linux 的 QQ 群 Codex 助手交接包。它的主要使用方式是把整个文件夹交给 Codex，Codex 会读取包内规则，自动执行所需的命令行安装、配置、自启动注册和验证命令，然后输出需要进行手动配置的流程。

配置完成后，NapCat 提供 OneBot 11 QQ 消息接口，Python responder 连接 Codex CLI。群成员可以通过 @机器人进行对话；经过白名单授权的 QQ 账号还可以提交本机 Codex 任务。

交接包不包含 QQ 号、群号、OneBot token、Cookie 或其他私密配置。使用者需要填写自己的账号与群信息，安装脚本会生成独立 token。

## 快速开始：把文件夹交给 Codex

1. 下载或克隆本项目的完整文件夹。
2. 将文件夹发给Codex。
3. 发送下面这段话：

   > 请阅读本目录的 README.md、AGENTS.md 和 skill 配置，帮我把 QQ Codex 助手完整配置好。先检查当前操作系统和已有环境，缺少的 QQ 号、群号、目录等信息再问我。你可以自动执行所有必要的命令行安装、配置、自启动和验证命令；需要下载软件、扫码登录、输入系统密码或发送测试群消息时先让我确认。不要显示、记录或回传任何 token、Cookie、密码。

4. 按 Codex 的提示提供必要信息并完成 QQ/NapCat 扫码或系统授权，其余命令由 Codex 执行。

Codex 会按顺序自动完成：

- 阅读本包规则和完整配置手册，识别 Windows、macOS 或 Linux。
- 检查 Python 3.11+、Codex CLI、QQ/NapCat、OneBot 和平台服务管理器。
- 在得到下载许可后，使用官方来源或系统包管理器执行缺失组件的命令行安装步骤。
- 从对应示例创建 `config/setup.answers.json`，只询问仍然缺少的非密钥信息。
- 执行 Windows PowerShell 安装器，或 macOS/Linux shell 安装器。
- 生成随机 OneBot token、备份并修改 NapCat 配置、安装 Codex skill 和 Python 依赖。
- 注册 Windows 计划任务、Linux systemd 用户服务或 macOS LaunchAgent。
- 重启或提示重启需要人工登录的 QQ/NapCat 组件，执行验证脚本并继续修复失败项。
- 只有在得到明确许可后，才发送真实 QQ 测试消息。

通常只有以下步骤必须由用户亲自完成：

- 提供机器人 QQ 号、群号、任务权限账号、助手名称/性格和本机目录。
- 扫码登录 QQ/NapCat，完成验证码、安全确认或系统密码输入。
- 决定是否安装缺失软件、是否授予高权限 QQ 账号完整本机任务能力、是否发送测试消息。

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

## 手动配置参考

以下命令是 Codex 自动配置时调用的底层入口。只有需要手工安装、复现问题或在没有 Codex 的环境中操作时才需要直接运行。

### Windows

1. 将 `config/setup.answers.example.json` 复制为 `config/setup.answers.json` 并填写非敏感内容。
2. 执行安装：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Install-QQCodexAssistant.ps1 -ConfigPath .\config\setup.answers.json
   ```

3. 重启 NapCat/QQ，再执行验证：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Verify-QQCodexAssistant.ps1
   ```

### macOS / Linux

1. 将 `config/setup.answers.unix.example.json` 复制为 `config/setup.answers.json` 并填写非敏感内容。
2. 执行安装：

   ```bash
   bash scripts/Install-QQCodexAssistant.sh --config "$PWD/config/setup.answers.json"
   ```

3. 重启 NapCat/QQ，再执行验证：

   ```bash
   bash scripts/Verify-QQCodexAssistant.sh
   ```

Unix 安装器会在 `${XDG_CONFIG_HOME:-~/.config}/qq-codex-assistant/` 建立私有配置和 Python 虚拟环境。Linux 注册 `codex-qq-responder.service`；macOS 注册 `com.codex.qq-responder` LaunchAgent。Linux 如需注销后继续运行，可由用户按需执行 `loginctl enable-linger "$USER"`，安装器不会自动改变该系统策略。

自动安装和验证不会发送群消息。只有得到用户明确同意后，Codex 才会发送测试通知。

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

NapCat 与 QQ 的安装方式会随版本变化。
