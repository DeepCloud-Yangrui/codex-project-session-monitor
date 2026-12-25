"""Persist reviewed summaries only, one timeline per canonical project and worktree scope."""
import html
import json
import os
import re
import tempfile
import uuid
from collections import Counter
from pathlib import Path

from privacy import clean, redact
from session_state import STATES, digest, local


def report_dir(root, project, include_worktrees):
    name = re.sub(r"[^\w.-]", "_", Path(project).name)[:52] or "project"
    return root / (name + "-" + digest([project, include_worktrees])[:12])


def load_state(directory):
    path = directory / "state.json"
    if not path.exists():
        return {}
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or obj.get("version") != 1 or not isinstance(obj.get("sessions"), dict):
        raise ValueError("存档格式不兼容，请检查 state.json")
    if not isinstance(obj.get("until"), (int, float)):
        raise ValueError("存档时间无效")
    for row in obj["sessions"].values():
        if not isinstance(row, dict) or not isinstance(row.get("digest"), str):
            raise ValueError("存档条目损坏")
        validate(row.get("summary"))
    return obj


def validate(values):
    limits = {"task": 90, "status": 10, "progress": 200, "next": 120}
    if not isinstance(values, dict) or set(values) != set(limits):
        raise ValueError("每项都应包含 task、status、progress、next 四个字段")
    result = {}
    for key, limit in limits.items():
        text = values[key]
        if not isinstance(text, str) or not 0 < len(text.strip()) <= limit:
            raise ValueError(f"{key} 不能为空，最多 {limit} 个字符")
        result[key] = clean(text)
        if not result[key] or len(result[key]) > limit:
            raise ValueError("请缩短或改写摘要")
    if result["status"] not in STATES:
        raise ValueError("请使用约定的七种状态")
    return result


def cell(text):
    text = html.escape(" ".join(redact(text).split()), quote=False)
    return re.sub(r"([\\|\x60*_<>[\]~])", r"\\\1", text)


def render(project, rows, conflicts, since, until, worktrees):
    changed = [r for r in rows if r["changed"]]
    counts = Counter(r["summary"]["status"] for r in rows)
    info = " · ".join(f"{s} {counts[s]}" for s in STATES if counts[s])
    lines = ["# 项目会话进度汇总", "", cell(project) + ("（含关联工作树）" if worktrees else ""),
             "", f"{local(since)} 至 {local(until)}", "",
             f"共 {len(rows)} 个主会话，{len(changed)} 个有变化。{info}", ""]
    attention = [r for r in rows if r["summary"]["status"] in ("受阻", "等待用户", "已中断")]
    if attention or conflicts:
        lines += ["## 需要关注", ""]
        for r in attention:
            s = r["summary"]
            lines.append(f"- {cell(r['id'][-8:])} · {s['status']} · {cell(s['next'])}")
        for conflict in conflicts:
            labels = "、".join(cell(i[-8:]) for i in conflict["threads"])
            lines.append(f"- {labels} 在本轮都改过 {cell(conflict['file'])}，请核对是否相互影响。")
        lines.append("")
    lines += ["## 本轮变化", ""]
    for r in changed:
        s = r["summary"]
        lines.append(f"- {cell(r['id'][-8:])} · {cell(s['task'])} · {cell(s['progress'])}")
    if not changed:
        lines.append("没有新增进展。" if rows else "统计范围内未发现匹配会话。")
    lines += ["", "## 各会话当前情况", "",
              "| 会话 | 任务 | 状态 | 最近进展 | 下一步 | 最近活动 |",
              "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        s = row["summary"]
        title = "会话 · " + row["id"][-8:]
        if row["child_count"]:
            title += f"（含 {row['child_count']} 个子会话）"
        if worktrees:
            title += " · " + row["cwd"] + " " + row["branch"]
        values = [title, s["task"], s["status"], s["progress"], s["next"], row["last"]]
        lines.append("| " + " | ".join(cell(v) for v in values) + " |")
    lines += ["", "状态来自本地记录。最近活动包含子会话，完成结论以主会话和交付证据为准。", ""]
    return "\n".join(lines)


def save(directory, previous, project, rows, conflicts, since, until, summaries, worktrees):
    required = {r["id"] for r in rows if r["changed"]}
    if not isinstance(summaries, dict) or set(summaries) != required:
        raise ValueError("请为所有且仅 changed=true 的会话提供摘要，使用完整 id")
    saved = {}
    for row in rows:
        s = validate(summaries[row["id"]] if row["changed"] else row["previous"])
        row["summary"] = s
        saved[row["id"]] = {"digest": row["digest"], "summary": s}
    report = render(project, rows, conflicts, since, until, worktrees)
    day = directory / local(until)[:10]
    day.mkdir(parents=True, exist_ok=True)
    lock = directory / ".writing"
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError("另一次归档正在写入或上次写入中断，请检查 .writing") from None
    try:
        if previous != load_state(directory) or until <= previous.get("until", 0):
            raise ValueError("存档已变化，请重新采集")
        path = day / (local(until)[11:19].replace(":", "-") + "-" + uuid.uuid4().hex[:6] + ".md")
        with path.open("x", encoding="utf-8", newline="\n") as f:
            f.write(report)
        if path.read_text(encoding="utf-8") != report:
            raise OSError("报告回读失败")
        state = {"version": 1, "until": until, "sessions": saved, "report": str(path.relative_to(directory))}
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False, dir=directory) as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(f.name, directory / "state.json")
        if state != load_state(directory):
            raise OSError("状态回读失败")
        return path
    finally:
        lock.rmdir()
