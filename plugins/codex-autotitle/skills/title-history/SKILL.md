---
name: title-history
description: "查看最近 5 条历史标题，或按用户指定的编号恢复。Use for title history and rollback."
---

在 Windows PowerShell 中运行下面的命令。把占位路径换成本技能 SKILL.md 所在目录的上两级目录下的 autotitle.py 绝对路径。使用当前 Codex 会话自带的 CODEX_THREAD_ID。除全局配置外，若缺少会话 ID，停止并说明。不要猜测 ID 或选择最近的聊天。

```powershell
python -I -B -X utf8 '<插件根目录>\autotitle.py' history
```

按返回顺序从 1 开始编号，展示时间和标题。如果用户明确指定要恢复的历史项，核对编号后将命令尾部的 history 换成 restore --index N 再执行。恢复会锁定标题。未指定恢复项只列出历史。

若沙箱限制了 Codex 本地服务或状态目录，按正常的授权流程重试。只报告命令的实际结果。不要直接编辑 Codex 会话记录、数据库或配置。
