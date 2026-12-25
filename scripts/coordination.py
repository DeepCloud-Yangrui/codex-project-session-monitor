"""Versioned collaboration records. Edits affect only a project's report directory."""

import json
from itertools import combinations

from relations import CATEGORIES, signatures, topics
from session_state import digest, local
from topic_tree import plain

FINISHED = {"已解决", "已忽略", "非冲突", "已接受风险"}
STATUSES = FINISHED | {"首次发现", "待核实", "确认存在", "处理中", "重新出现"}
PREFIXES = {"冲突": "C", "重复": "R", "依赖": "D", "文件": "F"}
STORES = {
    "relationships.json": ("modules", "links", "checked"),
    "risks.json": ("risks",),
    "risk_history.json": ("history",),
}


def initial():
    return dict(modules={}, links={}, checked={}, risks={}, history=[])


def load_db(directory, state):
    result = initial()
    expected = state.get("coordination_digest")
    if not expected and not any((directory / name).exists() for name in STORES):
        return result
    for name, fields in STORES.items():
        data = json.loads((directory / name).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("协作记录版本无效")
        for key in fields:
            result[key] = data[key]
    if not expected or digest(result) != expected:
        raise ValueError("协作记录与状态不一致，保留原文件")
    return result


def store_db(directory, db):
    return {
        directory
        / name: json.dumps({"version": 1, **{k: db[k] for k in fields}}, ensure_ascii=False, indent=2)
        for name, fields in STORES.items()
    }


def event(db, when, action, title, note, rid=""):
    db["history"].append(dict(at=when, action=action, title=title, note=note, id=rid))


def change_status(db, rid, status, note, when, user=False):
    if rid not in db["risks"] or status not in STATUSES:
        raise ValueError("风险编号或状态无效")
    risk = db["risks"][rid]
    note = plain(note)
    if user and status not in FINISHED:
        link = db["links"][risk["link"]]
        if not link["active"] or (link["kind"] == "依赖" and not link["blocking"]):
            raise ValueError("关系已经解除或依赖不再阻塞，请先重新核对两端议题")
    if (risk["status"], risk["note"]) == (status, note):
        return
    if user:
        risk.pop("unblocked", None)
    old = risk["status"]
    risk.update(status=status, note=note, updated=when)
    risk["manual"] = user
    event(db, when, old + " → " + status, risk["title"], note, rid)


def observe(db, edge, when):
    """One stable risk number per link. Rewording cannot undo a manual dismissal."""
    rid = edge.get("risk")
    kind = edge["kind"]
    if kind == "相关" or (kind == "依赖" and not edge["blocking"]):
        if rid and db["risks"][rid]["status"] not in FINISHED:
            change_status(db, rid, "已解决", "上下游仍有关联，已不再阻塞。", when)
            db["risks"][rid].update(stamp=edge["stamp"], unblocked=True)
        return
    stamp = edge["stamp"]
    signature = digest(edge["evidence"])
    if not rid:
        prefix = PREFIXES[kind]
        number = sum(r["kind"] == kind for r in db["risks"].values()) + 1
        rid = edge["risk"] = f"{prefix}-{number:03d}"
        state = "确认存在" if edge["confirmed"] else "待核实"
        db["risks"][rid] = dict(
            id=rid,
            kind=kind,
            link=edge["id"],
            title=edge["title"],
            endpoints=[edge["a"], edge["b"]],
            status=state,
            note="",
            created=when,
            updated=when,
            stamp=stamp,
            evidence_digest=signature,
        )
        event(db, when, "首次发现", edge["title"], state + " · " + edge["advice"], rid)
        return
    risk = db["risks"][rid]
    fresh = stamp != risk["stamp"] and (
        signature != risk["evidence_digest"] or kind == "文件" or risk.get("unblocked", False)
    )
    if risk["status"] in FINISHED and not fresh:
        return
    risk.pop("unblocked", None)
    risk["title"] = edge["title"]
    if risk["status"] in FINISHED:
        change_status(db, rid, "重新出现", "发现新的相关证据，请核对原处理结果。", when)
    elif risk["status"] == "待核实" and edge["confirmed"] and not risk.get("manual"):
        change_status(db, rid, "确认存在", "两端证据已核实。", when)
    elif risk["status"] == "确认存在" and not edge["confirmed"] and not risk.get("manual"):
        change_status(db, rid, "待核实", "当前依据不足，请再次核实。", when)
    elif fresh:
        event(db, when, "证据更新", edge["title"], edge["advice"], rid)
        risk["updated"] = when
    risk.update(stamp=stamp, evidence_digest=signature)


def archive(db, tree, conflicts, rows):
    """Record file co-edits automatically. All semantic claims require review."""
    when = local(tree["until"])
    current = signatures(topics(tree))
    for link in db["links"].values():
        if link["kind"] != "文件" and link["active"]:
            link["stale"] = [current.get(link[k]) for k in ("a", "b")] != link["stamp"]
    for item in conflicts:
        filename = plain(item["file"], 512)
        for a, b in combinations(sorted(item["threads"]), 2):
            key = "file-" + digest([a, b, item.get("workspace"), filename])[:16]
            link = db["links"].setdefault(
                key,
                dict(
                    id=key,
                    a=a + "/",
                    b=b + "/",
                    kind="文件",
                    category="交叉修改",
                    confirmed=False,
                    blocking=False,
                    active=True,
                    title="共同修改 " + filename,
                    advice="对照两边的改动与测试范围，确认是否相互覆盖。",
                ),
            )
            times = [item.get("times", {}).get(s, when) for s in (a, b)]
            link.update(
                stamp=times, evidence=[f"{ts} 修改 {filename}" for ts in times], updated=when, active=True
            )
            observe(db, link, when)
    updates = sum(bool(t["change"]) for s in tree["sessions"].values() for t in s["topics"].values())
    if updates or not db["history"] or any(row["changed"] for row in rows):
        event(db, when, "归档", "项目进展", f"{len(rows)} 个会话进入本轮进度表，{updates} 个议题有变化。")
    for sid, s in tree["sessions"].items():
        for t in s["topics"].values():
            if t["change"]:
                event(
                    db,
                    when,
                    t["change"],
                    t["title"],
                    f"{s['summary']['task']} · {sid[-8:]} · {t['status']}",
                )


def reviewed_link(item, index, stamps, db, when):
    required = {"a", "b", "kind", "category", "title", "confirmed", "evidence", "advice"}
    if (
        not isinstance(item, dict)
        or not required <= item.keys()
        or item.keys() - required - {"blocking", "prompts", "slot"}
    ):
        raise ValueError("关系字段不完整或含未知字段")
    a, b, kind = item["a"], item["b"], item["kind"]
    if a not in index or b not in index or index[a]["session"] == index[b]["session"]:
        raise ValueError("两个端点必须来自不同主会话的有效议题")
    if any(index[k]["status"] == "已取消" for k in (a, b)):
        raise ValueError("不能用已取消议题建立当前关系")
    if item["category"] not in CATEGORIES.get(kind, ()):
        raise ValueError("关系类型与分类不匹配")
    blocked = item.get("blocking", False)
    if type(item["confirmed"]) is not bool or type(blocked) is not bool or (blocked and kind != "依赖"):
        raise ValueError("确认与阻塞标记无效")
    if kind == "依赖" and "blocking" not in item:
        raise ValueError("依赖关系必须指明是否正在阻塞")
    if blocked and any(index[k]["status"] == "已完成" for k in (a, b)):
        raise ValueError("已完成的议题不能参与当前阻塞，请检查实际状态")
    evidence, prompts = item["evidence"], item.get("prompts")
    if not isinstance(evidence, list) or len(evidence) != 2:
        raise ValueError("需提供两个端点各自的依据")
    evidence = [plain(v) for v in evidence]
    if prompts is not None:
        if not isinstance(prompts, list) or len(prompts) != 2:
            raise ValueError("请分别提供两个会话的提示词")
        prompts = [plain(v, 480) for v in prompts]
    if kind != "依赖" and b < a:
        a, b = b, a
        evidence.reverse()
        if prompts:
            prompts.reverse()
    slot = plain(item.get("slot", "main"), 48)
    key = "link-" + digest([kind, a, b, slot])[:16]
    old = db["links"].get(key, {})
    link = dict(
        id=key,
        a=a,
        b=b,
        kind=kind,
        category=item["category"],
        slot=slot,
        title=plain(item["title"], 96),
        advice=plain(item["advice"]),
        confirmed=item["confirmed"],
        evidence=evidence,
        prompts=prompts,
        blocking=blocked,
        active=True,
        stamp=[stamps[a], stamps[b]],
        stale=False,
        updated=when,
        sources=[index[a]["source"], index[b]["source"]],
    )
    if old.get("risk"):
        link["risk"] = old["risk"]
    fields = ("stamp", "category", "confirmed", "blocking", "evidence", "title", "advice", "prompts")
    changed = not old or not old["active"] or any(old[k] != link[k] for k in fields)
    before = len(db["history"])
    db["links"][key] = link
    observe(db, link, when)
    if not changed:
        link["updated"] = old["updated"]
    elif before == len(db["history"]):
        event(
            db, when, "更新关联" if old else "建立关联", link["title"], link["advice"], link.get("risk", "")
        )
    return key


def apply_review(db, tree, review, when):
    index = topics(tree)
    stamps = signatures(index)
    previous_modules = db["modules"].copy()
    before = len(db["history"])
    if (
        not isinstance(review, dict)
        or set(review) - {"links", "retire", "modules"}
        or not isinstance(review.get("links"), list)
    ):
        raise ValueError("核对结果需包含 links 数组")
    modules = review.get("modules", {})
    retire = review.get("retire", {})
    if not isinstance(modules, dict) or not isinstance(retire, dict):
        raise ValueError("modules 和 retire 须为对象")
    for key, value in modules.items():
        if key not in index:
            raise ValueError("模块中有未知议题")
        db["modules"][key] = plain(value, 64)
    processed = set()
    for item in review["links"]:
        key = reviewed_link(item, index, stamps, db, when)
        if key in processed or key in retire:
            raise ValueError("同一关系不能重复提交或同时解除")
        processed.add(key)
    for key, reason in retire.items():
        link = db["links"].get(key)
        if not link or not link["active"]:
            raise ValueError("要解除的关系不存在或已经解除")
        link.update(active=False, stale=False, updated=when)
        rid = link.get("risk", "")
        if rid and db["risks"][rid]["status"] not in FINISHED:
            change_status(db, rid, "已解决", reason, when)
        event(db, when, "解除关联", link["title"], plain(reason), rid)
    if any(l["active"] and l.get("stale") for l in db["links"].values()):
        raise ValueError("有待复核的旧关系，请逐一更新或写明解除依据")
    if db["checked"] != stamps or previous_modules != db["modules"] or len(db["history"]) != before:
        event(db, when, "核对关联", "跨会话检查", f"核对 {len(processed)} 条关系，解除 {len(retire)} 条。")
    db["checked"] = stamps
