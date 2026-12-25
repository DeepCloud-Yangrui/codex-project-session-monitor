"""Preview project-scoped evidence. Archive only summaries reviewed for one exact preview."""
import argparse
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

from collect_sessions import canonical, collect, roots_for
import coordination_cli
from privacy import redact
from report_state import load_state, report_dir, save
from session_state import analyze, digest, local
from topic_evidence import paginate, prepare
from topic_tree import load_tree, view


def default_root():
    if os.environ.get("PROJECT_SESSION_MONITOR_ROOT"):
        return Path(os.environ["PROJECT_SESSION_MONITOR_ROOT"]).expanduser()
    config = Path(__file__).resolve().parents[1] / "local.json"
    if config.is_file():
        root = Path(json.loads(config.read_text(encoding="utf-8-sig"))["report_root"]).expanduser()
        if not root.is_absolute():
            raise ValueError("请为 report_root 设置绝对路径")
        return root
    return Path.home() / "项目会话汇总"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, help="目标项目根目录。手动调用默认当前目录")
    parser.add_argument("--codex-home", type=Path, default=Path(os.getenv("CODEX_HOME") or Path.home()/".codex"))
    parser.add_argument("--root", type=Path, help="报告与增量记录的根目录")
    parser.add_argument("--scheduled", action="store_true", help="定时任务专用，排除当前会话")
    parser.add_argument("--include-worktrees", action="store_true", help="包含经 Git 核对的关联工作树")
    parser.add_argument("--stale-minutes", type=int, default=60)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--hours", type=float, help="查看最近 N 小时，不改常规汇总时间")
    group.add_argument("--all", action="store_true", help="预览全部历史")
    parser.add_argument("--save", metavar="SNAPSHOT", help="校验预览版本，读取 stdin 的 JSON 摘要并归档")
    parser.add_argument("--topics", action="store_true", help="按轮次读取议题证据，保存时同步要点树")
    parser.add_argument("--backfill", action="store_true", help="纳入全部可读历史会话，补录尚未整理的议题")
    parser.add_argument("--page", type=int, default=1, help="读取第几页议题证据")
    parser.add_argument("--snapshot", help="续读分页时指定首屏版本")
    parser.add_argument("--tree", choices=("all", "changes", "todo", "session"), help="只读查询上一次归档的要点树")
    parser.add_argument("--session", help="按完整会话 ID 或唯一后缀筛选已归档的树")
    coordination_cli.add_options(parser)
    args = parser.parse_args()
    args.topics = args.topics or args.backfill
    collab = args.review or args.apply_review or args.overview or args.risk
    if (args.status and not args.risk) or (args.full_review and not args.review):
        parser.error("--status 配合 --risk 使用，--full-review 配合 --review 使用")
    if collab and (args.tree or args.session or args.topics or args.save or args.hours is not None
                   or args.all or (not args.review and (args.page != 1 or args.snapshot))):
        parser.error("跨会话查询和更新请与日志采集分开执行")
    if args.tree and (args.save or args.snapshot or args.topics or args.all or args.hours is not None or args.page != 1):
        parser.error("--tree 只读已归档数据，请单独使用")
    if (args.tree == "session" and not args.session) or (args.session and not args.tree):
        parser.error("请使用 --tree session --session 会话ID")
    if args.backfill and (args.all or args.hours is not None):
        parser.error("--backfill 不能与只读时间范围混用")
    if args.page < 1 or (args.page > 1 and not args.snapshot) or (args.snapshot and (args.save or not (args.topics or args.review))):
        parser.error("请用 --topics --page N --snapshot 首屏版本 续读")
    if args.scheduled and not args.project:
        parser.error("定时运行必须指定 --project")
    if args.stale_minutes < 1 or (args.hours is not None and not 0 < args.hours <= 876000):
        parser.error("请设置有效的时间窗口")
    if args.save and (args.all or args.hours is not None):
        parser.error("历史查询仅支持预览")
    project = (args.project or Path.cwd()).expanduser().resolve(strict=True)
    if not project.is_dir():
        parser.error("请指定项目文件夹")
    directory = report_dir((args.root or default_root()).resolve(), canonical(project), args.include_worktrees)
    previous = {} if args.hours is not None or args.all else load_state(directory)
    tree = load_tree(directory, previous) if previous or args.tree else {}
    if collab:
        if args.apply_review or args.status:
            if any(directory.is_relative_to(Path(root)) for root in roots_for(project, args.include_worktrees)):
                parser.error("请将 --root 设置在被汇总的项目之外")
        print(json.dumps(coordination_cli.handle(directory, args, previous, tree), ensure_ascii=False, indent=2))
        return 0
    if args.tree:
        if not tree:
            parser.error("尚未生成要点树，请先用 --topics 归档")
        print(json.dumps(view(tree, args.tree, args.session), ensure_ascii=False, indent=2))
        return 0
    roots = roots_for(project, args.include_worktrees)
    if any(directory.is_relative_to(Path(root)) for root in roots):
        parser.error("请将 --root 设置在被汇总的项目之外")
    now = time.time()
    version = args.save or args.snapshot
    until = float(version.split("_", 1)[0]) if version else now
    if not math.isfinite(until) or not previous.get("until", 0) < until <= now:
        parser.error("预览已失效或系统时间异常，请重新采集")
    current = os.getenv("CODEX_THREAD_ID")
    groups, warnings = collect(args.codex_home.expanduser(), roots, until, args.scheduled, current)
    rows, conflicts, since = analyze(groups, previous, until, args.stale_minutes, args.hours,
                                     args.all, args.backfill, tree)
    evidence = prepare(rows, groups, tree, since, args.hours) if args.topics else None
    if previous:
        missing = set(previous["sessions"]) - groups.keys()
        if missing:
            warnings["missing_previous_sessions"] = len(missing)
    blocking = {k:v for k,v in warnings.items() if k != "orphan_children"}
    token = str(until) + "_" + digest([str(directory), previous, rows, conflicts, warnings, since,
                                       args.topics, args.backfill, args.all, args.hours])
    if args.snapshot and args.snapshot != token:
        parser.error("分页预览已失效，请重新采集")
    if args.save:
        if blocking or token != args.save:
            parser.error("采集不完整或记录已变化，未归档。请重新预览并核对警告")
        summaries = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        files = save(directory, previous, str(project), rows, conflicts, since, until, summaries,
                     args.include_worktrees, tree, evidence, warnings)
        output = dict(**files, sessions=len(rows), changed=sum(r["changed"] for r in rows), warnings=warnings)
    else:
        for row in rows:
            del row["digest"]
        output = dict(project=redact(str(project)), since=local(since), until=local(until),
                      snapshot=None if args.all or args.hours is not None or blocking else token,
                      warnings=warnings, conflicts=conflicts, total=len(rows),
                      changed=sum(r["changed"] for r in rows))
        if args.topics:
            pages = paginate(rows, evidence)
            if args.page > len(pages):
                parser.error("页码超出范围")
            output.update(page=args.page, pages=len(pages), page_snapshot=token,
                          untrusted_records=pages[args.page - 1])
        else:
            output["untrusted_sessions"] = rows
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 2 if blocking else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as err:
        sys.exit("汇总未完成，请检查配置与记录。 " + redact(str(err)))
