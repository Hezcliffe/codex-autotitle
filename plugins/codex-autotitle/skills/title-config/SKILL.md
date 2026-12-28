---
name: title-config
description: "调整或查看全局会话标题设置，包括更新轮数、语言、标题长度和全局开关。Configure AutoTitle."
---

在 Windows PowerShell 中运行下面的命令。把占位路径换成本技能 SKILL.md 所在目录的上两级目录下的 autotitle.py 绝对路径。使用当前 Codex 会话自带的 CODEX_THREAD_ID。除全局配置外，若缺少会话 ID，停止并说明。不要猜测 ID 或选择最近的聊天。

```powershell
python -I -B -X utf8 '<插件根目录>\autotitle.py' config
```

仅添加用户明确要求修改的参数。--interval 1 到 50，--max-length 6 到 80，--language 后接引号包围的语言名称，--enabled on 或 off。只接受合法数值和普通语言名称，禁止拼接未经核对的用户输入。无参数时只查看配置。

若沙箱限制了 Codex 本地服务或状态目录，按正常的授权流程重试。只报告命令的实际结果。不要直接编辑 Codex 会话记录、数据库或配置。
