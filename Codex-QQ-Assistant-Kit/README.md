# QQ Codex 助手一键交接包

## 项目介绍

这是一个面向 Windows 的 QQ 群 Codex 助手交接包。它把 NapCat 提供的 OneBot 11 QQ 消息接口、Codex CLI 的本机任务能力和 Python responder 连接起来，让 QQ 群成员可以通过 @机器人进行对话；经过白名单授权的 QQ 账号还可以从群里提交本机 Codex 任务。

本项目不是一个新的 QQ 客户端，也不捆绑 QQ、NapCat 或 Codex 安装程序。它提供的是一套可审计、可迁移的配置框架：把整个目录交给 Codex，Codex 就能根据本目录的规则收集必要信息、安装 skill、配置 NapCat、注册自启动并完成验证。

交接包不包含创建者机器上的 QQ 号、群号、OneBot token、Cookie 或其他私密配置。每位使用者都需要在自己的电脑上填写账号与群信息，并由安装脚本生成独立 token。

## 核心功能

- QQ 群 @助手：仅在配置的对话群中响应，自动 @原请求者。
- Codex 完整任务：白名单 QQ 账号可以读写文件、运行命令、修改代码并使用当前 Codex 的 skills、插件和工具。
- 受限普通聊天：非白名单成员使用彼此隔离的只读会话，不能访问本机文件、命令、浏览器或其他操作工具。
- 完成通知：普通 Codex 任务完成后，可向单独配置的通知群发送简洁结果。
- 持久会话：服务或电脑重启后继续使用原有 Codex 对话上下文。
- 串行队列：一次只执行一个请求，后续任务显示排队位置，防止多个任务同时争用电脑。
- 高优先级中断：支持 `中断`、`停止`、`/stop` 和 `/cancel`，按用户权限终止当前任务。
- 文件与图片交付：受信任务可以把生成的本地文件或图片发送回发起任务的群。
- 自定义身份：可分别配置助手名字和性格；性格会进入提示词，名字用于回复和通知文案。
- 自动化部署：安装脚本备份并增量修改 NapCat 配置、安装 skill、写入用户环境变量并注册登录计划任务。
- 非泄密验证：验证脚本检查 Python、Codex、NapCat、WebSocket、skill 和计划任务，但不输出 token。

## 技术框架

| 组件 | 作用 |
| --- | --- |
| Windows QQ + NapCat | 登录机器人 QQ，并把 QQ 消息转换为 OneBot 11 事件和 API |
| OneBot 11 HTTP | 发送群消息、完成通知、图片和群文件 |
| OneBot 11 正向 WebSocket | 持续接收群消息与 @事件 |
| Python responder | 群过滤、QQ 权限判断、单任务队列、会话持久化、输出与附件路由 |
| Codex CLI | 执行文字对话或经过授权的本机 Codex 任务 |
| Codex skill | 约束通知、安装、运行、排错和安全工作流 |
| PowerShell | 自动配置 NapCat、用户环境变量、Python 依赖和 Windows 计划任务 |

```mermaid
flowchart LR
    U["QQ群成员"] -->|"@机器人"| Q["QQ + NapCat"]
    Q -->|"OneBot WebSocket 事件"| R["Python responder"]
    R --> P{"QQ 是否在任务白名单"}
    P -->|"是"| F["Codex CLI 完整任务模式"]
    P -->|"否"| C["Codex CLI 受限聊天模式"]
    F --> R
    C --> R
    R -->|"OneBot HTTP 回复/附件"| Q
    Q --> U
    N["普通 Codex 完成通知"] -->|"OneBot HTTP"| Q
```

## 权限与安全模型

本框架把“能和助手聊天”与“能控制电脑”严格分开：

- `QQ_CODEX_GROUP_IDS` 决定哪些群可以呼叫助手。
- `QQ_CODEX_TASK_USER_IDS` 决定哪些 QQ 账号拥有当前 Windows 用户级别的完整任务权限。
- 未列入任务白名单的账号只能使用隔离的只读文字聊天。
- `QQ_GROUP_ID` 专门指定完成通知群，避免把通知误发到其他群。
- OneBot 默认只监听 `127.0.0.1`，不向局域网或公网开放。
- OneBot token 由安装脚本随机生成，只写入 NapCat 配置和当前用户环境变量，不写入共享问卷或文档。
- 附件可限制在指定根目录内，并有单文件大小上限。

任务白名单内账号可以操作当前 Windows 用户可访问的数据和程序。只应加入完全可信的 QQ 账号；不需要远程任务能力时，将白名单留空。

## 运行环境

- Windows 10 或 Windows 11
- 可正常登录的专用机器人 QQ 号
- Windows QQ 与 NapCat
- Python 3.11 或更高版本
- 已安装、已登录并可在命令行运行的 Codex CLI
- 机器人已加入需要使用的 QQ 群

## 快速开始

把整个文件夹交给 Codex（最好直接作为工作区打开），然后说：

> 请按照本目录 AGENTS.md 为我配置 QQ Codex 助手。先检查环境；缺少的账号、群号、名字和性格再问我。不要展示或记录任何 token。

Codex 会安装本包内的 skill、配置 NapCat OneBot 11、写入当前 Windows 用户环境变量、注册登录自启动任务并运行验证。首次配置仍需要你亲自完成 QQ/NapCat 登录和扫码。

## 配置前需要决定

- 一个专用机器人 QQ 号：建议不要用主号；机器人号需加入目标群。
- 一个通知群号：只接收任务完成通知。
- 一个或多个对话群号：只有这些群里 @机器人 才响应。
- 完整任务权限 QQ 号：只有这些账号能让 Codex 读写文件、执行命令和操作当前电脑。留空最安全。
- 助手名字和性格：名字影响回复文字，不会自动修改 QQ 昵称或群名片。
- NapCat 配置目录：通常是 NapCat 安装目录下的 `config` 文件夹。

## 目录结构

- `AGENTS.md`：交给 Codex 的自动配置规则。
- `config/setup.answers.example.json`：不含密钥的配置问卷示例。
- `scripts/Install-QQCodexAssistant.ps1`：安装、备份、配置和开机自启。
- `scripts/Verify-QQCodexAssistant.ps1`：不泄露密钥的本机验证。
- `skill/qq-codex-assistant/`：可安装的 Codex skill 与 Python responder。
- `tests/`：Python 回归测试。

完整人工步骤、字段解释和排错见 `skill/qq-codex-assistant/references/configuration.md`。

## 日常使用示例

- 普通对话：`@机器人 帮我解释一下什么是 OneBot。`
- 受信任务：`@机器人 检查某个项目的测试为什么失败，并给出修复。`
- 中断任务：`@机器人 /stop`
- 完成通知：由已安装的 Codex skill 在任务真正完成后自动发送。

## 官方依赖入口

- NapCat 官方仓库：<https://github.com/NapNeko/NapCatQQ>
- NapCat Releases：<https://github.com/NapNeko/NapCatQQ/releases>
- NapCat 文档：<https://napcat.napneko.icu/>
- OpenAI Codex：<https://developers.openai.com/codex/>

NapCat 与 QQ 的安装界面可能随版本更新。遇到界面差异时，以官方文档和本包的字段含义为准，不要从不明来源下载注入器或配置文件。
