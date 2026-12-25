"""Read only local Codex rollouts. Never return tool arguments, stdout or reasoning."""
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from privacy import clean, clip, redact


def canonical(path):
    s = os.fspath(path)
    if os.name == "nt":
        if s.startswith("\\\\?\\UNC\\"):
            s = "\\\\" + s[8:]
        else:
            s = s.removeprefix("\\\\?\\")
    return os.path.normcase(os.path.realpath(s))


def roots_for(project, worktrees):
    roots = {canonical(project)}
    if worktrees:
        cmd = ["git", "--no-optional-locks", "-C", str(project), "worktree", "list", "--porcelain", "-z"]
        data = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=12)
        paths = {canonical(os.fsdecode(x[9:])) for x in data.split(b"\0") if x.startswith(b"worktree ")}
        if not roots <= paths:
            raise ValueError("请指定 Git 工作树根目录")
        roots.update(paths)
    return roots


def titles(home):
    path = home / "session_index.jsonl"
    result = {}
    if path.is_file():
        try:
            with path.open("rb") as f:
                for line in f:
                    try:
                        row = json.loads(line)
                        if isinstance(row, dict) and isinstance(row.get("thread_name"), str):
                            result[str(row.get("id"))] = row["thread_name"]
                    except (ValueError, RecursionError):
                        continue
        except OSError:
            pass  # optional titles only
    return result


def child_info(meta):
    source = meta.get("source")
    sub = source.get("subagent") if isinstance(source, dict) else None
    child = sub is not None or meta.get("thread_source") == "subagent"
    spawn = sub.get("thread_spawn") if isinstance(sub, dict) else None
    parent = spawn.get("parent_thread_id") if isinstance(spawn, dict) else None
    if child and not parent and meta.get("session_id") != meta.get("id"):
        parent = meta.get("session_id")
    return child, str(parent or "")


def text_parts(p):
    data = p.get("content")
    if isinstance(data, str):
        return data
    if isinstance(data, list):
        return "\n".join(x["text"] for x in data if isinstance(x, dict)
                         and x.get("type") in ("text", "input_text", "output_text")
                         and isinstance(x.get("text"), str))
    return ""


def relative_files(changes, cwd):
    out = set()
    if not isinstance(changes, dict):
        return ()
    for name in changes:
        path = os.path.normpath(os.path.join(cwd, name))
        try:
            rel = os.path.relpath(path, cwd)
        except ValueError:
            continue
        if rel != ".." and not rel.startswith(".." + os.sep):
            out.add(redact(os.path.normcase(rel)))
    return tuple(sorted(out))


def parse_event(kind, p, cwd):
    typ = p.get("type")
    if kind == "event_msg":
        if typ == "patch_apply_end" and p.get("success") is True:
            return "files", relative_files(p.get("changes"), cwd)
        if typ == "exec_command_end" and type(p.get("exit_code")) is int:
            return "exit", str(p["exit_code"])
        if typ in ("task_started", "turn_started"):
            return "start", ""
        if typ in ("turn_aborted", "task_aborted", "turn_cancelled"):
            return "abort", ""
        if typ == "task_complete":
            return "end", p.get("last_agent_message") or ""
        if typ in ("user_message", "agent_message"):
            role = "user" if typ == "user_message" else "assistant"
            content = p.get("message")
        elif typ == "item_completed" and isinstance(p.get("item"), dict):
            p = p["item"]
            typ = p.get("type")
            if typ == "FileChange" and str(p.get("status", "")).lower() in ("completed", "success", "succeeded"):
                return "files", relative_files(p.get("changes"), cwd)
            if typ == "CommandExecution" and type(p.get("exit_code")) is int:
                return "exit", str(p["exit_code"])
            if typ not in ("UserMessage", "AgentMessage"):
                return None
            role = "user" if typ == "UserMessage" else "assistant"
            content = text_parts(p)
        else:
            return None
    elif kind == "response_item" and typ == "message" and p.get("role") in ("user", "assistant"):
        role, content = p["role"], text_parts(p)
    else:
        return None
    if role == "user":
        return "user", content
    return ("progress" if p.get("phase") == "commentary" else "answer"), content


