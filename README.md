# Codex Project Session Monitor

在同一项目里开了多个 Codex 会话时，用中文进度表看每个会话在做什么，用 **V1.1 会话要点树** 查某个决定是怎么定下来的、哪些问题已解决、还需要你确认什么。

安装后，在目标项目中发送一句话就能生成首份报告。

```text
$project-session-monitor 回溯当前项目的历史会话，生成完整要点树并保存进度表。
```

下图使用模拟会话。展开“音画同步”可以追溯先前的阻塞原因。同一会话中的“默认画幅”仍在等待确认。生成的 HTML 可离线打开，支持搜索、按会话筛选和展开历史记录。

![视频工作台的会话要点树，包含已解决的音画同步问题、待确认的默认画幅和字幕换行决策](docs/session-tree.png)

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

通过 Git 安装过的用户可以在安装目录内用 `git pull --ff-only` 更新。升级后保留原报告和 `state.json`，首次生成完整树时补录历史。旧版四字段摘要仍可归档，未拆分的内容标为待补录。

## 在 Codex 中使用

| 想看什么 | 发送给 Codex 的请求 |
| --- | --- |
| 完整树 | `$project-session-monitor 查看上次归档的完整要点树。` |
| 增量树 | `$project-session-monitor 列出最近一次归档中发生变化的议题。` |
| 待办树 | `$project-session-monitor 列出所有未完成的议题，优先显示需要我决定的事项。` |
| 单会话树 | `$project-session-monitor 展开视频导出会话，按时间回顾画幅选择的历次决定。` |

也可以临时查询尚未归档的新进展，或者主动更新文件。

```text
$project-session-monitor 查看最近半小时发生的变化，不保存。
$project-session-monitor 汇总当前项目的新进展，更新要点树并保存进度表。
```

默认精确匹配会话工作目录。不同路径下的同名项目分开统计。想合并同仓库的 Git 工作树时，在请求里指定“包含关联工作树”。子会话的工作归入主会话。

常规汇总首次查看最近 24 小时，后续保留近期有活动的会话和未完成事项。已收录的旧议题仍可在完整树中查看。首次回溯可能需要处理较多记录，之后按新增证据更新。手动预览不改变归档时间。

同一议题可以保留需求、关键决策、成果、进行中的工作、阻塞、产物、待确认事项和后续待办。议题用稳定 ID 跟踪，改名时沿用原 ID。树上标记新增、更新、已解决、已变更和已取消。历史补录表示首次整理这段记录，不能据此判断工作在本轮完成。

## 每半小时定时汇总

安装后定时任务默认关闭。在支持本地定时任务的 Codex 环境中，可以把下面的路径换成目标项目，再发送创建请求。

```text
帮我创建一个独立的本地定时任务，每天 09:00 至 23:00 每半小时调用
$project-session-monitor 汇总 D:\work\demo 的会话进度。
使用 --scheduled --topics 排除汇总线程，归档进度表并更新会话要点树。
```

创建后核对执行时段、目标路径和报告目录权限。完整提示和参数见[定时调用](references/schedule.md)。仅安装或升级 Skill 不会创建、开启或修改定时任务。

## 输出与查询

每个项目有独立的报告目录。直接打开 `当前会话要点树.html` 浏览，用 `当前会话要点树.md` 阅读或复制文字。日期子目录保留每轮进度表，表中还会提示不同会话改过的同一文件。脚本维护 `topic_tree.json` 和 `state.json`，请勿单独移动或手工编辑其中一份。

以下 PowerShell 示例在目标项目中运行，沿用安装时的 `$skill`。查询上次归档不需要重新分析会话。

```powershell
$script = Join-Path $skill 'scripts\monitor.py'
python -B -X utf8 $script --tree all
python -B -X utf8 $script --tree changes
python -B -X utf8 $script --tree todo
python -B -X utf8 $script --tree session --session e2c91ab3
```

最后一条命令中的示例 ID 需替换为实际会话的完整 ID 或唯一后缀。还没有树时，先在 Codex 里生成一份。

脚本负责读取、分页、验证和归档。Codex 负责从会话中提炼议题并核对状态。单独运行 `monitor.py --topics` 只返回证据预览，`--backfill` 可纳入更早的会话。需要自行接入时，见[分页与议题格式](references/topic-tree.md)和[归档说明](references/report-template.md)。

## 报告与隐私

- 报告默认保存在用户主目录下的 `项目会话汇总/项目名-路径标识/日期/`。可通过 `PROJECT_SESSION_MONITOR_ROOT` 指定项目外的其他目录。[归档说明](references/report-template.md)列出了设置优先级、摘要格式和失败处理。
- 读取 `CODEX_HOME`（默认 `~/.codex`）下的本地会话、归档会话和标题索引。脚本不主动联网。预览中有经过规则脱敏的文本节选，会进入执行汇总的 Codex 上下文。脱敏可能遗漏敏感信息，请仅处理获准分析的记录。
- 归档包含经整理的要点、历史决定、时间、会话标识、轮次和必要的文件信息。HTML 内含可搜索的历史内容，折叠或筛选不会移除数据。请在分享前检查整份文件。
- 状态依据日志推断。静默超过 60 分钟的进行中会话会标为待确认。任务结束事件、命令退出码或共享目录里的 Git 改动不能单独证明交付完成。详见[状态判断](references/status-rules.md)。

## 验证

在仓库根目录运行以下命令，使用临时合成日志测试项目隔离、主子会话关联、长消息分页、历史补录、议题变更、隐私与异常恢复。工作树测试需要 Git。

```bash
python -B -X utf8 -m unittest discover -s tests -v
```
