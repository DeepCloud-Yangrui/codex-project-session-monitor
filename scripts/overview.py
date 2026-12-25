"""Offline rendering and prioritization from validated records."""

import json
from pathlib import Path

from coordination import FINISHED, store_db
from relations import dependencies, signatures, topics
from session_state import digest, local
from tree_views import md, render_html
from topic_tree import view

DASH = "项目总览.html"
LINKS = "跨会话关联报告.md"
RISKS = "风险清单.md"


def prompts(edge, a, b, note):
    context = "已记录的处理意见为“" + note + "”。" if note else ""
    if edge.get("prompts"):
        return [text + context for text in edge["prompts"]]
    result = []
    for n, (mine, other) in enumerate(((a, b), (b, a))):
        if edge["kind"] == "依赖":
            todo = (
                "请核对交付条件，列出可供下游验证的产物和仍未解决的问题。"
                if not n
                else "请核对上游产物是否可用，并列出继续推进所需的条件。"
            )
        elif edge["kind"] == "重复":
            todo = "请列出当前负责的范围和已完成的工作，核对与对方的分工，避免重复实现。"
        elif edge["kind"] == "文件":
            todo = "请对照双方变更，检查是否覆盖了其他会话的修改。"
        else:
            todo = "请核对当前方案与对方的适用条件，标出需要进一步确认的差异。"
        result.append(
            f"针对「{mine}」，请与「{other}」核对“{edge['title']}”。{context}{todo}请先反馈核对结果。"
        )
    return result


def overview(tree, db):
    index = topics(tree)
    sessions, ids = [], {}
    for i, (sid, s) in enumerate(
        sorted(tree["sessions"].items(), key=lambda kv: kv[1]["last"], reverse=True)
    ):
        ids[sid] = i
        sessions.append(
            dict(short=sid[-8:], last=s["last"], **s["summary"], pending=s.get("pending", False))
        )
    modules = {}
    for key, t in index.items():
        module = db["modules"].get(key, "未分组")
        modules.setdefault(module, []).append(
            dict(session=ids[t["session"]], topic=t["title"], status=t["status"])
        )
    risks = db["risks"]
    edges = []
    for link in db["links"].values():
        risk = risks.get(link.get("risk"))
        if not link["active"] or (risk and risk["status"] in FINISHED and link["blocking"]):
            continue
        if risk and risk["status"] in FINISHED and link["kind"] != "依赖":
            continue
        if any(link[k].rsplit("/", 1)[0] not in ids for k in ("a", "b")):
            continue
        edges.append(link)
    waits = dependencies(edges, index)

    def endpoint(key):
        sid = key.rsplit("/", 1)[0]
        i = ids[sid]
        return i, sessions[i]["task"] + " · " + index.get(key, {}).get("title", sid[-8:])

    def label(key):
        i, name = endpoint(key)
        return name + " (" + sessions[i]["short"] + ")"

    def display(edge):
        i, _ = endpoint(edge["a"])
        j, _ = endpoint(edge["b"])
        out = {
            k: edge[k]
            for k in ("id", "kind", "category", "title", "evidence", "advice", "confirmed", "blocking")
        }
        sources = edge.get("sources", [])
        out.update(
            left=i,
            right=j,
            labels=[label(edge["a"]), label(edge["b"])],
            sources=[f"{s['at']} · {s['thread'][-8:]} · 第 {s['turn']} 轮" for s in sources],
            risk=edge.get("risk", ""),
            stale=edge.get("stale", False),
        )
        return out

    links = [display(edge) for edge in edges]
    cards = []
    for rid, risk in risks.items():
        edge = db["links"][risk["link"]]
        card = display(edge)
        active = risk["status"] not in FINISHED
        scoped = edge["kind"] == "依赖" and edge["blocking"] and edge["confirmed"] and not edge.get("stale")
        affected = waits["impact"].get(edge["a"], []) if scoped and active else []
        cycle = (
            scoped
            and active
            and any(edge["a"] in group and edge["b"] in group for group in waits["cycles"])
        )
        if scoped and active and (cycle or len(affected) >= 2):
            priority = "P0"
        elif (
            not card["stale"]
            and edge["confirmed"]
            and (edge["kind"] != "重复" or edge["category"] == "高度重叠")
        ):
            priority = "P1"
        else:
            priority = "P2"
        card.update(
            id=rid,
            active=active,
            priority=priority,
            note=risk["note"],
            status=risk["status"],
            updated=risk["updated"],
            affected=[ids[k] for k in affected],
            cycle=cycle,
            prompts=prompts(edge, *card["labels"], risk["note"] if risk.get("manual") else ""),
        )
        cards.append(card)
    cards.sort(key=lambda r: (not r["active"], r["priority"], -len(r["affected"]), r["id"]))
    current = signatures(index)
    return dict(
        project=tree["project"],
        until=local(tree["until"]),
        sessions=sessions,
        modules=modules,
        links=links,
        risks=cards,
        history=list(reversed(db["history"])),
        cycles=[[label(k) for k in c] for c in waits["cycles"]],
        pending=sum(db["checked"].get(k) != v for k, v in current.items()),
        stale=sum(bool(e.get("stale")) for e in edges),
        warnings=tree.get("warnings", {}),
    )


