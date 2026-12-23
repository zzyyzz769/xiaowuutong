import copy
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timedelta
from unittest.mock import patch

import rulelens_service as svc
from rulelens_engine import compile_local, evaluate, inspect, simulate
from campus_route import build
from campus_advisor import question_values, published_reply
from campus_funding import preferences,propose,impact
from campus_access import DEFAULT,stress,target
from campus_resilience import SHOCKS,experiment,council
from campus_action import schedule,windows_for,commit,reminders,CATEGORIES
from campus_hub import Hub
from policy_audit import challenge
from rag_core import CampusRAG


class Language(unittest.TestCase):
    def test_intents(self):
        for text,steps in [
            ("我想学剪辑，但不想组队，自己做作品就好",["learn"]),
            ("我不想约课，想找队友拍短片",["team","deliver"]),
            ("我想查奖学金申请进度，不要再申请了",["result"])]:
            self.assertEqual(build(text,"student")["steps"],steps)
        self.assertEqual(build("我有电脑，不需要机房，想学剪辑","student")["room"],"普通教室")
        plan=build("我是大二学生，没有电脑，想学剪辑，周末只有周六有空，不想组队，帮我安排接下来一个月的学习计划","student")
        self.assertEqual((plan["room"],plan["steps"]),("电脑机房",["learn"]))
        self.assertEqual(windows_for(plan["text"])[0],["周六"])

    def test_correction(self):
        for raw in ("我绩点三点六，专业前百分之十七，没挂科","我绩点不是3.4，是3.6，专业前17%，无挂科"):
            self.assertEqual(question_values(raw),dict(gpa=3.6,rank=17,failed=0))
        self.assertIsNone(question_values("绩点3.4，绩点3.6")["gpa"])
        self.assertIsNone(question_values("绩点不是3.6")["gpa"])
        cat=[dict(id=1,title="校级奖学金",policy=compile_local(svc.DEMO,"校级奖学金"))]
        prev=published_reply("绩点3.4，专业排名前17%，无挂科，怎么申请校级奖学金？",cat)
        next_reply=published_reply("绩点不是3.4，是3.6",cat,dict(retrieval_mode="policy",sources=[prev["source"]]))
        self.assertEqual(next_reply["status"],"pass")

    def test_money(self):
        for t in ("预算1,000,000元，每人3,000元","一共一百万元，一个人给三千块","预算100万元，每人0.3万"):
            r=preferences(t)
            self.assertEqual((r["budget"],r["unit"]),(1000000,3000))
        self.assertEqual(preferences("把预算减少二十万，保留困难学生的优先权")["delta"],-200000)
        self.assertTrue(preferences("预算5万，预算10万")["unclear"])

    def test_funding(self):
        p=propose("未来",800000,3000,1000,30,50,True,"春季")[1]
        x=impact(p,1000000)
        self.assertEqual((x["old"],x["now"],x["groups"]["困难"]),(312,266,[150,150]))
        self.assertEqual((len(x["changes"]),x["restore"],x["safe_unit"]),(46,136000,2564))
        self.assertTrue(all(e["样本"] not in p["ids"] for e in x["changes"]))


