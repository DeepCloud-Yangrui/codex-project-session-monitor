"""V1.2 behavior on synthetic, project-local data only."""

import json
from pathlib import Path

from test_monitor import SandboxCase, event, write
from test_topics import topic, notes
from coordination import apply_review, archive, change_status, initial
from overview import overview
from relations import review_records


def link(a="a", b="b", kind="依赖", category="接口", confirmed=True, **extras):
    return dict(
        a=a + "/task",
        b=b + "/task",
        kind=kind,
        category=category,
        confirmed=confirmed,
        title="导出预设",
        advice="核对导出条件",
        evidence=["需提供参数", "等待预设"],
        blocking=kind == "依赖",
        **extras,
    )


def fixture():
    sessions = {}
    for i, sid in enumerate("abcd"):
        t = {
            "title": "视频预设",
            "points": {"关键决策": f"画幅 {i+1}", "核心需求": "交付预设"},
            "source": {"at": "2026-01-01", "thread": sid, "turn": 1},
            "status": "进行中",
            "change": "",
        }
        sessions[sid] = dict(
            topics={"task": t},
            last="2026-01-01",
            summary={"task": "会话" + sid},
            branch="main" if sid != "d" else "dev",
            workspace=sid,
        )
    return dict(sessions=sessions, until=1750000000, project="test")