def read_events(f, cwd, until, stats):
    for line in f:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            kind = row.get("type")
            if kind not in ("event_msg", "response_item"):
                continue
            p = row.get("payload")
            event = parse_event(kind, p, cwd)
            if not event:
                continue
            ts = datetime.fromisoformat((row.get("timestamp") or p.get("timestamp")).replace("Z", "+00:00")).timestamp()
            if ts > until:
                continue
            typ, value = event
            if typ in ("user", "answer", "progress", "end"):
                value = clip(clean(value), 900 if typ in ("end", "answer") else 440)
            if not value and typ not in ("start", "abort", "end"):
                continue
            yield ts, typ, value
        except (TypeError, ValueError, AttributeError, OSError, OverflowError, RecursionError):
            stats["invalid_records"] += 1


def filtered(events, skip_current_turn=False):
    # Ignore monitoring requests, including earlier runs in dedicated threads.
    turns = []
    for e in sorted(dict.fromkeys(events), key=lambda x: x[0]):
        if not turns or e[1] == "start" or (e[1] == "user" and turns[-1][-1][1] in ("abort", "end")):
            turns.append([])
        if not turns[-1] or e[1:] != turns[-1][-1][1:] or e[1] in ("files", "exit"):
            turns[-1].append(e)
    if skip_current_turn and turns and turns[-1][-1][1] not in ("end", "abort"):
        turns.pop()
    for turn in turns:
        prompts = [v for _, kind, v in turn if kind == "user"]
        if prompts and is_monitor_prompt(prompts[0]):
            continue
        yield from turn


def is_monitor_prompt(text):
    if re.match(r"(?i)^(?:请|使用|用|\s)*\[?\$project-session-monitor\b", text):
        return True
    marker = "[project-session-monitor]"
    text = text.lower()
    return text.startswith(marker) or (
        text.startswith(("automation:", "automation id:", "自动化任务", "定时任务"))
        and marker in text
    )


def collect(home, roots, until, scheduled=False, current=None):
    warnings = Counter()
    names = titles(home)
    data, events = {}, defaultdict(list)
    for folder in ("sessions", "archived_sessions"):
        base = home / folder
        if not base.is_dir():
            if folder == "sessions":
                warnings["missing_sessions"] += 1
            continue
        def failed(_):
            warnings["directory_errors"] += 1
        for root, _, files in os.walk(base, onerror=failed):
            for filename in files:
                if not filename.endswith(".jsonl"):
                    continue
                path = Path(root) / filename
                try:
                    if path.is_symlink():
                        continue
                    with path.open("rb") as f:
                        first = json.loads(f.readline())
                        if first.get("type") != "session_meta":
                            warnings["missing_metadata"] += 1
                            continue
                        m = first["payload"]
                        cwd = m.get("cwd")
                        if not cwd or not os.path.isabs(cwd):
                            warnings["unknown_directory"] += 1
                            continue
                        cwd = canonical(cwd)
                        if cwd not in roots:
                            continue
                        sid = str(m.get("id") or m.get("session_id") or "")
                        if not sid:
                            warnings["missing_id"] += 1
                            continue
                        if scheduled and sid == current:
                            continue
                        child, parent = child_info(m)
                        git = m.get("git") or {}
                        data[sid] = dict(child=child, parent=parent, cwd=cwd,
                                         title=clip(clean(names.get(sid, "")), 64),
                                         branch=clip(redact(str(git.get("branch") or "")), 64))
                        events[sid].extend(read_events(f, cwd, until, warnings))
                except (AttributeError, ValueError, TypeError, OSError, KeyError, RecursionError):
                    warnings["unreadable_logs"] += 1
    groups = defaultdict(list)
    for sid, meta in data.items():
        chain, root = set(), sid
        while root in data and data[root]["child"] and root not in chain:
            chain.add(root)
            root = data[root]["parent"]
        if root not in data or root in chain:
            if not (scheduled and root == current):
                warnings["orphan_children"] += 1
            continue
        rows = list(filtered(events[sid], skip_current_turn=(sid == current)))
        if rows:
            groups[root].append((sid, meta, rows))
    return groups, dict(warnings)
