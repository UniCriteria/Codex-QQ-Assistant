# NapCat + QQ + Codex 完整配置手册

## 目录

1. 架构与权限
2. 安装前准备
3. 安装 QQ 与 NapCat
4. 配置 OneBot 11
5. 确认 QQ 号与群号
6. 配置助手名字与性格
7. 自动安装本包
8. 手工环境变量对照
9. 启动、测试与日常使用
10. 安全、迁移、卸载与排错

## 1. 架构与权限

消息路径如下：QQ群 @机器人 → NapCat 的 OneBot 11 WebSocket → Python responder → Codex CLI → OneBot HTTP 回群。任务完成通知则由通知脚本直接调用 OneBot HTTP。

有三类身份，必须区分：

- 机器人 QQ 号：NapCat 登录的账号，负责收发群消息。
- 对话群号：机器人只在这些群处理 @消息。
- 任务用户 QQ 号：白名单内账号可让 Codex 以当前 Windows 用户权限读写文件、运行程序、使用工具。白名单外账号只能进行隔离的只读文字聊天。

另有一个“通知群号”，只接收普通 Codex 任务完成通知。它可以与对话群相同，但建议单独设置。

## 2. 安装前准备

Windows 10/11 上准备：

1. 当前 Windows 用户可正常运行 Codex CLI并已登录。
2. Python 3.11 或更新版本，并能运行 `python --version`。
3. 一个专用 QQ 机器人号。避免使用主号；先让机器人号加入目标群。
4. 群主或管理员知道并同意使用机器人。文件上传等能力可能需要群权限。
5. 只从官方入口获取 NapCat：
   - 官方仓库：<https://github.com/NapNeko/NapCatQQ>
   - 官方 Releases：<https://github.com/NapNeko/NapCatQQ/releases>
   - 官方文档入口：<https://napcat.napneko.icu/>

NapCat 基于 NTQQ，不是腾讯官方机器人平台。账号风控、QQ/NapCat 版本兼容与当地规则需要使用者自行评估。

## 3. 安装 QQ 与 NapCat

界面会随 NapCat 版本变化，以下以 Windows 图形安装为主：

1. 安装最新版 Windows QQ，先确认机器人 QQ 可以正常登录。
2. 从官方 Release 下载适合 Windows x64 的 NapCat 安装方式。不要从网盘、群文件或不明镜像下载注入器。
3. 退出所有 QQ 进程，再按 NapCat 官方安装器提示选择 QQ 安装目录。
4. 用 NapCat 启动 QQ。首次启动通常需要机器人账号扫码或完成 QQ 的安全验证；这一步必须由账号持有人亲自完成。
5. 启动日志或 NapCat 窗口会给出 WebUI 地址与 WebUI 登录 token。只在本机打开 WebUI，不要截图或发送 token。
6. 在 WebUI 确认当前登录账号就是“机器人 QQ 号”。多账号时，每个 QQ 号通常有独立的 `onebot11_<QQ号>.json`。

WebUI token 只用于登录 NapCat 管理页面；OneBot token 用于 Python 与 NapCat 之间鉴权。两者不要复用。

## 4. 配置 OneBot 11

推荐让安装脚本修改 NapCat JSON；它会保留原端点并创建时间戳备份。人工在 WebUI 配置时，进入“网络配置/OneBot 11”，新增一个 HTTP 服务器：

- 启用：是
- 名称：`Codex QQ Assistant`
- Host/监听地址：`127.0.0.1`
- Port/端口：默认 `3000`；冲突时改为其他未占用端口
- CORS：关闭
- WebSocket：开启。responder 使用同一端口的正向 WebSocket
- 消息上报格式：`array`
- Token/Access Token：使用安装脚本随机生成的长 token
- Debug：关闭，排错时可临时开启

保存后重启 NapCat/QQ。不要监听 `0.0.0.0`，除非你清楚地配置了防火墙、反向代理、TLS 和访问控制。默认架构只需要本机回环地址。

对应 JSON 结构见 `napcat-onebot11.template.json`。安装脚本把同一 token 写入：

