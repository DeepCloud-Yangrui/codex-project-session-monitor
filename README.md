# Codex Project Session Monitor

同一个项目开了多个 Codex 会话，谁在等谁？哪些工作可能做了两遍？**V1.2 项目总览**把会话进度、要点树、关联关系图、风险清单和历史变化放在一个离线 HTML 文件里。

安装后，在目标项目中发送一句话就能生成首份报告。

```text
$project-session-monitor 回溯当前项目的历史会话，生成并保存完整项目总览、要点树和进度表。
```

下面是五个模拟会话。渲染引擎在等默认画幅的决定，视频导出和成片验收都受影响。点击连线查看两端依据，点击会话查看相关议题，再展开完整要点树。图里可以筛选、拖动、缩放、复位和全屏浏览。

![模拟项目的关系图显示渲染、导出与验收的等待链，以及导出面板的冲突和重复工作](docs/relationships.png)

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

通过 Git 安装过的用户可以在安装目录内用 `git pull --ff-only` 更新。保留原报告目录和状态文件。已有 V1.1 完整要点树时，可直接分析已存议题，省去重新读取日志的时间。旧版四字段摘要仍可归档，未拆分的内容标为待补录。

```text
$project-session-monitor 用上次归档的要点树全量核对跨会话关联，生成并保存项目总览。
```

## 在 Codex 中使用

| 想看什么 | 发送给 Codex 的请求 |
| --- | --- |
| 优先事项 | `$project-session-monitor 查看当前项目最值得先处理的三件事，说明分别影响谁。` |
| 依赖关系 | `$project-session-monitor 哪些会话在等视频导出？有没有循环等待？` |
| 重复工作 | `$project-session-monitor 核对导出面板和前端组件是否重复实现了预设选择器。` |
| 决策冲突 | `$project-session-monitor 解释 C-001 的两端依据，分别给出一条能复制的协调提示词。` |
| 记录结果 | `$project-session-monitor 把 C-001 标为非冲突，两个画幅分别用于网页端和移动端。` |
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

## 如何判断风险

先按功能模块对照各会话的目标、分工和交付物。名称相近、文件相同只提供线索。Codex 核对两个会话的有效决定、时间和适用范围，区分互补分工、部分重复和高度重叠。

| 编号示例 | 核对内容 |
| --- | --- |
| C-001 | 同一范围内不能同时生效的决定，例如接口定义、依赖版本、业务规则或用户要求 |
| R-001 | 两个会话对同一交付物做了哪些重复工作 |
| D-001 | 下游正在等待哪个文件、接口、决定或验证结果。箭头从上游指向下游 |
| F-001 | 同一工作区中可识别的文件交叉修改，需进一步确认有没有覆盖 |

**P0** 优先处理已确认的循环等待和影响至少两个下游会话的阻塞。**P1** 包括其余已确认的阻塞、冲突和高度重叠。**P2** 包括部分重叠、交叉修改和待核实项。待复核的关系暂不计入阻塞链。

已解决、已忽略、非冲突和已接受风险的记录可在风险清单中回看。出现新的相关证据时可沿用原编号重新提醒。更新处理结果只改本地报告，不推进会话采集时间。协调提示词供手动复制，Skill 不会发往其他会话。

## 回看单个会话

![视频工作台的会话要点树，包含已解决的音画同步问题、待确认的默认画幅和字幕换行决策](docs/session-tree.png)

同一议题可以保留需求、关键决策、成果、进行中的工作、阻塞、产物、待确认事项和后续待办。议题用稳定 ID 跟踪，改名时沿用原 ID。树上标记新增、更新、已解决、已变更和已取消。历史补录表示首次整理这段记录，不能据此判断工作在本轮完成。

## 每半小时定时汇总

安装后定时任务默认关闭。在支持本地定时任务的 Codex 环境中，可以把下面的路径换成目标项目，再发送创建请求。

```text
帮我创建一个独立的本地定时任务，每天 09:00 至 23:00 每半小时调用
$project-session-monitor 汇总 D:\work\demo 的会话进度。
使用 --scheduled --topics 排除汇总线程，归档进度表和要点树后增量核对关联，更新项目总览。
```

创建后核对执行时段、目标路径和报告目录权限。完整提示和参数见[定时调用](references/schedule.md)。仅安装或升级 Skill 不会创建、开启或修改定时任务。

## 输出与查询

每个项目有独立的报告目录。优先打开 **`项目总览.html`**。按模块展开议题，或从关系图跳转至单个会话。需要纯文字时，查看 `跨会话关联报告.md` 和 `风险清单.md`。独立的 `当前会话要点树.html`、`当前会话要点树.md` 和日期子目录下的历次进度表仍然保留。

脚本用 `relationships.json`、`risks.json` 和 `risk_history.json` 保存关系、风险及处理历史。它们与 `topic_tree.json` 和 `state.json` 联合校验，备份时请保留整个目录。

以下 PowerShell 示例在目标项目中运行，沿用安装时的 `$skill`。查询上次归档不需要重新分析会话。

```powershell
$script = Join-Path $skill 'scripts\monitor.py'
python -B -X utf8 $script --overview
python -B -X utf8 $script --risk C-001
python -B -X utf8 $script --tree all
python -B -X utf8 $script --tree changes
python -B -X utf8 $script --tree todo
python -B -X utf8 $script --tree session --session e2c91ab3
```

将 `C-001` 换成报告中的风险编号，最后一条命令使用实际会话的完整 ID 或唯一后缀。还没有树时，先在 Codex 里生成一份。

脚本负责读取、分页、验证和归档。Codex 负责提炼议题和判断语义。单独运行 `monitor.py --topics` 只返回证据预览，`--backfill` 可纳入更早的会话。保存要点树后，用 `--review` 增量读取线索，或加 `--full-review` 全量读取，经核对后用 `--apply-review` 保存。详见[跨会话核对与风险操作](references/coordination.md)、[分页与议题格式](references/topic-tree.md)和[归档说明](references/report-template.md)。

## 报告与隐私

- 报告默认保存在用户主目录下的 `项目会话汇总/项目名-路径标识/`。可通过 `PROJECT_SESSION_MONITOR_ROOT` 指定项目外的其他目录。[归档说明](references/report-template.md)列出了设置优先级、摘要格式和失败处理。
- 读取 `CODEX_HOME`（默认 `~/.codex`）下的本地会话、归档会话和标题索引。脚本不主动联网。预览中有经过规则脱敏的文本节选，会进入执行汇总的 Codex 上下文。脱敏可能遗漏敏感信息，请仅处理获准分析的记录。
- 归档包含经整理的要点、历史决定、时间、会话标识、轮次和必要的文件信息。HTML 内含可搜索的历史内容，折叠或筛选不会移除数据。请在分享前检查整份文件。
- 状态依据日志推断。静默超过 60 分钟的进行中会话会标为待确认。任务结束事件、命令退出码或共享目录里的 Git 改动不能单独证明交付完成。详见[状态判断](references/status-rules.md)。

## 验证

在仓库根目录运行以下命令，使用临时合成日志测试项目隔离、主子会话关联、长消息分页、历史补录、依赖环、风险重开、兼容升级、隐私与异常恢复。工作树测试需要 Git。

```bash
python -B -X utf8 -m unittest discover -s tests -v
```
