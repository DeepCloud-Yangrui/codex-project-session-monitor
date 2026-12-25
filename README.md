# Codex Project Session Monitor

把同一项目下的多个 Codex 会话整理成一份中文进度表。你可以临时查看哪些任务在推进、哪些需要你决定，也可以让 Codex 每半小时保存一次报告。

| 会话 | 任务 | 状态 | 最近进展 | 下一步 | 最近活动 |
| --- | --- | --- | --- | --- | --- |
| 会话 · 91ad23ef | 修复登录重定向 | 等待验证 | 已处理空回调地址 | 复测过期链接 | 14:20 |
| 会话 · f28c001d | 调整导出格式 | 等待用户 | 已对照两种字段顺序 | 确定是否保留旧列名 | 14:18 |
| 会话 · 387f0d9c | 修复分页 | 已完成 | 边界用例全部通过 | 无 | 14:06 |

上表使用模拟数据。报告还会单列本轮变化，并提示哪些会话在本轮改过同一个文件。

## 安装

需要能读取本机 Codex 会话记录的环境和 Python 3.10 以上。脚本只使用标准库。以下命令把仓库放到当前用户的 Skill 目录，并保留调用名 `project-session-monitor`。

**Windows PowerShell**

```powershell
$skill = Join-Path $HOME '.agents\skills\project-session-monitor'
git clone https://github.com/DeepCloud-Yangrui/codex-project-session-monitor.git $skill
python -B -X utf8 "$skill\scripts\monitor.py" --help
```

**macOS / Linux**

```bash
skill="$HOME/.agents/skills/project-session-monitor"
git clone https://github.com/DeepCloud-Yangrui/codex-project-session-monitor.git "$skill"
python3 -B "$skill/scripts/monitor.py" --help
```

如果已安装，可在目录内用 `git pull --ff-only` 更新。回到目标项目，打开新的 Codex 会话，输入下面任意一句。

## 手动查询

```text
$project-session-monitor 查看当前项目各会话的进度，标出需要我处理的事项。
$project-session-monitor 只看最近两小时受阻和等待我确认的会话。
$project-session-monitor 汇总本项目，保存 Markdown 报告。
```

默认精确匹配会话工作目录。不同路径下的同名项目分开统计。想合并同仓库的 Git 工作树时，在请求里指定“包含关联工作树”。子会话的工作归入主会话。

首次汇总查看最近 24 小时。之后对照上次成功归档，保留近期有活动的会话和此前仍未完成的事项。单纯查询不会改变下次归档的比较起点。

## 每半小时定时汇总

安装后定时任务默认关闭。在支持本地定时任务的 Codex 环境中，可以把下面的路径换成目标项目，再发送创建请求。

```text
帮我创建一个独立的本地定时任务，每天 09:00 至 23:00 每半小时调用
$project-session-monitor 汇总 D:\work\demo 的会话进度并保存 Markdown。
使用 --scheduled 排除汇总线程，报告本轮变化和需要我处理的事项。
```

创建后核对执行时段、目标路径和报告目录权限。完整提示和参数见[定时调用](references/schedule.md)。脚本负责整理本地证据，Codex 负责判断状态和撰写摘要。单独运行 `monitor.py` 会得到 JSON 预览。

## 报告与隐私

- 报告默认保存在用户主目录下的 `项目会话汇总/项目名-路径标识/日期/`。可通过 `PROJECT_SESSION_MONITOR_ROOT` 指定项目外的其他目录。[归档说明](references/report-template.md)列出了设置优先级、摘要格式和失败处理。
- 读取 `CODEX_HOME`（默认 `~/.codex`）下的本地会话、归档会话和标题索引。脚本不主动联网。预览中有经过规则脱敏的文本节选，会进入执行汇总的 Codex 上下文。脱敏可能遗漏敏感信息，请仅处理获准分析的记录。
- 每轮报告只保存经整理的任务、进度和必要的项目与文件信息。状态文件 `state.json` 包含线程标识、摘要和上次成功归档时间。请将它们留在可信目录。
- 状态依据日志推断。静默超过 60 分钟的进行中会话会标为待确认。任务结束事件、命令退出码或共享目录里的 Git 改动不能单独证明交付完成。详见[状态判断](references/status-rules.md)。

## 验证

在仓库根目录运行以下命令，使用临时合成日志测试项目隔离、主子会话关联、跨日续聊、增量归档、隐私和异常恢复。工作树测试需要 Git。

```bash
python -B -X utf8 -m unittest discover -s tests -v
```
