"""Persistent topic identities, reviewed point updates and query views."""
import copy
import json
import re
from pathlib import Path

from privacy import clean
from session_state import STATES, digest, local

TREE = "topic_tree.json"
MARKDOWN = "当前会话要点树.md"
HTML = "当前会话要点树.html"
POINTS = ("核心需求", "关键决策", "已完成", "进行中", "问题与阻塞", "交付产物", "待用户确认", "后续待办")
TERMINAL = ("已完成", "已取消")
OPEN_FIELDS = ("进行中", "问题与阻塞", "待用户确认", "后续待办")


def load_tree(directory, state):
    path = directory / TREE
    if not path.exists() and "topic_digest" not in state:
        return {}
    if not path.exists() or "topic_digest" not in state:
        raise ValueError("要点树与状态文件缺失或不配套，请检查上一次归档")
    obj = json.loads(path.read_text(encoding="utf-8"))
    if (digest(obj) != state["topic_digest"] or obj.get("version") != 1
            or obj.get("until") != state.get("until") or not isinstance(obj.get("sessions"), dict)):
        raise ValueError("要点树版本或内容与归档不符，保留原文件")
    return obj


def plain(value, limit=240):
    if not isinstance(value, str):
        raise ValueError("议题内容须为单行文字")
    value = clean(value)
    if not value or len(value) > limit:
        raise ValueError(f"议题内容应为 1 到 {limit} 个字符")
    return value


def classify(old, new):
    if new["status"] == "已取消":
        return "已取消"
    if not old:
        return "新增"
    was_blocked = old["status"] in ("受阻", "等待用户") or "问题与阻塞" in old["points"]
    if was_blocked and new["status"] not in ("受阻", "等待用户") and "问题与阻塞" not in new["points"]:
        return "已解决"
    if old["points"].get("关键决策") and old["points"].get("关键决策") != new["points"].get("关键决策"):
        return "已变更"
    return "更新"


def patch_topic(topics, patch, evidence, last):
    if not isinstance(patch, dict) or set(patch) - {"id", "title", "status", "points", "ref"}:
        raise ValueError("无效的议题字段")
    key = patch.get("id")
    if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", key) or clean(key) != key:
        raise ValueError("议题 id 以小写字母开头，仅用小写字母、数字或短横线，最多 40 位")
    old = topics.get(key, {})
    status = patch.get("status", old.get("status"))
    if status not in (*STATES, "已取消"):
        raise ValueError("议题状态无效")
    title = plain(patch.get("title", old.get("title")), 64)
    if any(t["title"] == title for k, t in topics.items() if k != key):
        raise ValueError("同一会话中已有这个议题名称，请沿用其 id 或补充区分信息")
    fields = patch.get("points", {})
    if not isinstance(fields, dict) or set(fields) - set(POINTS):
        raise ValueError("请使用约定的八种要点类型")
    points = old.get("points", {}).copy()
    for name, value in fields.items():
        if value is None:
            points.pop(name, None)
        else:
            points[name] = plain(value)
    if status in TERMINAL:
        for name in OPEN_FIELDS:
            points.pop(name, None)
    else:
        if status != "等待用户" and old.get("status") == "等待用户" and "待用户确认" not in fields:
            points.pop("待用户确认", None)
        if status != "受阻" and old.get("status") == "受阻" and "问题与阻塞" not in fields:
            points.pop("问题与阻塞", None)
    if not points:
        raise ValueError("议题至少需要一条有效要点")
    ref = patch.get("ref")
    chunks = evidence["chunks"]
    if type(ref) is int and 1 <= ref <= len(chunks):
        source = {k: chunks[ref - 1][k] for k in ("at", "thread", "turn")}
    elif old and ref is None and not chunks and status == "状态待确认" and not fields and title == old["title"]:
        source = old["source"]
    else:
        raise ValueError("议题 ref 必须对应当前会话预览中提供的证据编号")
    if key in last and ref is not None and last[key] >= ref:
        raise ValueError("同一议题的多次修改请按不同 ref 的时间顺序提交")
    if ref is not None:
        last[key] = ref
    fields_now = {"title": title, "status": status, "points": points}
    if all(old.get(k) == v for k, v in fields_now.items()):
        return
    change = classify(old, fields_now)
    history = old.get("history", [])
    if old:
        history.append({k: old[k] for k in ("title", "status", "points", "source")})
    topics[key] = {**fields_now, "source": source, "change": change, "history": history}


def summary_branch(sid, summary, at):
    """Represent legacy summaries as provisional, never as a detailed backfill."""
    field = {"已完成": "已完成", "受阻": "问题与阻塞", "等待用户": "待用户确认"}.get(summary["status"], "进行中")
    points = {field: summary["progress"]}
    if summary["status"] != "已完成" and summary["next"] != "无":
        points["后续待办"] = summary["next"]
    return {"title": summary["task"], "status": summary["status"], "points": points,
            "source": {"at": at, "thread": sid, "turn": None}, "change": "", "history": []}


def merge_tree(previous, project, rows, patches, evidence, until, warnings, old_state):
    sessions = copy.deepcopy(previous.get("sessions", {}))
    # Import v1.0 rows even if the normal 24-hour window no longer includes them.
    for sid, stored in old_state.get("sessions", {}).items():
        if sid not in sessions:
            summary = stored["summary"]
            stamp = local(old_state["until"])
            sessions[sid] = dict(summary=summary, last=stamp, pending=True,
                                 topics={"_summary": summary_branch(sid, summary, stamp)})
    for session in sessions.values():
        for item in session["topics"].values():
            item["change"] = ""
    for row in rows:
        sid = row["id"]
        session = sessions.setdefault(sid, {"topics": {}})
        session.update(summary=row["summary"], last=row["last"], digest=row["digest"],
                       workspace=row.get("workspace", ""), branch=row.get("branch", ""))
        if not row["changed"]:
            continue
        topics = session["topics"]
        if evidence is None:
            session["pending"] = True
            if not topics or "_summary" in topics:
                topics["_summary"] = summary_branch(sid, row["summary"], row["last"])
            continue
        updates = patches.get(sid)
        if not isinstance(updates, list):
            raise ValueError("要点树归档需提供 topics 数组")
        topics.pop("_summary", None)
        last = {}
        for patch in updates:
            patch_topic(topics, patch, evidence[sid], last)
        if not topics:
            raise ValueError("首次整理会话需要至少一个议题")
        session.update(cursors=evidence[sid]["cursors"], pending=False)
    return dict(version=1, project=clean(Path(project).name) or "项目", until=until,
                warnings=warnings, sessions=sessions)


def view(tree, mode="all", session=None):
    """Read a saved view without changing either the transcript or the baseline."""
    sessions = tree["sessions"]
    if session:
        hits = [s for s in sessions if s.endswith(session)]
        if session in sessions:
            hits = [session]
        if len(hits) != 1:
            raise ValueError("会话 ID 不存在或后缀不唯一，请指定完整 ID")
        sessions = {hits[0]: sessions[hits[0]]}
    rows = []
    for sid, data in sessions.items():
        topics = []
        for key, t in data["topics"].items():
            if mode == "changes" and not t["change"]:
                continue
            if mode == "todo" and t["status"] in TERMINAL:
                continue
            topics.append(dict(id=key, **t))
        if topics:
            rows.append(dict(id=sid, task=data["summary"]["task"], status=data["summary"]["status"],
                             last=data["last"], pending=data.get("pending", False), topics=topics))
    rows.sort(key=lambda r: r["last"], reverse=True)
    return dict(project=tree["project"], until=local(tree["until"]), warnings=tree["warnings"], sessions=rows)