def describe(edge):
    sep = " → " if edge["kind"] == "依赖" else " / "
    certainty = "待复核" if edge["stale"] else "已核对" if edge["confirmed"] else "待核实"
    lines = [f"{md(edge['title'])} · {edge['category']} · {certainty}", "", md(sep.join(edge["labels"]))]
    for i, evidence in enumerate(edge["evidence"]):
        at = " · " + edge["sources"][i] if edge["sources"] else ""
        lines.append(f"- {md(evidence + at)}")
    return lines + ["", md(edge["advice"]), ""]


def reports(data):
    context = f"{md(data['project'])} · 会话归档于 {data['until']} · {data['pending']} 个议题待检查"
    relationships = ["# 跨会话关联报告", "", context, "", "## 跨会话议题", ""]
    for module, items in data["modules"].items():
        relationships.append("- **" + md(module) + "**")
        for item in items:
            s = data["sessions"][item["session"]]
            relationships.append(
                "  - " + md(f"{s['task']} · {s['short']} · {item['topic']} · {item['status']}")
            )
    relationships.extend(["", "## 依赖与关联", ""])
    for cycle in data["cycles"]:
        relationships.extend(["循环等待组 · " + md(" / ".join(cycle)), ""])
    for edge in data["links"]:
        relationships.append("### " + edge["kind"] + " · " + edge["risk"])
        relationships.extend(describe(edge))
    if not data["links"]:
        relationships.append("目前没有已记录的活动关系。")
    risks = ["# 风险清单", "", context, ""]
    if not data["risks"]:
        risks.append("目前没有已记录的风险。")
    for card in data["risks"]:
        priority = card["priority"] + " · " if card["active"] else ""
        risks.extend([f"## {priority}{card['id']} · {card['status']}", ""])
        risks.extend(describe(card))
        if card["affected"]:
            risks.extend(
                [
                    "影响下游会话 · "
                    + md("、".join(data["sessions"][i]["short"] for i in card["affected"])),
                    "",
                ]
            )
        if card["note"]:
            risks.extend(["处理记录 · " + md(card["note"]), ""])
        for label, prompt in zip(card["labels"], card["prompts"]):
            risks.extend(["**" + md(label) + "**", "", "> " + md(prompt), ""])
    return "\n".join(relationships) + "\n", "\n".join(risks) + "\n"


def exports(directory, tree, state, db, tree_page=None):
    if not state.get("coordination_digest") and any((directory / n).exists() for n in (DASH, LINKS, RISKS)):
        raise ValueError("项目总览或关联报告已有同名文件，未覆盖原件")
    data = overview(tree, db)
    relations, risks = reports(data)
    data["tree"] = tree_page or render_html(view(tree))
    base = Path(__file__).parent
    scripts = "\n".join((base / name).read_text(encoding="utf-8") for name in ("overview.js", "graph.js"))
    template = (base / "overview.html").read_text(encoding="utf-8").replace("<!--APP-->", scripts)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    html = template.replace(
        "<!--DATA-->", payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    )
    state["coordination_digest"] = digest(db)
    files = store_db(directory, db)
    files.update({directory / DASH: html, directory / LINKS: relations, directory / RISKS: risks})
    return files


def paths(directory):
    return dict(
        overview=str(directory / DASH), relationships=str(directory / LINKS), risks=str(directory / RISKS)
    )
