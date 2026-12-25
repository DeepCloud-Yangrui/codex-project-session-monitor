"""End-to-end checks using only temporary synthetic transcripts."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from session_state import hint
from privacy import clean


def event(kind, age=5, **data):
    return {"timestamp": datetime.fromtimestamp(time.time()-age, timezone.utc).isoformat(),
            "type": "event_msg", "payload": {"type": kind, **data}}


def write(path, *events):
    with path.open("a", encoding="utf-8") as f:
        for item in events:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")


def summary(status="进行中"):
    return dict(task="修复登录", status=status, progress="增加表单校验", next="跑回归测试")


class SandboxCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.project = self.base/"a"/"demo"
        self.home = self.base/"codex"
        self.out = self.base/"output"
        self.project.mkdir(parents=True)
        (self.home/"sessions").mkdir(parents=True)

    def log(self, sid, *events, project=None, parent=None, archived=False):
        folder = self.home/("archived_sessions" if archived else "sessions")
        folder.mkdir(exist_ok=True)
        path = folder/(sid + ".jsonl")
        m = dict(id=sid, session_id=parent or sid, cwd=str(project or self.project))
        if parent:
            m["source"] = {"subagent": {"thread_spawn": {"parent_thread_id": parent}}}
        write(path, dict(type="session_meta", payload=m), *events)
        return path

    def call(self, *args, stdin=None, code=0, current="runner"):
        cmd = [sys.executable, "-B", "-X", "utf8", str(SCRIPTS/"monitor.py"), "--project", str(self.project),
               "--root", str(self.out), "--codex-home", str(self.home), *args]
        payload = stdin if isinstance(stdin, str) else json.dumps(stdin)
        p = subprocess.run(cmd, capture_output=True, encoding="utf8", input=payload,
                           env={**os.environ, "CODEX_THREAD_ID": current})
        self.assertEqual(p.returncode, code, p.stderr)
        return json.loads(p.stdout) if p.stdout else None

class MonitorTests(SandboxCase):
    def test_same_name_not_same_project_and_archived_duplicate(self):
        other = self.base/"b"/"demo"
        other.mkdir(parents=True)
        self.log("foreign", event("user_message", message="FOREIGN"), project=other)
        self.log("inside", event("user_message", message="nested"), project=self.project/"sub")
        f = self.log("one", event("user_message", message="login"))
        (self.home/"archived_sessions").mkdir()
        shutil.copy(f, self.home/"archived_sessions"/f.name)
        self.log("two", event("turn_aborted"), archived=True)
        a = self.call()
        self.assertEqual(a["total"], 2)
        self.assertNotIn("FOREIGN", str(a))
        self.assertEqual({r["id"] for r in a["untrusted_sessions"]}, {"one", "two"})
        self.assertFalse(self.out.exists())

    def test_subagent_and_duplicate_events(self):
        self.log("main", event("task_started", 15),
                 event("item_completed", 14, item={"type": "UserMessage", "content": [{"type": "text", "text": "test"}]}),
                 event("user_message", 13, message="test"),
                 event("agent_message", 12, phase="commentary", message="working"))
        self.log("sub", event("task_complete", last_agent_message="已完成"), parent="main")
        self.log("nested", event("task_complete", last_agent_message="已完成"), parent="sub")
        self.log("orphan", event("task_started"), parent="missing")
        a = self.call()
        self.assertEqual(a["total"], 1)
        self.assertEqual(a["warnings"]["orphan_children"], 1)
        row = a["untrusted_sessions"][0]
        self.assertEqual((row["child_count"], row["status_hint"], len(row["excerpts"])), (2, "进行中", 2))

    def test_cross_day_incremental_and_replay(self):
        f = self.log("a", event("user_message", 90000, message="request"),
                     event("agent_message", phase="commentary", message="checking"))
        a = self.call()
        self.assertEqual(a["untrusted_sessions"][0]["task_hint"], "request")
        b = self.call("--save", a["snapshot"], stdin={"a": summary()})
        self.assertEqual(b["changed"], 1)
        self.assertIn("增加表单校验", Path(b["report"]).read_text(encoding="utf8"))
        self.call("--save", a["snapshot"], stdin={"a": summary()}, code=2)
        c = self.call()
        self.assertEqual(c["changed"], 0)
        d = self.call("--save", c["snapshot"], stdin={})
        self.assertIn("没有新增进展", Path(d["report"]).read_text(encoding="utf8"))
        self.assertEqual(len(list(self.out.glob("*/*/*.md"))), 2)
        write(f, event("task_complete", 0, last_agent_message="测试通过"))
        e = self.call()
        self.assertEqual(e["changed"], 1)
        self.assertEqual(e["untrusted_sessions"][0]["status_hint"], "已完成")
        self.assertIsNone(self.call("--hours", "2")["snapshot"])
        self.assertEqual(self.call()["changed"], 1)

    def test_no_self_reporting(self):
        self.log("runner", event("task_started"), event("user_message", 4, message="run"))
        self.log("auto", event("user_message", message="[project-session-monitor] scheduled"))
        self.log("link", event("user_message", message="[$project-session-monitor](SKILL.md) 查看进度"))
        self.log("wrapped", event("user_message", message="Automation: 每半小时\n[project-session-monitor] 查看进度"))
        self.log("manual", event("task_started", 70), event("user_message", 65, message="first"),
                 event("task_complete", 60, last_agent_message="已完成"),
                 event("task_started", 40), event("user_message", 39, message="$project-session-monitor 汇总"))
        a = self.call("--scheduled")
        self.assertEqual(a["total"], 1)
        self.assertEqual(a["untrusted_sessions"][0]["task_hint"], "first")

    def test_title_edit_is_not_progress_and_private_title_never_archived(self):
        self.log("main", event("user_message", message="开发登录"))
        index = self.home/"session_index.jsonl"
        write(index, {"id": "main", "thread_name": "account = mock.person"})
        a = self.call()
        self.assertIn("mock.person", str(a))
        result = self.call("--save", a["snapshot"], stdin={"main": summary()})
        self.assertNotIn("mock.person", Path(result["report"]).read_text(encoding="utf8"))
        write(index, {"id": "main", "thread_name": "renamed"})
        self.assertEqual(self.call()["changed"], 0)

    def test_legacy_evidence(self):
        self.log("a", event("patch_apply_end", 20, success=True, changes={"a.txt": {}}),
                 event("exec_command_end", exit_code=2, stdout="private"))
        row = self.call()["untrusted_sessions"][0]
        self.assertEqual(row["files"], ["a.txt"])
        self.assertEqual(row["exit_codes"], ["2"])
        self.assertNotIn("private", str(row))

    def test_stale_turn_and_history(self):
        self.log("stale", event("task_started", 4000))
        self.log("older", event("task_started", 120000))
        self.assertEqual(self.call()["untrusted_sessions"][0]["status_hint"], "状态待确认")
        self.assertEqual(self.call("--all")["total"], 2)
        self.assertEqual(self.call("--hours", "1")["total"], 0)

    def test_partial_log_blocks_state_and_race(self):
        f = self.log("test", event("task_started"))
        token = self.call()["snapshot"]
        self.call("--save", token, stdin={}, code=1)
        write(f, event("task_complete", 2, last_agent_message="补录"))
        self.call("--save", token, stdin={"test": summary()}, code=2)
        with f.open("a", encoding="utf8") as out:
            out.write("{")
        result = self.call(code=2)
        self.assertIsNone(result["snapshot"])
        self.assertTrue(result["warnings"])
        self.assertFalse(self.out.exists())

    def test_change_overlap_and_no_tool_output(self):
        for sid in ["a", "b"]:
            self.log(sid, event("item_completed", 10, item=dict(type="FileChange", status="completed",
                     changes={"lib/demo.py": {"unified_diff": "PRIVATE_OUTPUT"}})),
                     event("item_completed", item=dict(type="CommandExecution", exit_code=1,
                     aggregated_output="PRIVATE_OUTPUT", command=["PRIVATE_OUTPUT"])))
        a = self.call()
        self.assertEqual(a["conflicts"][0]["threads"], ["a", "b"])
        self.assertNotIn("PRIVATE_OUTPUT", str(a))
        self.assertNotEqual(a["untrusted_sessions"][0]["status_hint"], "受阻")

    def test_scrub_before_save_and_markdown(self):
        self.log("one", event("user_message", message="token=abcxyz123 test@example.org"))
        a = self.call()
        self.assertNotIn("abcxyz123", str(a))
        self.assertNotIn("example.org", str(a))
        data = dict(summary(), task="a|b", progress="已清理 password=abcxyz123")
        self.call("--save", a["snapshot"], stdin={"one":data})
        for path in self.out.rglob("*"):
            if path.is_file():
                self.assertNotIn("abcxyz123", path.read_text(encoding="utf8"))
        self.assertIn(r"a\|b", next(self.out.glob("*/*/*.md")).read_text(encoding="utf8"))
        self.assertNotIn("sensitive", clean("我的密码是sensitive"))

    def test_state_hints(self):
        for text, state in [("请提供数据", "等待用户"), ("仍无法连接", "受阻"), ("尚未测试", "等待验证"),
                            ("已完成", "已完成"), ("", "状态待确认")]:
            self.assertEqual(hint([(1, "end", text)], 10000, 60), state)
        self.assertEqual(hint([(1, "abort", "")], 90, 60), "已中断")

    @unittest.skipUnless(shutil.which("git"), "Git is optional")
    def test_only_confirmed_worktrees(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.project), *args], check=True, capture_output=True)
        git("init", "-q")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgSign=false",
            "commit", "--allow-empty", "-m", "fixture")
        work = self.base/"work"
        git("worktree", "add", "--detach", str(work))
        self.log("main", event("task_started"))
        self.log("other", event("task_started"), project=work)
        self.assertEqual(self.call()["total"], 1)
        self.assertEqual(self.call("--include-worktrees")["total"], 2)


if __name__ == "__main__":
    unittest.main()
