# QQ Codex 助手配置包

当用户要求安装、配置或迁移本目录中的 QQ Codex 助手时：

1. 完整阅读 `README.md`、`skill/qq-codex-assistant/SKILL.md` 和 `skill/qq-codex-assistant/references/configuration.md`。
2. 识别 Windows、macOS 或 Linux，并检查 Python 3.11+、Codex CLI、QQ/NapCat 与对应服务管理器。只报告非敏感状态；不得读取或展示 token、Cookie、密码或私密账号内容。
3. 若 `config/setup.answers.json` 不存在：Windows 从 `config/setup.answers.example.json` 复制，macOS/Linux 从 `config/setup.answers.unix.example.json` 复制。缺失时只询问机器人 QQ 号、通知群号、允许对话的群号、拥有完整任务权限的 QQ 号、助手名字/性格、NapCat 配置目录。解释任务白名单具有当前操作系统用户的完整权限。
4. 未经用户明确要求，不下载未知镜像、不关闭安全软件、不把 OneBot 监听到公网，也不发送测试群消息。
5. Windows 执行 `scripts/Install-QQCodexAssistant.ps1`；macOS/Linux 执行 `scripts/Install-QQCodexAssistant.sh --config <absolute-path>`。安装器会生成随机 OneBot token；不得把 token 写入问答文件、聊天或报告。
6. macOS/Linux 的敏感环境保存于用户配置目录下权限为 `0600` 的 `environment.json`；不得复制、展示或提交该文件。Windows 使用当前用户环境变量。
7. 提醒用户重启 NapCat/QQ，然后执行对应的 `Verify-QQCodexAssistant.ps1` 或 `Verify-QQCodexAssistant.sh`。只有所有必要检查通过才宣称配置完成。
8. 最终输出完整步骤和非敏感配置摘要：NapCat 安装/登录、OneBot HTTP+WebSocket、各类群号与 QQ 号含义、助手名称/性格、自启动服务、测试、权限与排错。不得输出 token 值。

保持可回滚：修改 NapCat JSON 前保留时间戳备份；覆盖已安装 skill 前保留备份。禁止删除用户原有 NapCat 网络端点。
