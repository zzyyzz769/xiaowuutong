from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import rulelens_service as rs
from campus_advisor import advisor_probe, published_reply
from growth import examples, form_agent, review_agent


class AdvisorTests(unittest.TestCase):
    def setUp(self):
        self.entry = dict(examples()[1], id=1, due="2099-02-01")
        self.catalog = [self.entry]

    def ask(self, text, last=None):
        return published_reply(text, self.catalog,
            {"retrieval_mode":"policy", "sources":[last["source"]]} if last else None)

    def test_context_and_invalid_edits(self):
        first = self.ask("专业排名前17%，绩点3.4，无挂科，能申请学业奖学金吗")
        self.assertIn("相差 0.1",first["answer"])
        second = self.ask("那绩点改为3.6呢？",first)
        self.assertEqual(second["status"],"pass")
        third = self.ask("那需要哪些材料？",second)
        self.assertIn("成绩单、申请表",third["answer"])
        self.assertEqual(third["source"]["inputs"],{"rank":17,"gpa":3.6,"failed":0})
        self.assertEqual(self.ask("如果挂了一门呢？", third)["status"], "fail")
        self.assertEqual(self.ask("那绩点9呢？", third)["status"], "unknown")
        self.assertEqual(self.ask("排名第5名呢？", third)["status"], "unknown")
        self.assertIn("2099-02-01",self.ask("最晚几号？",third)["answer"])
        self.assertIsNone(self.ask("那转专业呢？",third))
        self.entry["id"] = 2
        self.assertIsNone(self.ask("那条件呢？",third))

    def test_ambiguous_names_and_unavailable_data(self):
        self.assertIsNone(self.ask("国家奖学金需要哪些材料"))
        self.assertIsNone(self.ask("学业奖学金有多少名额？"))
        self.assertIsNone(self.ask("按手册怎么申请奖学金？"))
        self.assertEqual(self.ask("绩点3.8，能申请学业奖学金吗")["status"],"unknown")
        self.entry["due"] = "2000-01-01"
        self.assertIn("已截止",self.ask("如何办理学业奖学金")["answer"])
        self.catalog.append(dict(self.entry,id=2,title="励志奖学金"))
        self.assertEqual(self.ask("怎么申请奖学金")["source"]["candidates"],[1,2])
        self.assertEqual(self.ask("怎么申请学业奖学金")["source"]["policy_id"],1)

    def test_demo_label_does_not_block_normal_name_or_followup(self):
        self.entry["title"] = "校级奖学金（演示）"
        first = self.ask("我绩点3.4，专业排名前17%，无挂科，能申请校级奖学金吗？")
        self.assertIn("相差 0.1", first["answer"])
        self.assertIn("（演示）", first["answer"])
        second = self.ask("那绩点3.6呢？", first)
        self.assertEqual(second["status"], "pass")
        self.assertEqual(second["source"]["inputs"], {"rank":17, "gpa":3.6, "failed":0})
        self.assertIsNone(self.ask("国家奖学金怎么申请？"))

    def test_prefill_keeps_conflicts_visible(self):
        policy = self.entry["policy"]
        docs = {"matches":{}, "readings":{"gpa":[3.5]}}
        draft = form_agent(policy,{}, "", docs, {"gpa":3.6})
        self.assertEqual(draft["gpa"],(3.6,"校务问答"))
        review = review_agent(policy, {k:v[0] for k,v in draft.items()}, docs)
        self.assertIn("绩点", review["conflicts"])
        self.assertFalse(review["ready"])

    def test_synthetic_boundaries(self):
        rows = advisor_probe()["样本"]
        self.assertEqual(len({r["问题"] for r in rows}),500)
        self.assertEqual({r["预期"] for r in rows},{"pass","fail","unknown"})
        self.assertEqual([r for r in rows if r["结果"]!="一致"][:2],[])


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = patch.object(rs,"DB",Path(folder.name)/"cases.db")
        db.start()
        self.addCleanup(db.stop)
        rs.init()
        self.policy = examples()[1]["policy"]
        self.pid = rs.dispatch("publish",{"policy":self.policy,"confirm":True},"admin","manager")["id"]
        self.data = {"id":self.pid, "profile":{"gpa":3.5,"rank":17,"failed":0},
                     "proof_texts":{"a":"成绩单\n绩点3.5","b":"申请表\n校内模拟"}}
        self.original = self.student("submit",self.data)["id"]

    def student(self, action, data=None):
        return rs.dispatch(action,data or {},"student","alex")

    def reject(self):
        rs.dispatch("approve",{"id":self.original,"accept":False,"note":"补交盖章成绩单"},"teacher","t")

    def test_resubmit_with_history(self):
        with self.assertRaisesRegex(ValueError,"退回原因"):
            rs.dispatch("approve",{"id":self.original,"accept":False,"note":" "},"teacher","t")
        self.assertTrue(rs.dispatch("inbox",{},"teacher","t")[0]["can_review"])
        self.reject()
        rs.init()
        self.assertTrue(self.student("inbox")[0]["can_correct"])
        data = dict(self.data, original=self.original)
        new = self.student("submit",data)["id"]
        current, old = self.student("inbox")
        self.assertEqual(current["original"],self.original)
        self.assertEqual(old["revised"],new)
        self.assertFalse(old["can_correct"])
        for stage, role in enumerate(["teacher","admin"]):
            rs.dispatch("approve",{"id":new,"stage":stage,"accept":True,"note":"已核对"},role,role)
        self.assertEqual(len(self.student("detail",{"id":new})["history"]),2)
        self.assertEqual(self.student("detail",{"id":self.original})["history"][0]["note"],"补交盖章成绩单")
        with self.assertRaises(ValueError):
            self.student("submit",data)

    def test_other_users_and_replaced_versions(self):
        self.reject()
        self.assertEqual(rs.dispatch("inbox",{},"student","b"),[])
        with self.assertRaises(PermissionError):
            rs.dispatch("detail",{"id":self.original},"student","b")
        with self.assertRaises(ValueError):
            rs.dispatch("submit",dict(self.data,original=self.original),"student","b")
        rs.dispatch("publish",{"policy":self.policy,"confirm":True,"previous_id":self.pid},"admin","m")
        self.assertFalse(self.student("inbox")[0]["can_correct"])
        with self.assertRaises(ValueError):
            self.student("submit",dict(self.data,original=self.original))

    def test_stale_review_cannot_advance_twice(self):
        data = {"id":self.original,"stage":0,"accept":True}
        rs.dispatch("approve",data,"teacher","t")
        with self.assertRaisesRegex(ValueError,"节点已变化"):
            rs.dispatch("approve",data,"admin","a")
        self.assertTrue(rs.dispatch("inbox",{},"admin","a")[0]["can_review"])
