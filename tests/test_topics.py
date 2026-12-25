"""V1.1 contract checks. Synthetic evidence only, in isolated temporary directories."""
import json
import os
from pathlib import Path
from unittest.mock import patch

from test_monitor import SandboxCase, event, summary, write
from report_state import publish


def topic(key="login", title="登录", status="进行中", ref=1, **points):
    return dict(id=key, title=title, status=status, ref=ref, points=points or {"核心需求": "支持登录"})


def notes(*changes, status="进行中"):
    return {**summary(status), "topics": list(changes)}


class TopicTests(SandboxCase):
    def first(self, *args):
        return self.call("--topics", *args)

    def archive(self, a, data, *args, code=0):
        return self.call("--topics", *args, "--save", a["snapshot"], stdin=data, code=code)

    def tree(self, mode="all", *args):
        return self.call("--tree", mode, *args)["sessions"]

    def test_topics_persist_change_resolve_cancel_and_query(self):
        a = self.log("main", event("user_message", 100, message="设置导出选项"))
        self.log("other", event("user_message", 90, message="验证文档"))
        b = self.first("--scheduled")
        export = topic("size", "默认画幅", "等待用户", 待用户确认="横屏还是竖屏？", 核心需求="输出视频")
        sound = topic("sound", "音画同步", "受阻", 问题与阻塞="时长不一致")
        batch = topic("batch", "批量导出", 关键决策="默认一次一个")
        data = dict(main=notes(export, sound, batch, status="等待用户"),
                    other=notes(topic("doc", "文档", "已完成", 已完成="已校对"), status="已完成"))
        first = self.archive(b, data, "--scheduled")
        self.assertEqual(first["topic_changes"], 4)
        self.assertEqual([s["id"] for s in self.tree("todo")], ["main"])
        self.assertEqual(len(self.tree("session", "--session", "ain")[0]["topics"]), 3)
        self.call("--tree", "session", "--session", "none", code=1)
        write(a, event("user_message", 0, message="改用竖屏并发处理，撤销音频测试"))
        preview = self.first()
        records = preview["untrusted_records"]
        self.assertEqual(len([r for r in records if "prior_topic" in r]), 3)
        self.assertEqual(len([r for r in records if "evidence" in r]), 1)
        self.assertNotIn("设置导出选项", str([r for r in records if "evidence" in r]))
        next_data = notes(
            dict(id="size", ref=1, status="已完成", points={"关键决策": "竖屏"}),
            dict(id="batch", ref=1, title="并发导出", points={"关键决策": "默认两个"}),
            dict(id="sound", ref=1, status="已取消", points={"关键决策": "按要求撤销测试"}))
        saved = self.archive(preview, {"main": next_data})
        self.assertEqual(saved["tree_html"], first["tree_html"])
        self.assertIn("各会话当前情况", Path(saved["report"]).read_text(encoding="utf8"))
        self.assertIn("默认一次一个", Path(saved["tree_markdown"]).read_text(encoding="utf8"))
        changes = {t["id"]:t for t in self.tree("changes")[0]["topics"]}
        self.assertEqual({k:t["change"] for k,t in changes.items()},
                         {"size":"已解决", "batch":"已变更", "sound":"已取消"})
        self.assertNotIn("待用户确认", changes["size"]["points"])
        self.assertEqual(changes["batch"]["history"][0]["title"], "批量导出")
        self.assertEqual([t["id"] for t in self.tree("todo")[0]["topics"]], ["batch"])
        self.archive(self.first(), {})
        self.assertFalse(self.tree("changes"))
        self.assertEqual(len(self.tree()), 2)

    def test_paged_history_is_complete_and_consistent(self):
        records = []
        for i in range(15):
            records.extend([event("task_started", 120-i*3),
                            event("user_message", 119-i*3, message=f"目标{i:02d}"+"x"*950),
                            event("task_complete", 118-i*3, last_agent_message="已完成")])
        records.append(event("user_message", 30, message="a"*5000+"中间的决定"+"z"*6000))
        log = self.log("main", *records)
        one = self.first()
        self.assertGreater(one["pages"], 1)
        rows = one["untrusted_records"]
        write(log, event("agent_message", 0, message="下轮才到"))
        for page in range(2, one["pages"]+1):
            b = self.first("--page", str(page), "--snapshot", one["page_snapshot"])
            self.assertEqual(b["snapshot"], one["snapshot"])
            rows.extend(b["untrusted_records"])
        chunks = [r["evidence"] for r in rows if "evidence" in r]
        self.assertIn("中间的决定", str(chunks))
        for i in range(15):
            self.assertEqual(str(chunks).count(f"目标{i:02d}"), 1)
        self.assertNotIn("下轮才到", str(chunks))
        self.archive(one, {"main": notes(topic(ref=1, 关键决策="原方案"), topic(ref=3, 关键决策="新方案"))})
        self.assertIn("下轮才到", str(self.first()["untrusted_records"]))
        self.assertIn("原方案", str(self.tree()))

    def test_backfill_and_legacy_summary_upgrade(self):
        self.log("past", event("user_message", 120000, message="旧议题"), archived=True)
        self.log("live", event("user_message", message="当前任务"))
        prev = self.call()
        old = self.call("--save", prev["snapshot"], stdin={"live": summary()})
        # Recreate a pre-v1.1 state with no companion tree.
        state_file = Path(old["topic_tree"]).parent/"state.json"
        state = json.loads(state_file.read_text(encoding="utf8"))
        state.pop("topic_digest")
        state_file.write_text(json.dumps(state), encoding="utf8")
        for name in ("topic_tree","tree_html","tree_markdown"):
            Path(old[name]).unlink()
        self.assertEqual(self.first()["total"], 1)
        all_rows = self.first("--backfill")
        self.assertEqual(all_rows["changed"], 2)
        self.assertLessEqual(all_rows["since"], self.first("--all")["untrusted_records"][-1]["evidence"]["at"])
        result = self.archive(all_rows, dict(live=notes(topic()), past=notes(topic(status="已完成"), status="已完成")), "--backfill")
        self.assertIn("历史补录", Path(result["report"]).read_text(encoding="utf8"))
        self.assertTrue(Path(old["report"]).exists())
        self.assertEqual(len(self.tree()), 2)
        self.archive(self.first(), {})
        self.assertEqual(len(self.tree()), 2)
        self.assertFalse(self.tree("changes"))
        self.assertEqual(self.first("--backfill")["changed"], 0)

    def test_bad_evidence_and_corrupt_tree_prevent_save(self):
        self.log("s", event("task_started"))
        a = self.first()
        for bad in [topic(ref=2),topic(key="../../bad"),topic(status="??"),topic(杂项="新任务")]:
            self.archive(a, {"s": notes(bad)}, code=1)
        self.assertFalse(self.out.exists())
        result = self.archive(a, {"s": notes(topic())})
        Path(result["topic_tree"]).write_text("{}", encoding="utf8")
        self.call("--topics", code=1)

    def test_subagent_source_escaping_and_redaction(self):
        self.log("main", event("user_message", 120, message="never-copy-RAW"))
        self.log("sub", event("task_complete", 30, last_agent_message="测试完成"), parent="main")
        a = self.first()
        node = topic(title="</script><img onerror=alert(1)>", ref=2, 交付产物="token=mysecret 邮箱 a@example.org")
        result = self.archive(a, {"main": notes(node)})
        self.assertEqual(self.tree()[0]["topics"][0]["source"]["thread"], "sub")
        for name in ("tree_html","tree_markdown","topic_tree"):
            text = Path(result[name]).read_text(encoding="utf8")
            for raw in ("mysecret","a@example.org","never-copy-RAW"):
                self.assertNotIn(raw, text)
            if name == "topic_tree":
                self.assertEqual(json.loads(text)["sessions"]["main"]["topics"]["login"]["title"], node["title"])
            else:
                self.assertNotIn("</script><img", text)
        self.assertEqual(Path(result["tree_html"]).read_text(encoding="utf8").count("</script>"), 2)

    def test_late_insert_and_unchanged_patch(self):
        path = self.log("s", event("user_message", 20, message="原消息"))
        self.archive(self.first(), {"s": notes(topic())})
        write(path, event("task_started", 30))
        a = self.first()
        self.assertEqual(a["untrusted_records"][0]["coverage"], "记录有改写，重新核对")
        self.archive(a, {"s": notes(topic())})
        self.assertFalse(self.tree("changes"))

    def test_rollback_if_html_locked(self):
        old = self.out/"tree.json"
        self.out.mkdir()
        old.write_text("original", encoding="utf8")
        new = self.out/"new.md"
        html = self.out/"tree.html"
        replace = os.replace
        def fail(src, dst):
            if dst == html:
                raise PermissionError("file locked")
            replace(src, dst)
        with patch("report_state.os.replace", side_effect=fail):
            with self.assertRaises(PermissionError):
                publish(self.out, {old:"modified", new:"draft", html:"locked"})
        self.assertEqual(old.read_text(encoding="utf8"), "original")
        self.assertFalse(new.exists())
