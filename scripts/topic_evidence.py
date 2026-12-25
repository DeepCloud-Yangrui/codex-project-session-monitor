"""Paged evidence for Codex. No transcript text is stored in the topic tree."""
import json

from privacy import clip
from session_state import digest, local


def turn_batches(events, limit=3600):
    """Preserve turn boundaries, splitting very long turns at message boundaries."""
    turn = size = 0
    batch = []
    previous = None
    for ts, kind, value in events:
        new_turn = not turn or kind == "start" or (kind == "user" and previous in ("abort", "end"))
        if new_turn:
            turn += 1
        if kind == "end" and batch and batch[-1].get("answer") == value:
            value = ""
        if kind == "files":
            value = [clip(f, 120) for f in value[:16]]
        record = {"at": local(ts), kind: value}
        length = len(json.dumps(record, ensure_ascii=False))
        if batch and (new_turn or size + length > limit):
            yield turn - int(new_turn), batch
            batch, size = [], 0
        batch.append(record)
        previous = kind
        size += length
    if batch:
        yield turn, batch


def prepare(rows, groups, tree, since, hours=None):
    """Match source references to real, filtered transcript turns for this snapshot."""
    evidence = {}
    for row in rows:
        sid = row["id"]
        prior = tree.get("sessions", {}).get(sid, {})
        detailed = prior and not prior.get("pending")
        if not detailed:
            row["changed"] = True
        if not row["changed"]:
            continue
        row["prior_topics"] = [
            {"id": k, **{name: t[name] for name in ("title", "status", "points")}}
            for k, t in prior.get("topics", {}).items() if k != "_summary"
        ]
        row["coverage"] = "补录历史" if not detailed else "增量"
        chunks = []
        cursors = {}
        for key, _, events in sorted(groups[sid], key=lambda t: t[0]):
            cursor = prior.get("cursors", {}).get(key, {}) if detailed else {}
            n = cursor.get("count", 0)
            if n and (n > len(events) or digest(events[:n]) != cursor.get("digest")):
                # Late or rewritten records must not disappear behind a timestamp cutoff.
                n = 0
                row["coverage"] = "记录有改写，重新核对"
            cursors[key] = {"count": len(events), "digest": digest(events)}
            if hours is not None:
                n = sum(ts <= since for ts, _, _ in events)
                row["coverage"] = "指定时间段"
            offset = 0
            for turn, batch in turn_batches(events):
                items = batch[max(0, n - offset):]
                offset += len(batch)
                if items:
                    # A long message can exceed one page even in a single-event turn.
                    text = next((k for k in ("user", "answer", "progress", "end")
                                 if len(items[0].get(k, "")) > 3200), None)
                    if text and len(items) == 1:
                        value = items[0][text]
                        for i in range(0, len(value), 3200):
                            piece = {**items[0], text: value[i:i+3200], "part": i // 3200 + 1}
                            chunks.append(dict(thread=key, turn=turn, at=piece["at"], events=[piece]))
                    else:
                        chunks.append(dict(thread=key, turn=turn, at=items[-1]["at"], events=items))
        chunks.sort(key=lambda c: c["at"])
        for ref, chunk in enumerate(chunks, 1):
            chunk["ref"] = ref
        evidence[sid] = {"chunks": chunks, "cursors": cursors}
    return evidence


def paginate(rows, evidence, budget=10000):
    """Split long sessions without silently dropping earlier decisions."""
    pages, size = [[]], 0
    for row in rows:
        sid = row["id"]
        header = {k: v for k, v in row.items() if k not in ("digest", "prior_topics")}
        if row["changed"]:
            header.pop("excerpts", None)
            header.pop("child_notes", None)
        entries = [header]
        entries.extend({"id": sid, "prior_topic": t} for t in row.get("prior_topics", []))
        entries.extend({"id": sid, "evidence": c} for c in evidence.get(sid, {}).get("chunks", []))
        for entry in entries:
            length = len(json.dumps(entry, ensure_ascii=False))
            if size and size + length > budget:
                pages.append([])
                size = 0
            pages[-1].append(entry)
            size += length
    return pages
