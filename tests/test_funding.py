from concurrent.futures import ThreadPoolExecutor
from datetime import date,timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from campus_funding import GOALS, SAMPLE, analyze, preferences, propose, plan_body
from campus_access import fingerprint
from rulelens_engine import compile_local
import rulelens_service as svc


class Trial(unittest.TestCase):
    def test_trial_results(self):
        from campus_study import aggregate,HEADER,independently_check
        self.assertEqual(independently_check()["exact"],2430)
        data=HEADER+"\nS01,学生,查条件,85,34,1,1,1,1,是\nS02,学生,查条件,10,20,1,1,1,0,否"
        self.assertEqual(aggregate(data)[0]["中位节省秒数"],51)
        self.assertEqual(aggregate(HEADER),[])
        with self.assertRaises(ValueError):
            aggregate(data+"\nS01,学生,查条件,25,26,1,1,1,1,是")

    def setUp(self):
        tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        db=patch.object(svc,"DB",Path(tmp.name)/"review.db")
        db.start()
        self.addCleanup(db.stop)
        svc.init()
        self.ids=[]
        for i in (20,30):
            p=compile_local(plan_body(i,50,True),f"校内资助{i}")
            data=dict(policy=p,confirm=True,deadline=str(date.today()+timedelta(days=3)),
                      fund_source=fingerprint(p),confirm_fund=True,
                      fund=dict(budget=5000,unit=3000,group="春季",priority=GOALS[0]))
            self.ids.append(svc.dispatch("publish",data,"admin","admin")["id"])

    def submit(self,pid,student):
        d=dict(id=pid,profile={"rank":42,"hardship":1,"penalty":0},
               proof_texts={"a":"成绩单\n专业排名前42%","b":"申请表\n家庭经济困难，无处分"})
        ident=svc.dispatch("submit",d,"student",student)["id"]
        svc.dispatch("approve",dict(id=ident,accept=True),"teacher","teacher")
        return ident

    def final(self,i):
        try:
            svc.dispatch("approve",dict(id=i,accept=True,stage=1),"admin","admin")
            return True
        except ValueError:return False

    def test_concurrent_last_place(self):
        ids=[self.submit(self.ids[0],name) for name in ("a","b")]
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(self.final,ids)),1)
        self.assertEqual(sum(e["fund"]["used"] for e in svc.dispatch("catalog",{},"admin","admin")),1)

    def test_mutual_exclusion(self):
        a,b=[self.submit(pid,"s") for pid in self.ids]
        self.assertTrue(self.final(a))
        self.assertFalse(self.final(b))
        with self.assertRaises(ValueError):
            self.submit(self.ids[0],"s")

    def test_model_cannot_add_ids_or_decide(self):
        catalog=svc.dispatch("catalog",{},"student","s")
        class Fake:
            def invoke(self,q):return "[9999999]"
        r=analyze(SAMPLE,{},catalog,[],model=Fake())
        self.assertEqual(len(r["conflicts"]),1)
        self.assertEqual([e["status"] for e in r["rows"]],["pass","pass"])
        self.assertEqual(len(analyze(SAMPLE,{},catalog,[],today="2099-01-01")["rows"]),2)
        self.assertTrue(all(e["block"] for e in analyze(SAMPLE,{},catalog,[],today="2099-01-01")["rows"]))

    def test_budget(self):
        self.assertEqual(preferences("预算100万元，每人3000元，兼顾困难")["budget"],1000000)
        cases=propose("未来",13500,3000,500,20,55,True,"春季")
        for c in cases:
            self.assertEqual(c["covered"],4)
            self.assertEqual(c["spent"],12000)
            self.assertEqual(len(set(c["ids"])),4)
        with self.assertRaises(ValueError):
            propose("未来",13500,3000,500,70,55,True,"春季")

    def test_tampered_gate(self):
        p=compile_local(plan_body(30,55,True),"篡改")
        p["routes"][0]["ids"].pop()
        with self.assertRaises(ValueError):
            svc.dispatch("publish",dict(policy=p,confirm=True),"admin","admin")