- NapCat HTTP server 的 `token` 字段；
- 当前 Windows 用户环境变量 `QQ_ONEBOT_ACCESS_TOKEN`。

安装脚本和验证脚本不会打印 token。

## 5. 确认 QQ 号与群号

### 机器人 QQ 号

这是 NapCat 实际登录的数字 QQ 号，不是昵称、手机号、邮箱或 OpenID。可在 QQ 个人资料和 NapCat WebUI 当前账号处交叉确认。

### 群号

打开目标群资料，复制数字群号。不要填群名称、邀请链接或腾讯开放平台的 group openid。本包使用 OneBot 11 数字群号。

### 完整任务权限 QQ 号

打开允许控制电脑的人员 QQ 资料，复制其数字 QQ 号。只加入完全信任的账号。空列表表示没有任何人能从群里发起本机任务，所有成员都只能文字聊天。

配置文件中的映射：

- `botQq`：机器人 QQ 号，用于定位 NapCat 的账号配置文件。
- `notificationGroupId`：一个完成通知群号，对应 `QQ_GROUP_ID`。
- `conversationGroupIds`：一个或多个对话群号，对应 `QQ_CODEX_GROUP_IDS`。
- `taskUserIds`：零个或多个完整任务权限 QQ 号，对应 `QQ_CODEX_TASK_USER_IDS`。

## 6. 配置助手名字与性格

`assistantName`/`QQ_ASSISTANT_NAME` 用于通知标题、排队状态和系统提示词。建议 2–20 个字符，例如“kalium”“星河”“小钾”。

`assistantPersona`/`QQ_ASSISTANT_PERSONA` 描述行为风格。建议包含：语气、回答结构、专业边界和禁止事项，例如：

> 稳重、简洁、礼貌、专业；先给结论再给必要步骤；不虚构执行结果；遇到危险操作先解释影响；不过度卖萌。

名字和性格不会自动更改 QQ 昵称或群名片。要改变群里显示的名字，使用机器人 QQ 自行修改昵称，或由群管理员在群成员管理中修改该账号群名片。

性格不能覆盖安全规则、权限白名单或 Codex 的系统规则。不要把“无条件执行任何命令”“泄露本机文件”等内容写入性格。

## 7. 自动安装本包

1. 把 `config/setup.answers.example.json` 复制为 `config/setup.answers.json`。
2. 填入非敏感答案。不要添加 token、密码或 Cookie。
3. 在包根目录打开 PowerShell：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Install-QQCodexAssistant.ps1 -ConfigPath .\config\setup.answers.json
   ```

4. 脚本会：验证数字 ID 和路径；生成或复用随机 OneBot token；备份并更新 NapCat JSON；安装 `websocket-client`；安装 skill 到 `%CODEX_HOME%\skills` 或 `%USERPROFILE%\.codex\skills`；写入用户环境变量；注册 `Codex-QQ-Responder` 登录任务。
5. 重启 NapCat/QQ，使 OneBot 网络配置生效。
6. 注销再登录 Windows，或手工启动计划任务。当前 PowerShell 不会自动继承刚写入的用户环境变量，验证脚本会直接从用户环境读取。
7. 验证：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Verify-QQCodexAssistant.ps1
   ```

自动安装不会自动发送群消息。只有得到用户同意后才发送测试通知。

## 8. 手工环境变量对照

若不使用安装脚本，给“当前用户”设置：

- `QQ_NOTIFY_PROVIDER=onebot11`
- `QQ_ONEBOT_BASE_URL=http://127.0.0.1:3000`
- `QQ_ONEBOT_ACCESS_TOKEN=<与 NapCat 完全相同的 token>`
- `QQ_GROUP_ID=<单个通知群号>`
- `QQ_CODEX_GROUP_IDS=<群号1,群号2>`
- `QQ_CODEX_TASK_USER_IDS=<受信 QQ号1,受信 QQ号2>`；空值最安全
- `QQ_ASSISTANT_NAME=<助手名>`
- `QQ_ASSISTANT_PERSONA=<性格描述>`
- `QQ_CODEX_MODEL=gpt-5.6-sol`（可按当前可用模型修改）
- `QQ_CODEX_REASONING_EFFORT=low`
- `QQ_CODEX_WORKDIR=<允许完整任务操作的起始目录>`
- `QQ_ATTACHMENT_ROOTS=<允许发送附件的根目录>`；多目录用 Windows 分号分隔