class Risk(unittest.TestCase):
    def test_kit(self):
        from campus_study import trial_kit,aggregate
        from io import BytesIO
        from zipfile import ZipFile
        with ZipFile(BytesIO(trial_kit())) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(aggregate(z.read("匿名记录.csv").decode("utf-8-sig")),[])

    def test_model_sort_is_bounded(self):
        from campus_resilience import agenda
        from io import BytesIO
        import json
        p=dict(debate=[dict(role="目标甲",lost=[61403],actions=["个人信息"]),dict(role="目标乙",lost=[],actions=[])])
        response=["目标乙","目标甲"]
        def fake(req,timeout):
            body=req.data.decode()
            self.assertNotIn("61403",body)
            self.assertNotIn("个人信息",json.loads(body)["messages"][1]["content"])
            return BytesIO(json.dumps(dict(choices=[dict(message=dict(content=json.dumps(response)))])).encode())
        config=dict(base="https://example.invalid",key="FAKE",model="local")
        self.assertEqual(agenda(p,config,fake),response)
        response[0]="更改预算"
        with self.assertRaises(ValueError):agenda(p,config,fake)

    def test_stress(self):
        p=compile_local(svc.DEMO,"校级奖学金")
        r=stress(simulate(p,p,1000,include_students=True)["students"],DEFAULT,7)
        a=target(r["plans"],40,80)
        saved=copy.deepcopy(r)
        for kind in SHOCKS:
            x=experiment(r,a,kind,10,80)
            self.assertEqual(len(council(x)),6)
            self.assertEqual(sum(t["before"][1]["ok"] for t in x["rows"]),x["stress"]["stepfree"])
            self.assertEqual(len(set(t["id"] for t in x["rows"])),40)
        x=experiment(r,a,SHOCKS[0],10,80)
        self.assertEqual((x["first"],x["stress"]["stepfree"],x["fix"]["cost"],x["fix"]["stepfree"]),(6,29,9,34))
        self.assertEqual(sum(t["lost"] for t in x["rows"]),5)
        self.assertTrue(experiment(r,a,SHOCKS[0],5,80)["ok"])
        self.assertFalse(experiment(r,a,SHOCKS[0],6,80)["ok"])
        self.assertIsNone(experiment(r,a,SHOCKS[0],30,100)["fix"])
        self.assertEqual(saved,r)

    def test_policy(self):
        source="平均学分绩点≥三点五。专业成绩排名前百分之二十。无不及格课程。需提供申请表和成绩单。审批流程：辅导员→学院。"
        original=compile_local(source,"虚构")
        self.assertFalse(inspect(original))
        self.assertTrue(all(r["evidence"] in source for r in original["rules"]))
        self.assertEqual(evaluate(original,dict(gpa=3.5,rank=20,failed=0))["status"],"pass")
        modified=compile_local(source.replace("三点五","三点七"),"修订")
        r=challenge(modified,original)
        self.assertTrue(any(e["before"]=="pass" and e["after"]=="fail" for e in r["changes"]))
        self.assertEqual(len(r["pairs"]),3)
        self.assertTrue(inspect(compile_local(source+"另需通过专家面试。")))
        self.assertTrue(inspect(compile_local("绩点至少3.5。绩点低于3。审批流程：学院。")))

    def test_source_check(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d,patch.object(svc,"DB",Path(d)/"s.db"):
            svc.init()
            for key in ["rules","steps","materials","unresolved"]:
                p=compile_local(svc.DEMO+("另需通过面试。" if key=="unresolved" else ""),"试验")
                if key=="rules":p[key][0]["value"]=1
                elif key=="steps":p[key]=["管理员"]
                else:p[key]=[]
                with self.assertRaises(ValueError):
                    svc.dispatch("publish",dict(policy=p,confirm=True),"admin","admin")
            self.assertFalse(svc.dispatch("catalog",{},"admin","admin"))


class Action(unittest.TestCase):
    def test_transaction(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            rag=CampusRAG.__new__(CampusRAG)
            rag.system_db=Path(d)/"hub.db"
            rag._init_system_db()
            h=Hub(rag,dict(username="student",role="student"))
            # 始终从未来一天的零点测试。若起点恰逢周六晚上，当天没有可选的上午或下午。
            now=(datetime.now()+timedelta(days=4)).replace(hour=0,minute=0,second=0,microsecond=0)
            plan=schedule("视频剪辑","电脑机房",["周六"],["上午","下午"],[],now)
            self.assertTrue(all(r["block"][0].weekday()==5 for r in plan))
            a,b,*_=plan[-1]["block"]
            h.book("临时考试",a,b,"教室","")
            with self.assertRaises(ValueError):commit(h,plan)
            self.assertEqual(len(h.calendar()),1)
            retry=schedule("视频剪辑","电脑机房",["周六"],["上午","下午"],[(a,b,"临时考试","")],now)
            commit(h,retry)
            self.assertEqual(len(h.calendar()),5)
            with self.assertRaises(ValueError):commit(h,retry)

    def test_reminders(self):
        now=datetime.now()
        a=now+timedelta(hours=2)
        b=a+timedelta(hours=1)
        data=dict(inbox=[],wishes=[dict(topic="视频剪辑")],catalog=[],events=[dict(title="视频剪辑",id=1,
             enrolled=False,enrolled_count=0,capacity=1,starts_at=a.isoformat(),ends_at=b.isoformat())])
        def check(groups,occupied):
            return reminders(data,{},[],[],occupied,now,groups)
        self.assertEqual(check([],[]),[])
        self.assertEqual(check(CATEGORIES,[(a,b,"撞课","")]),[])
        self.assertEqual(check(CATEGORIES,[])[0]["page"],"活动报名")