class CoordinationTests(SandboxCase):
    def save_topics(self, data):
        version = self.call("--topics")["snapshot"]
        return self.call("--topics", "--save", version, stdin=data)

    def test_candidates_are_not_risks_and_review_is_incremental(self):
        tree, db = fixture(), initial()
        records = list(review_records(tree, db))
        pairs = [r["candidate"] for r in records if "candidate" in r]
        self.assertEqual(len(pairs), 6)
        self.assertTrue(all("工作树或分支不同" in pair["signals"] for pair in pairs))
        self.assertFalse(overview(tree, db)["risks"])
        apply_review(
            db,
            tree,
            {
                "modules": {"a/task": "视频", "b/task": "视频"},
                "links": [link(kind="相关", category="分工协作")],
            },
            "t",
        )
        self.assertFalse(overview(tree, db)["risks"])
        self.assertEqual(len(overview(tree, db)["modules"]["视频"]), 2)
        self.assertFalse(any("candidate" in row for row in review_records(tree, db)))
        self.assertTrue(any("candidate" in row for row in review_records(tree, db, True)))
        tree["sessions"]["c"]["topics"]["task"]["title"] = "新标题"
        self.assertEqual(sum("candidate" in row for row in review_records(tree, db)), 3)

    def test_verified_cycles_and_impact_do_not_count_potential_edges(self):
        tree, db = fixture(), initial()
        items = [link(), link("b", "a"), link("b", "c"), link("c", "d", confirmed=False)]
        apply_review(db, tree, {"links": items}, "t")
        out = overview(tree, db)
        self.assertEqual(len(out["cycles"]), 1)
        self.assertEqual(len(out["cycles"][0]), 2)
        self.assertEqual(out["risks"][0]["priority"], "P0")
        self.assertEqual(len(out["risks"][0]["affected"]), 2)
        self.assertNotIn(3, out["risks"][0]["affected"])
        items[1]["blocking"] = False
        apply_review(db, tree, {"links": [items[1]]}, "t2")
        self.assertFalse(overview(tree, db)["cycles"])
        self.assertEqual(db["risks"]["D-002"]["status"], "已解决")

    def test_dismissal_stable_id_new_evidence_and_retirement(self):
        tree, db = fixture(), initial()
        item = link("b", "a", "冲突", "业务规则", prompts=["给 b", "给 a"])
        apply_review(db, tree, {"links": [item]}, "1")
        edge = next(iter(db["links"].values()))
        self.assertEqual(edge["prompts"][0], "给 a")
        change_status(db, "C-001", "非冲突", "分支不同", "2", user=True)
        changed = link(kind="冲突", category="业务规则")
        changed["title"] = "另一个说法"
        apply_review(db, tree, {"links": [changed]}, "3")
        self.assertFalse(overview(tree, db)["links"])
        self.assertEqual(db["risks"]["C-001"]["status"], "非冲突")
        tree["sessions"]["a"]["topics"]["task"]["points"]["关键决策"] = "同一分支决定 4∶3"
        archive(db, tree, [], [])
        changed["evidence"] = ["主线改为 4∶3", "主线仍为竖屏"]
        apply_review(db, tree, {"links": [changed]}, "4")
        self.assertEqual(list(db["risks"]), ["C-001"])
        self.assertEqual(db["risks"]["C-001"]["status"], "重新出现")
        apply_review(db, tree, {"links": [], "retire": {edge["id"]: "两端已统一"}}, "5")
        self.assertFalse(overview(tree, db)["links"])
        self.assertEqual(db["risks"]["C-001"]["status"], "已解决")

    def test_recurrent_block_and_stale_evidence(self):
        tree, db = fixture(), initial()
        apply_review(db, tree, {"links": [link()]}, "1")
        topic_a = tree["sessions"]["a"]["topics"]["task"]
        topic_a["status"] = "已完成"
        archive(db, tree, [], [])
        self.assertTrue(overview(tree, db)["links"][0]["stale"])
        self.assertFalse(overview(tree, db)["risks"][0]["affected"])
        with self.assertRaises(ValueError):
            apply_review(db, tree, {"links": []}, "2")
        apply_review(db, tree, {"links": [dict(link(), blocking=False)]}, "3")
        with self.assertRaises(ValueError):
            change_status(db, "D-001", "处理中", "重开", "4", user=True)
        topic_a["status"] = "进行中"
        archive(db, tree, [], [])
        apply_review(db, tree, {"links": [link()]}, "5")
        self.assertEqual(db["risks"]["D-001"]["status"], "重新出现")
        self.assertTrue(overview(tree, db)["risks"][0]["affected"])

    def test_cli_risk_updates_do_not_consume_log_progress(self):
        files = {}
        for sid in ("a", "b"):
            files[sid] = self.log(sid, event("user_message", message="接口设计"))
        output = self.save_topics({sid: notes(topic("task", "导出预设")) for sid in files})
        directory = Path(output["overview"]).parent
        baseline = self.call("--tree", "all")
        for name in [
            "relationships.json",
            "risks.json",
            "risk_history.json",
            "项目总览.html",
            "跨会话关联报告.md",
            "风险清单.md",
        ]:
            self.assertTrue((directory / name).is_file())
        version = self.call("--review")["version"]
        dup = link(kind="重复", category="部分重叠", confirmed=False)
        reply = self.call("--apply-review", version, stdin={"links": [dup]})
        self.assertEqual(reply["active"], ["R-001"])
        self.call("--apply-review", version, stdin={"links": []}, code=1)
        old = self.call("--review")["version"]
        write(files["a"], event("user_message", 0, message="新进展"))
        self.call("--risk", "R-001", "--status", "已忽略", stdin="分工已核对")
        self.assertEqual(self.call("--tree", "all"), baseline)
        self.assertEqual(self.call("--topics")["changed"], 1)
        self.assertEqual(self.call("--risk", "R-001")["status"], "已忽略")
        self.assertEqual(self.call("--risk", "R-001")["note"], "分工已核对")
        self.assertEqual(self.call("--overview")["links"], [])
        self.call("--apply-review", old, stdin={"links": []}, code=1)
        (directory / "risks.json").write_text("{}", encoding="utf8")
        self.call("--overview", code=1)

    def test_custom_prompts_survive_manual_notes_and_unchanged_review(self):
        tree, db = fixture(), initial()
        item = link(kind="冲突", category="接口定义", prompts=["请核对参数名。", "请核对调用处。"])
        apply_review(db, tree, {"links": [item]}, "1")
        change_status(db, "C-001", "处理中", "明天对齐接口", "2", user=True)
        count = len(db["history"])
        archive(db, tree, [], [])
        apply_review(db, tree, {"links": [item]}, "3")
        self.assertEqual(len(db["history"]), count)
        card = overview(tree, db)["risks"][0]
        self.assertEqual(card["status"], "处理中")
        for original, actual in zip(item["prompts"], card["prompts"]):
            self.assertIn(original, actual)
            self.assertIn("明天对齐接口", actual)

    def test_review_pages_are_complete_and_versioned(self):
        submissions = {}
        for i in range(15):
            sid = f"session-{i}"
            self.log(sid, event("user_message", message="参数核对"))
            submissions[sid] = notes(topic("task", "导出预设"))
        self.save_topics(submissions)
        first = self.call("--review", "--full-review")
        self.assertGreater(first["pages"], 1)
        records = list(first["untrusted_records"])
        for page in range(2, first["pages"] + 1):
            more = self.call(
                "--review", "--full-review", "--page", str(page), "--snapshot", first["version"]
            )
            records.extend(more["untrusted_records"])
        self.assertEqual(sum("topic" in r for r in records), 15)
        self.assertEqual(sum("candidate" in r for r in records), 105)
        self.call("--apply-review", first["version"], stdin={"links": []})
        self.call("--review", "--full-review", "--page", "2", "--snapshot", first["version"], code=1)

    def test_file_risk_and_read_only_integrity(self):
        patch = event("patch_apply_end", 3, success=True, changes={"demo.py": {}})
        for sid in ("a", "b"):
            self.log(sid, event("task_started", 5), patch)
        output = self.save_topics({sid: notes(topic()) for sid in ("a", "b")})
        self.assertEqual(self.call("--risk", "F-001")["kind"], "文件")
        self.save_topics({})
        self.assertEqual(len(self.call("--overview")["risks"]), 1)
        root = Path(output["overview"]).parent
        original = {p: p.read_bytes() for p in root.iterdir() if p.is_file()}
        version = self.call("--review")["version"]
        self.call("--apply-review", version, stdin={"links": [link("a", "a")]}, code=1)
        self.call("--apply-review", version, stdin={"links": [link("x", "y")]}, code=1)
        self.assertEqual(original, {p: p.read_bytes() for p in original})

    def test_v11_upgrade_and_escaped_prompts(self):
        for sid in ("a", "b"):
            self.log(sid, event("task_started", 5))
        saved = self.save_topics({sid: notes(topic("task", "登录")) for sid in ("a", "b")})
        directory = Path(saved["overview"]).parent
        state = json.loads((directory / "state.json").read_text(encoding="utf8"))
        state.pop("coordination_digest")
        (directory / "state.json").write_text(json.dumps(state), encoding="utf8")
        for name in [
            "relationships.json",
            "risks.json",
            "risk_history.json",
            "项目总览.html",
            "跨会话关联报告.md",
            "风险清单.md",
        ]:
            (directory / name).unlink()
        version = self.call("--review", "--full-review")["version"]
        existing = directory / "风险清单.md"
        existing.write_text("私人笔记", encoding="utf8")
        self.call("--apply-review", version, stdin={"links": []}, code=1)
        self.assertEqual(existing.read_text(encoding="utf8"), "私人笔记")
        existing.unlink()
        edge = link(
            kind="冲突", category="技术选型", prompts=["核对 token=fakeSECRET", "</script><img src=x>"]
        )
        result = self.call("--apply-review", version, stdin={"links": [edge]})
        page = Path(result["overview"]).read_text(encoding="utf8")
        self.assertNotIn("</script><img", page)
        self.assertNotIn("fakeSECRET", page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertTrue(Path(saved["report"]).exists())
        self.assertEqual(self.call("--topics")["changed"], 0)
