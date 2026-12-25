"""Evidence for a model-reviewed summary. A completed turn alone proves no task outcome."""
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone

from privacy import clip, redact

UNCLEAR = "状态待确认"
STATES = ("进行中", "已完成", "等待验证", "受阻", "等待用户", UNCLEAR, "已中断")


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def local(ts):
    return datetime.fromtimestamp(ts, timezone.utc).astimezone().isoformat(timespec="seconds")


def hint(events, until, stale):
    ts, typ, _ = events[-1]
    if typ == "abort":
        return "已中断"
    if typ == "end":
        reply = next((v for _, k, v in reversed(events) if k in ("answer", "end") and v), "")
        if re.search(r"需要你|等你(?:确认|提供|决定)|请(?:你)?(?:补充|确认|选择|提供)|please (?:confirm|provide)", reply, re.I):
            return "等待用户"
        if re.search(r"仍(?:然)?无法|权限不足|受阻|缺少依赖|无法继续|\bblocked\b", reply, re.I):
            return "受阻"
        if re.search(r"未(?:做|运行|执行|验证|测试)|尚待|待(?:验收|测|验证)|not tested|unverified", reply, re.I):
            return "等待验证"
        if re.search(r"已完成|验证通过|测试通过|\btests passed\b", reply, re.I):
            return "已完成"
        return UNCLEAR
    if until - ts >= stale * 60 or typ == "answer":
        return UNCLEAR
    if typ in ("progress", "start", "exit", "files") or any(k == "start" for _, k, _ in events):
        return "进行中"
    return UNCLEAR


def latest_turn(events):
    start = 0
    for i, (_, typ, _) in enumerate(events):
        if typ == "start" or (typ == "user" and i and events[i-1][1] in ("end", "abort")):
            start = i
    return events[start:]


def snippets(events, since):
    """Keep bounded context, with one representation per duplicated message."""
    texts = []
    for ts, kind, value in events:
        if kind not in ("user", "progress", "answer", "end") or not value:
            continue
        value = clip(value, 900 if kind in ("answer", "end") else 440)
        if texts and value == texts[-1]["text"]:
            continue
        texts.append(dict(at=local(ts), kind=kind, text=value, in_window=ts > since))
    return texts[-5:]


def analyze(groups, previous, until, stale=60, hours=None, show_all=False, backfill=False, tree=None):
    old = previous.get("sessions", {})
    since = 0 if show_all else (until - hours * 3600 if hours is not None
                                else previous.get("until", until - 86400))
    horizon = since if hours is not None or show_all else min(since, until - 86400)
    if backfill:
        horizon = 0
    coverage = until
    rows = []
    touches = defaultdict(dict)
    for sid, threads in groups.items():
        stored = (tree or {}).get("sessions", {}).get(sid, {})
        prior = old.get(sid) or (stored if "digest" in stored else None)
        carried = prior and prior["summary"]["status"] != "已完成" and hours is None
        topics = stored.get("topics", {})
        if any(t["status"] not in ("已完成", "已取消") for t in topics.values()):
            carried = True
        main = next(((m, e) for key, m, e in threads if key == sid), None)
        if main is None:
            continue
        m, events = main
        last = max(e[-1][0] for _, _, e in threads)
        if last < horizon and not carried:
            continue
        coverage = min(coverage, min(e[0][0] for _, _, e in threads))
        turn = latest_turn(events)
        label = hint(turn, until, stale)
        fingerprint = digest([label, sorted((key, e) for key, _, e in threads)])
        changed = not prior or prior["digest"] != fingerprint
        task = clip(next((v for _, k, v in reversed(events) if k == "user"), ""), 440)
        children, files = [], set()
        for key, meta, e in threads:
            if key != sid:
                child_turn = latest_turn(e)
                child_text = snippets(child_turn, since)
                children.append(dict(last=local(e[-1][0]), status_hint=hint(child_turn, until, stale),
                                     note=clip(child_text[-1]["text"], 150) if child_text else ""))
            for ts, kind, names in e:
                if kind == "files" and ts > since:
                    for name in names:
                        files.add(name)
                        if "[已隐去]" not in name:
                            times = touches[(meta["cwd"], name)]
                            times[sid] = max(ts, times.get(sid, 0))
        row = dict(id=sid, title=m["title"], last=local(last), main_last=local(events[-1][0]),
                   cwd=redact(m["cwd"]), workspace=digest(m["cwd"])[:12], branch=m["branch"], digest=fingerprint,
                   changed=changed, status_hint=label, child_count=len(children), historical=backfill and last <= since,
                   previous=prior["summary"] if prior else None)
        if changed:
            row.update(task_hint=task, last_event=turn[-1][1], excerpts=snippets(events, since),
                       child_notes=sorted(children, key=lambda x: x["last"], reverse=True)[:4],
                       files=[clip(f, 120) for f in sorted(files)[:16]], file_count=len(files),
                       exit_codes=[v for _, k, v in turn if k == "exit"][-4:])
        rows.append(row)
    conflicts = [dict(file=name, threads=sorted(times), workspace=digest(cwd)[:12],
                      times={sid: local(ts) for sid, ts in times.items()})
                 for (cwd, name), times in touches.items() if len(times) > 1]
    return (sorted(rows, key=lambda r: (r["last"], r["id"]), reverse=True),
            sorted(conflicts, key=lambda c: c["file"]), coverage if backfill else since)
