"""Project-local topic index, review candidates and directed dependency analysis."""

import re
from collections import defaultdict

from session_state import digest
from topic_tree import TERMINAL

CATEGORIES = {
    "相关": ("同一模块", "分工协作"),
    "重复": ("高度重叠", "部分重叠"),
    "冲突": (
        "技术选型",
        "接口定义",
        "数据结构",
        "文件路径",
        "环境配置",
        "依赖版本",
        "业务规则",
        "用户指令",
    ),
    "依赖": ("文件", "接口", "决策", "验证"),
}


def topics(tree):
    index = {}
    for sid, session in tree["sessions"].items():
        if session.get("pending"):
            continue
        for key, t in session["topics"].items():
            index[f"{sid}/{key}"] = {
                "session": sid,
                "title": t["title"],
                "status": t["status"],
                "points": t["points"],
                "source": t["source"],
                "branch": session.get("branch", ""),
                "workspace": session.get("workspace", ""),
            }
    return index


def signatures(index):
    return {key: digest(value) for key, value in index.items()}


def terms(text):
    """Bigrams cover unsegmented Chinese. Keep endpoint and file names intact."""
    result = set()
    for word in re.findall(r"[\u3400-\u9fff]+|[a-z0-9_./:-]{2,}", text.lower()):
        if word[0] >= "\u3400":
            result.update(word[i : i + 2] for i in range(len(word) - 1))
        else:
            result.add(word)
    return result - {
        "完成",
        "开发",
        "实现",
        "当前",
        "需要",
        "等待",
        "功能",
        "支持",
        "通过",
        "默认",
        "已隐",
        "隐去",
    }


def cues(a, b):
    """Retrieve possible pairs. A cue never establishes a conflict or a dependency."""
    pa, pb = a["points"], b["points"]
    left, right = a["title"], b["title"]
    reason = []
    if left.casefold() == right.casefold():
        reason.append("同名议题")
    if pa.get("核心需求") and pa["核心需求"] == pb.get("核心需求"):
        reason.append("需求相同")
    if pa.get("交付产物") and pa["交付产物"] == pb.get("交付产物"):
        reason.append("产物相同")
    if pa.get("关键决策") and pb.get("关键决策") and pa["关键决策"] != pb["关键决策"]:
        reason.append("核对决策适用范围")
    if any("问题与阻塞" in p or "等待" in p.get("后续待办", "") for p in (pa, pb)):
        reason.append("核对上下游")
    if (a["workspace"], a["branch"]) != (b["workspace"], b["branch"]):
        reason.append("工作树或分支不同")
    return reason or ["议题内容相关"]


def candidates(index, changed):
    inverted = defaultdict(set)
    tokens = {}
    for k, t in index.items():
        if t["status"] == "已取消":
            continue
        words = terms(" ".join([t["title"], *t["points"].values()]))
        words.add("title:" + t["title"].casefold())
        tokens[k] = words
        for word in words:
            inverted[word].add(k)
    for k in sorted(changed & tokens.keys()):
        scores = defaultdict(int)
        for word in tokens[k]:
            if len(inverted[word]) > 30 and not word.startswith("title:"):
                continue
            for other in inverted[word]:
                if index[k]["session"] == index[other]["session"] or (other in changed and other < k):
                    continue
                scores[other] += 2 if word.startswith("title:") or len(word) > 2 else 1
        for other in sorted(scores, key=lambda key: (-scores[key], key)):
            if scores[other] >= 2:
                yield {"a": k, "b": other, "signals": cues(index[k], index[other])}


def review_records(tree, db, full=False):
    index = topics(tree)
    links = db["links"]
    current = signatures(index)
    checked = db["checked"]
    changed = set(index) if full else {k for k in index if current[k] != checked.get(k)}
    impacted = set(changed)
    active = [link for link in links.values() if link["active"]]
    pairs = list(candidates(index, changed))
    for pair in pairs:
        impacted.update([pair["a"], pair["b"]])
    for link in active:
        if link["a"] in changed or link["b"] in changed or link.get("stale"):
            impacted.update([link["a"], link["b"]])
    for key, t in sorted(index.items()):
        item = dict(
            id=key,
            title=t["title"],
            status=t["status"],
            module=db["modules"].get(key, ""),
            changed=key in changed,
        )
        if key in impacted:
            item.update(t)
        yield {"topic": item}
    for pair in pairs:
        yield {"candidate": pair}
    for link in links.values():
        if full or link["a"] in impacted or link["b"] in impacted or link.get("stale"):
            yield {"existing": link}
    for risk in db["risks"].values():
        if risk["kind"] == "文件" or full or any(k in impacted for k in risk["endpoints"]):
            yield {"risk": {k: risk[k] for k in ("id", "title", "status", "note", "endpoints")}}


def dependencies(links, index):
    """Only confirmed, currently blocking topic edges participate in wait chains."""
    graph = defaultdict(set)
    for edge in links:
        if edge["kind"] != "依赖" or not edge["confirmed"] or not edge["blocking"] or edge.get("stale"):
            continue
        a, b = edge["a"], edge["b"]
        if index[a]["status"] not in TERMINAL and index[b]["status"] not in TERMINAL:
            graph[a].add(b)
    reach = {}
    for start in graph:
        seen, todo = set(), [start]
        while todo:
            k = todo.pop()
            for target in graph.get(k, ()):
                if target not in seen:
                    seen.add(target)
                    todo.append(target)
        reach[start] = seen
    # Mutually reachable topics form one wait group, even with overlapping cycles.
    cycles = set()
    for key, targets in reach.items():
        if key in targets:
            cycles.add(tuple(sorted(t for t in targets if key in reach.get(t, set()))))
    impact = {k: sorted({index[t]["session"] for t in v} - {index[k]["session"]}) for k, v in reach.items()}
    return {"cycles": [list(group) for group in sorted(cycles)], "impact": impact}
