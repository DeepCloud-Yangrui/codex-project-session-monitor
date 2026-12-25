"""Review and manual risk actions have a separate version from transcript ingestion."""

import json
import sys
import time

from coordination import STATUSES, apply_review, change_status, load_db
from overview import exports, overview, paths
from relations import review_records
from report_state import load_state, publish
from session_state import digest, local
from topic_tree import load_tree


def add_options(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--review", action="store_true", help="生成跨会话核对清单")
    group.add_argument("--apply-review", metavar="VERSION", help="按核对版本写入 stdin 中的关系与风险")
    group.add_argument("--overview", action="store_true", help="只读查询项目总览")
    group.add_argument("--risk", metavar="ID", help="查询风险，或配合 --status 更新处理结果")
    parser.add_argument("--status", choices=sorted(STATUSES), help="风险状态，处理说明从 stdin 读取")
    parser.add_argument("--full-review", action="store_true", help="核对全部议题，配合 --review 使用")


def records_page(tree, db, args, version):
    if (
        args.page < 1
        or (args.page > 1 and not args.snapshot)
        or (args.snapshot and args.snapshot != version)
    ):
        raise ValueError("请使用有效的核对版本和页码")
    pages, size = [[]], 0
    for record in review_records(tree, db, args.full_review):
        length = len(json.dumps(record, ensure_ascii=False))
        if size and size + length > 10000:
            pages.append([])
            size = 0
        pages[-1].append(record)
        size += length
    if args.page > len(pages):
        raise ValueError("核对页码超出范围")
    return dict(
        version=version,
        page=args.page,
        pages=len(pages),
        incomplete_sessions=sum(bool(s.get("pending")) for s in tree["sessions"].values()),
        untrusted_records=pages[args.page - 1],
    )


def handle(directory, args, state, tree):
    if not tree:
        raise ValueError("请先生成会话要点树")
    db = load_db(directory, state)
    version = digest([str(directory), state, db])
    if args.review:
        return records_page(tree, db, args, version)
    if args.overview or (args.risk and not args.status):
        data = overview(tree, db)
        if args.risk:
            if args.risk not in db["risks"]:
                raise ValueError("未知风险编号")
            return next(card for card in data["risks"] if card["id"] == args.risk)
        return data
    if args.apply_review and args.apply_review != version:
        raise ValueError("核对版本已变化，请重新运行 --review")
    raw = sys.stdin.buffer.read().decode("utf-8-sig")
    now = local(time.time())
    if args.apply_review:
        apply_review(db, tree, json.loads(raw), now)
    else:
        change_status(db, args.risk, args.status, raw, now, user=True)
    new_state = state.copy()
    files = exports(directory, tree, new_state, db)
    files[directory / "state.json"] = json.dumps(new_state, ensure_ascii=False, indent=2)
    lock = directory / ".writing"
    lock.mkdir()
    try:
        current = load_state(directory)
        if (
            current != state
            or load_tree(directory, current) != tree
            or digest([str(directory), current, load_db(directory, current)]) != version
        ):
            raise ValueError("归档已变化，请重新核对")
        publish(directory, files)
    finally:
        lock.rmdir()
    result = overview(tree, db)
    return dict(
        **paths(directory),
        links=len(result["links"]),
        cycles=len(result["cycles"]),
        active=[r["id"] for r in result["risks"] if r["active"]],
        pending=result["pending"],
    )
