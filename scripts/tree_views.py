"""Both views come from the same redacted tree. No network assets or raw transcripts."""
import html
import json
import re
from pathlib import Path

from topic_tree import POINTS


def md(value):
    return re.sub(r"([\\|\x60*_<>[\]~#])", r"\\\1", html.escape(" ".join(str(value).split()), quote=False))


def origin(source):
    return source["at"] + (" · 第 " + str(source["turn"]) + " 轮 · " + source["thread"][-8:]
                           if source["turn"] else " · 旧版摘要")


def render_markdown(data):
    lines = ["# " + md(data["project"]) + " · 会话要点树", "",
             f"更新于 {data['until']} · {len(data['sessions'])} 个主会话", ""]
    if data["warnings"]:
        lines.extend(["部分记录无法归入主会话，请核对采集警告。", ""])
    if not data["sessions"]:
        lines.append("没有已记录的议题。")
    for s in data["sessions"]:
        lines.extend([f"## {md(s['task'])} · {md(s['id'][-8:])} · {s['status']}", ""])
        if s["pending"]:
            lines += ["此会话有待补录的记录，以下为上次整理结果。", ""]
        for t in s["topics"]:
            marker = f" · **{t['change']}**" if t["change"] else ""
            lines += [f"- **{md(t['title'])}** · {t['status']}{marker}"]
            for label in POINTS:
                if label in t["points"]:
                    lines.append(f"  - {label}　{md(t['points'][label])}")
            lines.append(f"  - 依据　{md(origin(t['source']))}")
            if t["history"]:
                lines.append("  - 变更前的记录")
                for old in reversed(t["history"]):
                    note = " / ".join(f"{k}　{md(v)}" for k, v in old["points"].items())
                    lines.append(f"    - {md(origin(old['source']))} · {md(old['title'])} · {old['status']} · {note}")
        lines.append("")
    return "\n".join(lines) + "\n"


def render_html(data):
    template = Path(__file__).with_name("tree.html").read_text(encoding="utf-8")
    # Do not expose full session IDs or allow data to close a script tag.
    public = json.loads(json.dumps(data))
    for s in public["sessions"]:
        s["id"] = s["id"][-8:]
        for topic in s["topics"]:
            for node in [topic, *topic["history"]]:
                node["source"]["thread"] = node["source"]["thread"][-8:]
    payload = json.dumps(public, ensure_ascii=False, separators=(",", ":"))
    return template.replace("<!--TREE_DATA-->", payload.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e"))
