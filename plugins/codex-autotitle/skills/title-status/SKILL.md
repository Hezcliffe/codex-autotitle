---
name: title-status
description: "查看当前会话的自动更新状态、锁定原因、剩余轮数和插件信任状态。Use to diagnose AutoTitle."
---

在 Windows PowerShell 中运行下面的命令。把占位路径换成本技能 SKILL.md 所在目录的上两级目录下的 autotitle.py 绝对路径。使用当前 Codex 会话自带的 CODEX_THREAD_ID。除全局配置外，若缺少会话 ID，停止并说明。不要猜测 ID 或选择最近的聊天。

```powershell
python -I -B -X utf8 '<插件根目录>\autotitle.py' status
```

再把末尾的 status 换成 doctor 执行一次。报告剩余轮数、锁定原因、全局开关、最近错误和钩子信任状态。untrusted 或 modified 时提示用户在 Codex 中审核该插件的 Stop 钩子。不要绕过信任确认。

若沙箱限制了 Codex 本地服务或状态目录，按正常的授权流程重试。只报告命令的实际结果。不要直接编辑 Codex 会话记录、数据库或配置。
