import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch, Mock

import growth as g
import rulelens_service as s
from rulelens_engine import simulate
from policy_lab import impact_table


class GrowthTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db = patch.object(s, "DB", Path(directory.name) / "growth.db")
        db.start()
        self.addCleanup(db.stop)
        s.init()

    def test_ownership_history_and_deletion(self):
        def student(action="growth_history", **kw):
            return s.dispatch(action,kw,"student","test")
        with self.assertRaises(PermissionError):
            s.dispatch("growth_history",{},"admin","test")
        with self.assertRaises(ValueError):
            student("growth_save",profile=g.SAMPLE)
        for invalid in (-1, float("nan"), True, 120):
            with self.assertRaises(ValueError):
                student("growth_save",profile={"moral":invalid}, consent=True)
        for i in range(22):
            student("growth_save", profile=g.SAMPLE, goals=str(i),consent=True,
                    revision=(student() or [{}])[0].get("revision"))
        self.assertEqual(len(student()),20)
        self.assertEqual(student()[0]["goals"],"21")
        with self.assertRaises(ValueError):
            student("growth_delete",revision=1)
        self.assertFalse(s.dispatch("growth_history",{},"student","other"))
        student("growth_delete",revision=student()[0]["revision"])
        self.assertFalse(student())

    def test_deadline_review_and_duplicate(self):
        policy = g.examples()[1]["policy"]
        today = date.today()
        def publish(day):
            return s.dispatch("publish",{"policy":policy,"confirm":True,"deadline":day.isoformat()},"admin","admin")["id"]
        with self.assertRaises(ValueError):
            publish(today-timedelta(days=1))
        i = publish(today)
        self.assertEqual(len(s.dispatch("catalog",{},"student","alex")),1)
        data = {"id":i,"profile":g.SAMPLE,"proof_texts":{"a":"成绩单\n绩点3.6","b":"申请表\n模拟"}}
        s.dispatch("submit",data,"student","alex")
        with self.assertRaises(ValueError):
            s.dispatch("submit",data,"student","alex")
        view = s.dispatch("applications",{},"teacher","t")[0]
        self.assertEqual(json.loads(view["review"]),{"核对材料":policy["materials"],"已比较字段":["绩点"]})
        with patch.object(s,"datetime") as dt:
            dt.now.return_value.date.return_value=today+timedelta(days=1)
            with self.assertRaisesRegex(ValueError,"截止"):
                s.dispatch("submit",data,"student","bob")

    def test_matched_targets_and_ranking(self):
        feed = g.discover(g.examples(),{"profile":g.SAMPLE})
        self.assertEqual(feed[0]["id"],-2)
        self.assertEqual(g.nearest_targets(g.examples()[0]["policy"],g.SAMPLE),{"moral":40})
        strict = g.compile_local("绩点高于3.5。")
        self.assertEqual(g.nearest_targets(strict,{"gpa":3}),{"gpa":3.51})
        impossible = g.compile_local("绩点高于3.5。绩点低于3。")
        self.assertIsNone(g.nearest_targets(impossible,{"gpa":3})["gpa"])
        catalog = g.examples()
        catalog[1]["due"] = (date.today()-timedelta(days=1)).isoformat()
        self.assertEqual(g.discover(catalog,{"profile":g.SAMPLE})[-1]["id"],-2)
        self.assertEqual(g.discover(g.examples(),{"goals":"创新项目"})[0]["id"],-3)

    def test_material_conflicts_and_model(self):
        p = g.examples()[1]["policy"]
        self.assertEqual(g.extract_fields("德育排名前8%，专业排名在前17%"),{"moral":{8},"rank":{17}})
        self.assertFalse(g.extract_fields("排名第6名，排名4名"))
        docs = {"a":"申请表\n需提交成绩单", "b":"成绩单 绩点3.5 绩点3.6"}
        r = g.material_agent(p,docs)
        self.assertEqual(r["matches"]["成绩单"],["b"])
        self.assertIsNone(g.form_agent(p,g.SAMPLE,"",r)["gpa"][0])
        self.assertFalse(g.review_agent(p,g.SAMPLE,r)["ready"])
        self.assertEqual(g.read_material("a.png",b"data",lambda _: "ocr"),"ocr")
        model = Mock()
        model.invoke.return_value = '["成绩单","无中生有的证据"]'
        self.assertFalse(g.suggest_proof(model,p,docs,{"matches":{}}))
        model.invoke.return_value = '["成绩单","绩点3.5"]'
        self.assertEqual(len(g.suggest_proof(model,p,docs,{"matches":{}})),1)
        model.invoke.return_value = "99"
        self.assertFalse(g.search_agent("无关业务",g.examples(),model))

    def test_students_counts_and_cells(self):
        p = g.examples()[1]["policy"]
        q = g.compile_local("绩点不低于3。")
        trial = simulate(p,q,500,True)
        rows = trial["students"]
        self.assertEqual(sum(s["旧版"]=="pass" for s in rows),trial["old"])
        self.assertEqual(sum(s["资格变化"]=="新增符合" for s in rows),trial["gained"])
        colleges,cells = impact_table(rows,1)
        self.assertEqual(sum(c["样本"] for c in cells),500)
        self.assertEqual(len(colleges),5)
        self.assertFalse(impact_table(rows,500)[1])

    def test_bench(self):
        cases=json.loads(Path(__file__).with_name("competition_cases.json").read_text("utf-8"))
        for row in g.benchmark(cases) + g.workflow_benchmark():
            self.assertEqual(row["结果"],"一致",row)
        with self.assertRaises(ValueError):
            g.benchmark([])

