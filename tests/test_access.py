from datetime import datetime, date, timedelta, time
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import campus_access as v
import rulelens_service as service
from rulelens_engine import compile_local, simulate


class AccessTest(unittest.TestCase):
    def test_two_goals_and_reverse_budget(self):
        p=compile_local(service.DEMO,"校级奖学金（演示）")
        students=simulate(p,p,1000,include_students=True)["students"]
        r=v.stress(students,v.DEFAULT,4)
        self.assertEqual(len(r["plans"]),32)
        base,best=r["base"],r["best"]
        self.assertEqual((r["pairs"],base["normal"],base["stepfree"],base["gap"]),(40,29,24,5))
        self.assertEqual((best["cost"],best["stepfree"],best["gap"]),(4,29,0))
        speed=v.stress(students,v.DEFAULT,4,False)["best"]
        self.assertEqual((speed["normal"],speed["stepfree"],speed["gap"]),(33,27,6))
        target=v.target(r["plans"],40,80)
        self.assertEqual((target["cost"],target["stepfree"]),(7,34))
        self.assertFalse(any(p["gap"]==0 and p["stepfree"]>=32 and p["cost"]<7 for p in r["plans"]))
        for plan in r["plans"]:
            self.assertEqual(plan["served"]+sum(plan["causes"].values()),2*r["pairs"])
            self.assertEqual(plan["gap"],plan["normal"]-plan["stepfree"])
            self.assertEqual(sum(t["after"][1]["ok"] for t in v.traces(r,plan)),plan["stepfree"])

    def test_only_qualified_and_never_double_charge(self):
        students=[{"编号":i,"试算":s} for i,s in enumerate(("unknown","fail","pass"))]
        c=dict(v.DEFAULT,extra=True,saved=10,access=1,end=1240,stamp=1190)
        r=v.stress(students,c,0)
        self.assertEqual((r["pairs"],r["unknown"],len(r["plans"])),(1,1,1))
        self.assertEqual(r["items"][0][1],v.case(students[-1]))
        self.assertEqual(v.stress(students[:2],v.DEFAULT,0)["pairs"],0)
        for bad in ({"extra":"yes"},{"bus":False},{"last":" "},{"end":1250}):
            with self.assertRaises(ValueError):
                v.check_plan({**c,**bad})

    def test_deadline_is_inclusive(self):
        a=v.run_path(v.DEFAULT,965,20,3,16,4)
        b=v.run_path(v.DEFAULT,965,20,3,16,4,True)
        self.assertTrue(a["ok"])
        self.assertEqual(a["finish"],1020)
        self.assertEqual((b["finish"],b["reason"]),(1040,v.REASONS[1]))
        self.assertEqual(v.run_path(v.DEFAULT,988,3,1,5,5)["reason"],v.REASONS[0])
        self.assertTrue(v.run_path(v.DEFAULT,945,10,5,8,8,True)["depart"]==960)

    def test_calendar_first_last_and_conflict(self):
        day=date(2027,4,12)
        at=lambda h,m=0:datetime.combine(day,time(h,m))
        first=[(at(13),at(14),"课","楼")]
        args=v.DEFAULT,day,780,10,5,16,8,True
        slot,blocks,reason=v.find_slot(*args,first)
        self.assertEqual((slot["start"],blocks,reason),(850,first,""))
        last=v.latest_slot(*args,first)
        self.assertEqual(last["start"],945)
        self.assertEqual(last["depart"],960)
        events=first+[(at(15),at(18),"活动","楼")]
        self.assertIsNone(v.find_slot(*args,events)[0])
        self.assertIsNone(v.latest_slot(*args,events))
        route=v.to_agenda({"due":str(day),"visit":v.DEFAULT,"title":"测试"},last)
        self.assertTrue(all(a<b for a,b,_,_ in route))
        self.assertEqual(route[0][1],route[1][0])
        self.assertEqual(route[-1][1],at(16,24))


class VisitServiceTest(unittest.TestCase):
    def setUp(self):
        td=TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(td.cleanup)
        local=patch.object(service,"DB",Path(td.name)/"rules.db")
        local.start()
        self.addCleanup(local.stop)
        service.init()
        p=compile_local(service.DEMO,"奖学金")
        self.data=dict(policy=p,confirm=True,visit=v.DEFAULT,visit_source=v.fingerprint(p),
                       deadline=(date.today()+timedelta(days=7)).isoformat(),confirm_visit=True)

    def admin(self,action,**data):
        return service.dispatch(action,data,"admin","admin")

    def student(self,action,user="student",**data):
        return service.dispatch(action,data,"student",user)

    def test_atomic_updates(self):
        for key,value in [("confirm_visit",False),("deadline",None),("visit_source","changed"),("visit",{})]:
            with self.assertRaises(ValueError):
                self.admin("publish",**{**self.data,key:value})
            self.assertFalse(self.admin("catalog"))
        self.admin("publish",policy=self.data["policy"],confirm=True)
        self.assertNotIn("visit",self.student("catalog")[0])
        with self.assertRaises(PermissionError):
            self.student("publish",**self.data)

    def test_feedback_roles_versions_and_retraction(self):
        pid=self.admin("publish",**self.data)["id"]
        for reason in v.REASONS[:2]:
            self.student("visit_feedback",id=pid,reason=reason)
        self.assertEqual(self.admin("visit_counts"),[dict(policy_id=pid,reason=v.REASONS[1],n=1)])
        self.assertFalse(self.student("visit_mine","lin"))
        with self.assertRaises(PermissionError):
            self.student("visit_counts")
        with self.assertRaises(PermissionError):
            self.admin("visit_feedback",id=pid,reason=v.REASONS[0])
        with self.assertRaises(ValueError):
            self.student("visit_feedback",id=pid,reason="私人信息")
        nxt=self.admin("publish",previous_id=pid,**self.data)["id"]
        current=self.admin("publish",previous_id=nxt,**self.data)["id"]
        self.assertFalse(self.admin("visit_counts"))
        self.assertEqual(self.student("visit_mine")[0]["current"],current)
        with self.assertRaises(ValueError):
            self.student("visit_feedback",id=pid,reason=v.REASONS[1])
        self.student("visit_feedback",id=pid,reason="")
        self.assertFalse(self.student("visit_mine"))
