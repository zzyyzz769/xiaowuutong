import unittest
import tempfile
import sqlite3
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import date, datetime, time, timedelta

from campus_hub import Hub, week, slots, understand, cycles, match, span
from campus_plans import (allocate_resources, audit, parse_notice, ical, circular,
                          windows, collision, compare, busy, itinerary)
from workshop import solve, count, independent_oracle
from rag_core import CampusRAG


class TestCampus(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.rag=CampusRAG.__new__(CampusRAG)
        self.rag.system_db=Path(self.temp.name)/"hub.db"
        self.rag._init_system_db()
        def actor(u,role):
            return Hub(self.rag,{"username":u,"role":role})
        self.a=actor("admin","admin")
        self.c=actor("counselor","counselor")
        self.s=actor("student","student")
        for name in ("lin","zhou"):
            self.a.add_student(name,"Learner@new")
        self.b=actor("lin","student")
        self.z=actor("zhou","student")
        self.m=week()+timedelta(weeks=1)
        self.topic="剪辑"
        self.room="电脑机房"
        self.sel={"topics":[self.topic],"room":self.room,"monday":self.m.isoformat()}

    def ask(self,actor,mask):
        actor.wish(self.topic,self.room,self.m,mask,True)

    def plan(self,cap=1):
        return self.c.propose(self.sel,cap,1,7,0,"周老师","机房一","测试开班",True,self.c.sample(self.sel))

    def test_book_and_cancel(self):
        self.ask(self.s,3)
        self.ask(self.s,7)
        self.ask(self.b,4)
        self.assertEqual(len(self.c.sample(self.sel)),2)
        self.assertNotIn("user",self.c.wishes()[0])
        key=self.plan()
        self.assertRaises(PermissionError,self.s.decide,key,True,"同意")
        self.a.decide(key,True,"同意")
        self.assertRaises(ValueError,self.a.decide,key,True,"重复")
        a,b=self.rag.get_activities(self.s.user)
        self.assertEqual(a["enrolled_count"],0)
        self.rag.enroll_activity(self.s.user,a["id"])
        self.assertRaises(ValueError,self.rag.enroll_activity,self.s.user,b["id"])
        self.rag.cancel_activity_enrollment(self.s.user,a["id"])
        self.rag.enroll_activity(self.s.user,b["id"])
        self.assertEqual(1,len(busy(self.s,self.m,self.m+timedelta(weeks=1))))
        self.assertTrue(self.rag.get_notifications(self.s.user))

    def test_concurrent_last_seat(self):
        self.ask(self.s,4)
        self.a.decide(self.plan(),True,"同意")
        aid=self.rag.get_activities(self.s.user)[0]["id"]
        def attempt(actor):
            try:
                self.rag.enroll_activity(actor.user,aid)
                return 1
            except ValueError:
                return 0
        with ThreadPoolExecutor(3) as pool:
            self.assertEqual(sum(pool.map(attempt,[self.s,self.b,self.z])),1)

    def test_consent_stale_data_clash(self):
        self.assertRaises(ValueError,self.s.wish,self.topic,self.room,self.m,3,False)
        self.ask(self.s,2)
        key=self.plan()
        self.s.withdraw(self.topic,self.room,self.m.isoformat())
        self.assertRaises(ValueError,self.a.decide,key,True,"通过")
        self.a.decide(key,False,"重新安排")
        self.assertFalse(self.rag.get_activities(self.s.user))
        self.ask(self.s,4)
        self.ask(self.b,1)
        x,y=self.plan(),self.plan()
        self.a.decide(x,True,"通过")
        self.assertRaises(ValueError,self.a.decide,y,True,"通过")
        self.assertEqual(len(self.rag.get_activities(self.s.user)),2)

    def project(self,who,contest=False):
        return who.create_project("新生借书指南","视频",["剪辑","字幕"],7,self.m.isoformat(),2,["授权"],"体验","站内",contest)

    def test_project_versions_and_handoff(self):
        self.assertRaises(PermissionError,self.project,self.s)
        k=self.project(self.c)
        self.s.profile(["剪辑"],4,visible=True)
        self.c.invite(k,"student")
        self.s.apply(k,"剪辑","体验内容",["剪辑"],4)
        self.assertFalse(self.b.objects("project")[0]["applications"])
        self.c.admit(k,"student",True)
        self.b.apply(k,"字幕","",["字幕"],1)
        self.assertRaises(ValueError,self.c.admit,k,"lin",True)
        self.s.submit(k,"剪辑","","第一版",["授权"])
        self.assertRaises(ValueError,self.a.review,k,"student",1,True,"好")
        self.assertRaises(ValueError,self.s.handover,k,"安装","任务","",True)
        self.c.review(k,"student",1,False,"请补说明")
        self.s.submit(k,"剪辑","","已修正",["授权"])
        self.c.review(k,"student",2,True,"通过",True,True)
        self.assertEqual(len(self.s.portfolio()),2)
        self.assertFalse(self.b.objects("project")[0]["work"])
        self.assertRaises(ValueError,self.s.handover,k,"安装","任务","",False)
        i=self.s.handover(k,"安装","任务","",True)
        self.b.successor(i,"申请","我来")
        self.s.successor(i,"同意","lin")
        self.assertRaises(ValueError,self.z.successor,i,"更新","不是我")
        self.b.successor(i,"更新","复现")
        self.s.successor(i,"完成")
        self.assertTrue(self.b.objects("legacy")[0]["closed"])

    def test_team_is_not_verified(self):
        self.s.profile(["剪辑"],3,visible=True)
        self.b.profile(["字幕"],2,visible=True)
        k=self.project(self.s,True)
        p=self.s.objects("project")[0]
        self.assertEqual(match(p,self.s.peers()),[("lin",["字幕"],2)])
        self.s.submit(k,"协调","","报告",["授权"])
        self.assertEqual(self.s.portfolio()[0]["status"],"本人提交")
        self.assertRaises(ValueError,self.s.record,"作品",[],"内容","javascript:bad")
        self.assertRaises(PermissionError,self.s.add_student,"tom","abcdefg1234")

    def test_exchange(self):
        self.s.profile(["剪辑"],7,"剪辑","口语",True)
        self.b.profile(["字幕"],6,"字幕","剪辑",True)
        self.z.profile(["口语"],5,"口语","字幕",False)
        self.assertFalse(cycles(self.s.peers(),"student"))
        self.z.profile(["口语"],5,"口语","字幕",True)
        people,mask=cycles(self.s.peers(),"student")[0]
        self.assertEqual(mask,4)
        k=self.s.exchange(people,2,self.m)
        self.b.confirm(k,"确认")
        self.assertFalse(busy(self.s,self.m,self.m+timedelta(weeks=1)))
        self.z.confirm(k,"确认")
        self.assertEqual(len(busy(self.s,self.m,self.m+timedelta(weeks=1))),1)
        self.assertRaises(ValueError,self.z.confirm,k,"完成")
        self.b.confirm(k,"取消")
        self.assertFalse(busy(self.s,self.m,self.m+timedelta(weeks=1)))
        self.b.profile(["口语"],4,"口语","剪辑",True)
        self.assertEqual(cycles(self.s.peers(),"student")[0],(["student","lin"],4))

    def test_private_agenda(self):
        a,b=span(self.m,1)
        self.s.book("考试",a,b,"机房","带证件")
        self.assertFalse(self.b.calendar())
        key=self.s.calendar()[0]["id"]
        self.assertRaises(ValueError,self.s.book,"考试二",a,b,"机房","")
        self.assertRaises(ValueError,self.b.book,"修改",a,b,"教室","",key)
        self.s.book("考试",a,b,"教室","",key)
        self.assertEqual(self.s.calendar()[0]["place"],"教室")

    def test_route_atomic_and_unavailable(self):
        a=datetime.combine(self.m,time(9))
        end=datetime.combine(self.m,time(17))
        step=dict(title="盖章",place="办公室",opens=time(9),closes=time(17),minutes=20,transfer=15,closed=False)
        records=[(a,a+timedelta(hours=1),"考试","教室")]
        road,issue=itinerary([step,step],a,end,records,[1],10)
        self.assertEqual(road[0][0].time(),time(10,25))
        self.assertEqual(road[1][0].time(),time(11))
        self.assertFalse(issue)
        self.s.book("撞车",*road[1][:2],"教室","")
        self.assertRaises(ValueError,self.s.book_route,road)
        self.assertEqual(len(self.s.calendar()),1)
        self.assertFalse(itinerary([step,dict(step,closed=True)],a,end,records,[1],10)[0])


class TestPlanning(unittest.TestCase):
    def test_intent(self):
        self.assertEqual(understand("我想学剪辑，没有电脑")["room"],"电脑机房")
        self.assertEqual(understand("我能教剪辑，也想学口语")["route"],"技能互助")
        self.assertEqual(understand("怎么申请优秀学生")["route"],"教务问答")

    def test_balanced(self):
        masks=[3]*9+[5]*9+[2]*5+[4]*5
        self.assertEqual([count(x) for x in solve(masks)],[23,28])
        self.assertEqual([count(x) for x in solve(masks,allowed=3)],[23,23])
        self.assertEqual(count(solve(masks,required=1)[1]),23)
        self.assertEqual(count(solve(masks,cap=9)[1]),0)

    def test_timing(self):
        items=parse_notice("2027年3月4日下午2:30至4:00，地点：一号楼，需携带学生证。3月6日09:00截止。",date(2027,2,1))
        self.assertEqual(items[0]["times"],[time(14,30),time(16)])
        self.assertEqual(items[0]["place"],"一号楼")
        self.assertTrue(items[1]["deadline"])
        self.assertFalse(parse_notice("2027年2月30日 范例"))
        self.assertTrue(circular("证明 需要 盖章\n盖章 需要 证明"))
        a=datetime(2027,3,1,9)
        end=a+timedelta(hours=6)
        result,_,_=audit(a,end,end+timedelta(days=1),time(9),time(17),[1],30,45,8,50,60,"甲 需要 乙\n乙 需要 甲")
        self.assertGreaterEqual(len(result),4)
        records=[(a,a+timedelta(hours=1),"课表"*30,"校园,中文")]
        best=next(windows(a,end,time(9),time(17),30,records,20,[1]))
        self.assertEqual(best[0].time(),time(10,20))
        self.assertFalse(collision(*best,records,20))
        self.assertTrue(max(map(len,ical(records).split(b"\r\n")))<=75)

    def test_budget(self):
        assigned,left,spent=allocate_resources([12,12,33],10,100,300,1)
        self.assertEqual(assigned[1],2)
        self.assertEqual(sum(left),35)
        self.assertEqual(spent,300)
        result=compare("实习",8,50,10,date(2027,3,8),5,False,date(2027,3,1))
        self.assertEqual((result["possible"],result["gap"]),(5,35))

