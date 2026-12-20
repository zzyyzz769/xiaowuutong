import unittest
from datetime import datetime
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from campus_hub import Hub
from campus_route import ACTIONS, EXAMPLES, build, pinned, pin, project_match, practice_slots
from campus_nav import routes, sections
from rag_core import CampusRAG


class TestJourney(unittest.TestCase):
    def test_multi_action(self):
        proposal=build("想学剪辑，再找队友拍短片，还想安排时间","student")
        self.assertEqual(proposal["steps"],["learn","team","time","deliver"])
        self.assertEqual(proposal["topic"],"视频剪辑")
        self.assertEqual(build("我想约课，没有电脑","student")["room"],"电脑机房")
        self.assertEqual(build("怎么申请优秀学生","student")["steps"],["ask"])
        self.assertEqual(build("我想申请奖学金","student")["steps"],["match","apply","result"])
        self.assertEqual(build("找人互练口语，约个时间","student")["steps"],["peer","time"])

    def test_roles(self):
        for role,examples in EXAMPLES.items():
            allowed=routes(sections(role),role)
            for _,text in examples:
                steps=build(text,role)["steps"]
                self.assertTrue(steps)
                self.assertTrue(all(ACTIONS[key] in allowed for key in steps))
        for role in ("student","counselor"):
            keys=build("模拟试办，100万元预算，发布制度，搞排班实验",role)["steps"]
            self.assertFalse(set(keys) & {"policy","budget","access"})
        self.assertEqual(build("预算100万元，每人3000元","admin")["steps"],["budget","policy","approve"])

    def test_pin_privacy(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            rag=CampusRAG.__new__(CampusRAG)
            rag.system_db=Path(temp)/"db"
            rag._init_system_db()
            a=Hub(rag,{"username":"student","role":"student"})
            b=Hub(rag,{"username":"admin","role":"admin"})
            plan=build("我的生活费紧张，绩点3.42，帮我找资助",a.role)
            pin(a,plan)
            self.assertIsNone(pinned(b))
            self.assertEqual(pinned(a)["steps"],plan["steps"])
            with rag._connect() as c:
                raw=c.execute("select spec from hub_journey").fetchone()[0]
                self.assertNotIn("3.42",raw)
                self.assertNotIn("text",raw)
            pin(a,None)
            self.assertIsNone(pinned(a))

    def test_skill_and_calendar(self):
        plan=build("想学剪辑，找队友拍短片","student")
        p=dict(title="剪辑",goal="拍视频",owner="x",skills=["剪辑"],mask=7,due="2026-12-30",
               team={},applications={},invites={},open=True,id=1)
        d=dict(peers=dict(s=dict(skills=["剪辑"],mask=4)),projects=[
            dict(p,id=2,mask=1),dict(p,id=3,open=False),dict(p,id=4,due="2025-12-30"),p])
        now=datetime(2026,12,19,7)
        choice=project_match(plan,d,"s",now.date())
        self.assertEqual(choice["project"]["id"],1)
        self.assertEqual(choice["mask"],4)
        with patch("campus_route.busy",return_value=[]) as mocked:
            slots=practice_slots(None,choice,now)
            self.assertEqual(len(slots),2)
            mocked.return_value=[(*slots[0],"课程","")]
            self.assertEqual(practice_slots(None,choice,now),slots[1:])

