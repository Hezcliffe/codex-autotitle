---
name: update-title
description: "总结当前会话并更新标题。Use when the user asks to summarize and rename the current chat, refresh its title, or 主动更新会话标题。"
---

在 Windows PowerShell 中运行下面的命令。把占位路径换成本技能 SKILL.md 所在目录的上两级目录下的 autotitle.py 绝对路径。使用当前 Codex 会话自带的 CODEX_THREAD_ID。除全局配置外，若缺少会话 ID，停止并说明。不要猜测 ID 或选择最近的聊天。

```powershell
python -I -B -X utf8 '<插件根目录>\autotitle.py' update
```

立即执行，成功后简短报告新标题。保留原有锁定状态。遇到 skipped 时说明已跳过及原因。无需在主会话中另行生成摘要。

若沙箱限制了 Codex 本地服务或状态目录，按正常的授权流程重试。只报告命令的实际结果。不要直接编辑 Codex 会话记录、数据库或配置。