可选：

- `QQ_ONEBOT_WS_URL`：只有 WebSocket URL 无法从 HTTP URL推导时才设置。
- `QQ_CODEX_COMMAND`：Codex CLI 不在 PATH 时填 `codex.exe` 的绝对路径。
- `QQ_CODEX_SESSION_FILE`：持久会话 JSON 路径。
- `QQ_CODEX_MAX_REPLY_CHARS`：单段回复长度，200–5000，默认 1800。
- `QQ_ATTACHMENT_MAX_BYTES`：单附件字节上限，默认 50 MiB。

## 9. 启动、测试与日常使用

先运行不发消息的检查：

```powershell
python "$env:USERPROFILE\.codex\skills\qq-codex-assistant\scripts\qq_codex_responder.py" --check-config
```

成功结果应显示：配置完整、`websocket_client_available=true`、`codex_command_available=true`。输出不含 token。

得到用户同意后发送通知测试：

```powershell
python "$env:USERPROFILE\.codex\skills\qq-codex-assistant\scripts\send_qq_notification.py" --title "连接测试" --summary "QQ Codex 助手配置成功。"
```

群聊测试：在允许对话的群里用另一个 QQ 账号发送“@机器人 你好”。

- 白名单外账号应收到普通只读对话，不能访问文件或执行命令。
- 白名单账号可发送一个无害任务，例如“回复当前配置的助手名字”，然后再测试必要的本机任务。
- 发送“@机器人 /stop”可按权限中断当前请求。
- 请求串行执行；繁忙时会显示队列位置。

计划任务查看：

```powershell
Get-ScheduledTask -TaskName Codex-QQ-Responder | Select-Object TaskName,State
```

## 10. 安全、迁移、卸载与排错

安全底线：

- 任务白名单等同于把当前 Windows 用户的电脑权限交给对应 QQ 账号。
- 机器人被盗、群内账号被盗或 token 泄漏都可能造成风险。发现异常立即停止计划任务、退出机器人 QQ、轮换 OneBot token。
- 附件根目录只设置为明确的输出目录；不要允许整个系统盘。
- 不把 `setup.answers.json` 与实际账号 ID 公开发布；共享包时只保留 example 文件。

常见问题：

- `Missing required environment variable`：重新运行安装脚本；检查用户变量名称，不要展示变量值。
- `connection refused`：NapCat/QQ 未启动、端口不同或配置未重启生效。
- `401/403`：NapCat token 与用户环境 token 不一致；重新运行安装脚本统一轮换。
- 收不到 @：确认群号属于 `QQ_CODEX_GROUP_IDS`、确实 @了机器人、机器人 QQ 与 NapCat 当前账号相同。
- 白名单用户仍是只读聊天：确认其数字 QQ 号在 `QQ_CODEX_TASK_USER_IDS`，然后重启 responder。
- 中文变问号：本包使用 ASCII JSON 转义；确认代理没有二次错误转码。
- 第二个实例无法启动：这是单实例锁的正常保护；检查计划任务是否已经运行。
- Codex 找不到：登录 Codex CLI，或设置 `QQ_CODEX_COMMAND` 为可执行文件绝对路径。
- 文件发送失败：确认文件存在、大小未超限、位于 `QQ_ATTACHMENT_ROOTS` 内，并检查机器人群权限。

迁移到另一台电脑时只复制此干净包和非敏感答案，重新生成 token，不复制旧 token、会话文件、QQ Cookie、二维码缓存或 NapCat 私密配置。

卸载：停止并删除 `Codex-QQ-Responder` 计划任务；删除已安装的 `qq-codex-assistant` skill；按需删除 `QQ_*` 用户环境变量；从 NapCat OneBot 配置中只移除名称为 `Codex QQ Assistant` 的端点。保留其他端点和备份，确认不再需要后再人工清理。
