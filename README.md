# Codex AutoTitle

让 Codex 的侧边栏标题跟上项目进度。默认每完成 5 轮对话检查一次，主题明显变化时才改名。可手动更新、锁定标题，或恢复最近 5 个旧标题。

例如，一个最初名为「帮我写个工具」的对话，可能先变成「天气数据统计工具」，在项目转入调试后变成「天气统计 · 修复跨月汇总」。

## 标题生成模型

从 v0.1.1 起，自动更新和手动调用 `$update-title` 都使用 **GPT-5.6-Luna**，推理强度为 **低**。插件在独立的 Codex 进程中传入 `--model gpt-5.6-luna --effort low`，主会话的模型和推理强度保持不变。

总结会消耗当前账号的模型额度。如果账号无法使用该模型或请求失败，插件会保留原标题，不会切换到全局默认模型重试。

## 安装

面向 Windows 和本地 Codex 桌面版。需要 Python 3.11 以上、可在终端运行的 `codex` 和已登录的模型服务。无第三方 Python 依赖。开发验证版本为 Codex CLI 0.180.0-alpha.5.1、Python 3.14 和 PowerShell 7。

1. 克隆仓库或解压源码，放在以后不会移动的目录。先检查 `plugins/codex-autotitle/hooks/hooks.json` 及它启动的 Python 文件。
2. 在仓库根目录的 PowerShell 中执行 `.\install.ps1`。脚本注册本地插件市场、安装并逐文件校验插件。市场引用当前目录。
3. 运行 `codex`，输入 `/hooks`，找到 `codex-autotitle@autotitle-local` 的 **Stop** 钩子。确认命令与仓库一致后选择信任。更新后若状态为 `modified`，请重新审核。无需放宽整个系统的脚本策略。
4. 重新打开 Codex，运行下面的诊断命令。预期 `enabled` 和 `async` 均为 `true`，且 `trustStatus` 为 `trusted` 或 `managed`。

```powershell
python -I -B -X utf8 .\plugins\codex-autotitle\autotitle.py doctor
```

若本机策略禁止运行 PowerShell 脚本，可在仓库根目录直接运行 Codex 官方命令，然后执行第 3、4 步。

```powershell
codex plugin marketplace add .
codex plugin add codex-autotitle@autotitle-local
```

## 使用

在目标会话里输入自然语言，或者从技能选择器调用。不同版本可能显示带插件前缀的名称，例如 `$codex-autotitle:update-title`。

| 技能 | 可以这样说 |
| --- | --- |
| `$update-title` | 总结当前会话并更新标题 |
| `$title-lock` | 锁定当前标题 |
| `$title-unlock` | 恢复这个会话的自动改名 |
| `$title-history` | 查看历史标题，或恢复第 2 条标题 |
| `$title-config` | 把更新间隔设为 8 轮，标题最多 30 个字 |
| `$title-status` | 查看自动改名状态和剩余轮数 |

手动更新会立即请求一次总结，重置计数并保留已有锁定状态。恢复标题会自动锁定。可以随时解锁。手动操作的请求和简短回复会出现在当前会话中。

全局默认值为每 5 轮检查一次、简体中文、最多 25 个字符。可在仓库根目录调整。使用 `--enabled off` 暂停全部自动改名，手动技能仍可用。

```powershell
python -I -B -X utf8 .\plugins\codex-autotitle\autotitle.py config --interval 5 --language 简体中文 --max-length 25 --enabled on
```

间隔范围为 1 至 50 轮，标题长度范围为 6 至 80 个字符。修改间隔时保留现有计数。历史容量固定为 5 条，每次真实改名后保存上一条非空标题，最新在前，时间为 UTC。

## 工作方式

- 异步 Stop 钩子按会话编号和回合编号计数，缓存最近 100 个编号去重。工具调用和进度消息不单独计数。历史会话从插件首次收到的新回合开始计数，无批量回填。
- 仅处理能够识别来源的用户会话。跳过子代理、临时执行、自动化和来源不明的记录。旧会话首次接管时，已有标题若无法匹配开场提问则暂停，使用解锁技能可以明确接管。
- 到达间隔后，从该会话的本地记录筛选最近一组用户消息和最终答复，每段最多 700 字符。用上一份滚动摘要和这些文本生成新摘要及候选标题。默认每次只传最近 5 轮，调整间隔也会改变这个窗口。
- 总结通过 `codex exec --ephemeral` 运行，沿用现有 Codex 服务和登录方式。任务禁用 Hooks、插件、记忆、子代理、搜索和常用 shell 工具，使用只读模式及临时工作目录。父会话不会收到后台摘要或额外的模型对话。
- 通过本地 `codex app-server --stdio` 的 `thread/read` 和 `thread/name/set` 读取和改名。提交前重新检查标题，如发现与基准不符则保留现有标题并锁定。无需直接改写 Codex 数据库。
- 总结失败时保留原标题，下个周期再试。检查 `$title-status` 和本地诊断日志。异步任务若被客户端中断，该回合可能漏计。

## 隐私与限制

数据位于 `$CODEX_HOME/autotitle/`，未设置 CODEX_HOME 时默认为 `~/.codex/autotitle/`。配置、会话状态及历史均为本地明文文件。请勿上传本目录。

| 文件 | 内容 |
| --- | --- |
| `config.json` | 全局偏好 |
| `threads/<id>.json` | 计数、回合编号、标题指纹、滚动摘要、锁定状态和旧标题 |
| `diagnostics.log` | 最近 100 条后台错误的时间及错误代码 |

插件不会另存完整聊天记录。会尝试遮盖常见令牌、密码、邮箱及代码围栏内容。过滤无法识别所有秘密，摘要和标题也可能包含敏感信息。处理机密项目时请事先停用自动更新。临时任务仍受现有模型提供商的隐私策略和 Codex 日志设置影响。只读模式不保证所有本机工具完全不可用。

Codex 的接口没有提供标题作者，也没有原子条件改名操作。首句匹配和标题指纹只能降低覆盖风险，特别重要的标题请显式锁定。外部改名检测在下次检查时发生。标题已保存后，其他桌面窗口可能仍显示缓存，需要切换会话或重启才能刷新。客户端可能显示钩子运行记录。

## 卸载与开发

执行 `.\uninstall.ps1` 以注销此插件和它的专用本地市场。设置和历史保留，可在确认不再需要后自行移除上述数据目录。已修改的会话标题保持现状。

单元测试只使用虚构对话。可选集成测试需要 Codex CLI 和 PowerShell 7，使用临时 CODEX_HOME、真实本地 app-server 和模拟的总结结果，不调用在线模型。

```powershell
python -B -X utf8 -m unittest discover -s tests -v
$env:TEST_CODEX = '1'
python -B -X utf8 -m unittest discover -s tests -v
```

提交前请检查 `git status`，避免包含运行数据和凭据。仓库内的 GitHub Actions 工作流在 Windows 上运行默认测试。发布新版本时请同步更新插件清单和客户端标识版本。
