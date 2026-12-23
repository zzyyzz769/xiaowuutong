"""三端服务的交接测试，仅使用临时库与合成数据。"""
import io
import json
import tempfile
import unittest
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import growth
import rulelens_service as svc
from rulelens_engine import compile_local, evaluate, inspect
from campus_advisor import published_reply
from campus_hub import Hub, week, span, cycles
from campus_funding import analyze
from rag_core import CampusRAG


class Checks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        db=patch.object(svc,"DB",self.root/"rulelens.db")
        db.start()
        self.addCleanup(db.stop)
        svc.init()
        self.policy=compile_local(svc.DEMO,"学业奖学金")
        self.pid=svc.dispatch("publish",dict(policy=self.policy,confirm=True),"admin","admin")["id"]
        self.student={"username":"student","role":"student"}
        self.admin={"username":"admin","role":"admin"}
        self.entry=svc.dispatch("catalog",{},"student","student")[0]
        self.data=dict(id=self.pid,profile=dict(gpa=3.6,rank=17,failed=0),
                       proof_texts={"成绩单.txt":"成绩单\n绩点3.6，专业排名前17%，无挂科",
                                    "申请.txt":"申请表\n不应保存的临时正文"})

    def apply(self,**overrides):
        return svc.dispatch("submit",dict(self.data,**overrides),"student","student")["id"]

    def test_recheck_on_submit(self):
        for s in ("缺少成绩单","无成绩单","申请表，需提交成绩单","材料清单：成绩单和申请表",
                  "成绩单","附件清单：成绩单一份","成绩单\n专业排名前6",
                  "成绩单\n绩点3.4","成绩单\n绩点6","成绩单\n排名第2名","成绩单\n挂科一门"):
            with self.subTest(s=s),self.assertRaises(ValueError):
                self.apply(proof_texts={"a":s,"b":"申请表\n模拟"},
                           materials=["成绩单","申请表"],review={"已比较字段":["绩点"]})
        with self.assertRaises(ValueError):
            self.apply(materials=["成绩单","申请表"],proof_texts={})
        self.assertFalse(svc.dispatch("inbox",{},"student","student"))
        ident=self.apply()
        row=svc.dispatch("detail",dict(id=ident),"student","student")
        self.assertNotIn("不应保存",str(row))
        self.assertIn("绩点",json.loads(row["review"])["已比较字段"])

    def test_bad_values_do_not_inherit_saved_pass(self):
        for query,field in (("绩点5.1","gpa"),("排名第6名","rank"),("排名前10名","rank"),
                            ("绩点-1","gpa"),("我挂科0.5门","failed")):
            with self.subTest(text=query):
                inputs=growth.form_agent(self.policy,growth.SAMPLE,query,{"readings":{}})
                self.assertIsNone(inputs[field][0])
                outcome=analyze("奖学金，"+query,growth.SAMPLE,[self.entry],[])
                self.assertEqual(outcome["rows"][0]["status"],"unknown")
        self.assertEqual(growth.extract_fields("家庭月收入2万元"),{"income":{20000}})
        self.assertEqual(growth.extract_fields("家庭月收入1,500元"),{"income":{1500}})
        self.assertEqual(growth.extract_fields("专业排名前17％，挂了一门"),{"rank":{17},"failed":{1}})
        self.assertEqual(growth.extract_fields("我未受处分"),{"penalty":{0}})

    def test_whole_fields_and_full_quota(self):
        p=compile_local("绩点不低于3．5。专业排名前20％。审批流程：学院。")
        self.assertFalse(p["unresolved"])
        self.assertEqual(evaluate(p,{"rank":20,"gpa":3.5})["status"],"pass")
        for text in ("绩点为3.8%","专业排名前10名","德育排名前15"):
            self.assertTrue(compile_local(text+"。审批流程：学院。")["unresolved"])
        self.assertTrue(inspect(compile_local("年级大于1。年级小于2。审批流程：学院。")))
        self.assertEqual(evaluate(compile_local("年级不超过3。"),{"grade":1.5})["status"],"unknown")
        self.entry["fund"]=dict(budget=3000,unit=3000,used=1,group="")
        r=published_reply("绩点3.6，专业排名前15%，无挂科，能申请学业奖学金吗？",[self.entry])
        self.assertIn("名额已用完",r["answer"])
        self.assertNotIn("准备提交",r["answer"])

    def setup_campus(self):
        rag=CampusRAG.__new__(CampusRAG)
        rag.system_db=self.root/"campus_system.db"
        rag.data_dir=self.root/"data"
        rag.db_dir=self.root/"chroma_db"
        rag.data_dir.mkdir()
        rag.db_dir.mkdir()
        rag._vectorstores,rag._chunk_cache,rag._bm25_cache={},{},{}
        rag._init_system_db()
        self.rag=rag
        self.h=Hub(rag,self.student)

    def test_moderation_fallback_and_final_decision(self):
        self.setup_campus()
        rag=self.rag
        rag.llm=Mock()
        rag.llm.invoke.side_effect=[ConnectionResetError("internal"),"通过但需复核","通过","通过","通过"]
        for message,status in [("组队学习","review"),("讨论课程","review"),
                               ("先交保证金","blocked"),("加我Telegram","review"),("讨论高数","visible")]:
            result=rag.create_forum_post(self.student,"求助","提问",message)
            self.assertEqual(result["status"],status)
            self.assertNotIn("internal",str(result))
        self.assertEqual(len(rag.get_forum_posts(self.admin)),1)
        queue=rag.get_moderation_queue(self.admin)
        self.assertEqual(len(queue),4)
        with self.assertRaises(PermissionError):
            rag.review_moderation_item(self.student,"forum_posts",queue[0]["id"],True)
        for item in queue:
            approve=item["id"]==queue[0]["id"]
            rag.review_moderation_item(self.admin,item["table"],item["id"],approve)
            with self.assertRaisesRegex(ValueError,"已处理"):
                rag.review_moderation_item(self.admin,item["table"],item["id"],not approve)
        self.assertFalse(rag.get_moderation_queue(self.admin))
        self.assertEqual(len(rag.get_notifications(self.student)),4)
        self.assertEqual(len(rag.get_forum_posts(self.admin)),2)

    def test_private_delivery_and_peer_read_state(self):
        self.setup_campus()
        rag=self.rag
        rag.llm=Mock()
        other=dict(username="counselor",role="counselor")
        for sender in [self.admin,other]:
            rag.send_private_message(sender,"student","试验消息")
        m=rag.send_private_message(other,"student","QQ群")
        self.assertEqual(m["status"],"review")
        self.assertEqual(len(rag.get_private_messages(self.student,"admin")),1)
        self.assertEqual({x["peer"]:x["unread"] for x in rag.get_message_peers(self.student)},
                         {"admin":0,"counselor":1})
        rag.review_moderation_item(self.admin,"private_messages",m["id"],True)
        with self.assertRaises(ValueError):
            rag.review_moderation_item(self.admin,"private_messages",m["id"],True)
        self.assertEqual(len(rag.get_notifications(self.student)),3)
        m=rag.send_private_message(other,"student","先交保证金")
        rag.review_moderation_item(self.admin,"private_messages",m["id"],False)
        self.assertFalse(rag.get_moderation_queue(self.admin))
        self.assertEqual(len(rag.get_private_messages(self.student,"counselor")),2)
        rag.llm.invoke.assert_not_called()

    def test_document_replacement_and_search(self):
        self.setup_campus()
        rag=self.rag
        rag.splitter=Mock()
        rag.splitter.split_documents.side_effect=lambda docs:docs
        rag._vectorstore=Mock(side_effect=ConnectionError())
        name="制度.txt"
        path=rag._path("student",name)
        path.parent.mkdir()
        def upload(text,**kw):
            return rag.import_document(self.admin,"student",name,text.encode(),**kw)
        self.assertEqual(upload("原制度",academic_year="2025"),(name,-1))
        for text,kw in [("   ",{}),("失效的制度",dict(expiry_date="20260229")),
                        ("重复",dict(effective_date="2026-09-01",expiry_date="2025-12-31"))]:
            with self.assertRaises(ValueError):
                upload(text,academic_year="2026",**kw)
            self.assertEqual(path.read_text("utf8"),"原制度")
            self.assertEqual(rag._group_chunks("student")[0].page_content,"原制度")
            with rag._connect() as conn:
                self.assertEqual(conn.execute("SELECT academic_year FROM document_meta").fetchone()[0],"2025")
        rag._vectorstore=Mock()
        store=rag._vectorstore.return_value
        store.get.return_value={"ids":["old"],"documents":["原制度"],"metadatas":[{"source":name,"group":"student"}]}
        store.add_documents.side_effect=ConnectionError("502")
        self.assertEqual(upload("新制度"),(name,-1))
        self.assertEqual([d.page_content for d in rag._group_chunks("student")],["新制度"])
        store.add_documents.side_effect=None
        self.assertEqual(rag.index_document(self.admin,"student",name),1)
        self.assertFalse(rag._keyword_pending("student"))

    def test_no_unverified_eligibility_claims(self):
        self.setup_campus()
        rag=self.rag
        rag.retrieve=Mock(return_value={"entries":[],"rerank_notice":"","rerank_used":False})
        rag._generate_grounded_answer=Mock(return_value=("一定能申请","mock"))
        reply=rag.ask(self.student,"我绩点3.4能申请国家奖学金吗？",service_catalog=[self.entry])
        self.assertIn("学业奖学金",reply["answer"])
        self.assertIn("无法判断",reply["answer"])
        self.assertEqual(reply["sources"],[])
        rag._generate_grounded_answer.assert_not_called()

    def test_schedule_and_enrollment_both_directions(self):
        self.setup_campus()
        a,b=span(week()+timedelta(weeks=1),1)
        k=self.rag.create_activity(self.admin,"读书会","模拟","图书馆",a.isoformat(),b.isoformat(),5)
        self.h.book("提交材料",a,b,"东区","")
        with self.assertRaisesRegex(ValueError,"冲突"):
            self.rag.enroll_activity(self.student,k)
        self.h.remove_event(self.h.calendar()[0]["id"])
        self.rag.enroll_activity(self.student,k)
        with self.assertRaisesRegex(ValueError,"冲突"):
            self.h.book("参观",a,b,"东区","")
        self.rag.cancel_activity_enrollment(self.student,k)
        self.rag.add_schedule_entry(self.student,"算法课",a.isoweekday(),"14:00","16:00",week_type="even")
        with self.assertRaisesRegex(ValueError,"算法课"):
            self.rag.enroll_activity(self.student,k)
        self.h.book("课后",b+timedelta(minutes=30),b+timedelta(hours=1),"教室","")

    def test_cancel_and_restore_rechecks(self):
        self.setup_campus()
        a,b=span(week()+timedelta(weeks=1),1)
        k=self.rag.create_activity(self.admin,"读书会","模拟","图书馆",a.isoformat(),b.isoformat(),5)
        self.rag.enroll_activity(self.student,k)
        self.rag.set_activity_status(self.admin,k,"cancelled")
        self.h.book("私人活动",a,b,"东区","")
        with self.assertRaisesRegex(ValueError,"成员的日程") as err:
            self.rag.set_activity_status(self.admin,k,"published")
        self.assertNotIn("私人",str(err.exception))
        self.assertEqual(self.rag.get_activities(self.student)[0]["status"],"cancelled")

    def test_reservation_rechecks_at_confirmation(self):
        self.setup_campus()
        admin=Hub(self.rag,self.admin)
        admin.add_student("lin","Learner@new")
        friend=Hub(self.rag,dict(username="lin",role="student"))
        self.h.profile(["剪辑"],7,"剪辑","口语",True)
        friend.profile(["口语"],7,"口语","剪辑",True)
        people,_=cycles(self.h.peers(),"student")[0]
        day=week()+timedelta(weeks=1)
        k=self.h.exchange(people,1,day)
        a,b=span(day,1)
        self.h.book("私人约会",a,b,"东区","")
        with self.assertRaisesRegex(ValueError,"成员的日程"):
            friend.confirm(k,"确认")
        self.h.remove_event(self.h.calendar()[0]["id"])
        friend.confirm(k,"确认")
        with self.assertRaisesRegex(ValueError,"技能互助"):
            self.h.book("私人约会",a,b,"东区","")

    def backup(self):
        self.setup_campus()
        k=self.apply()
        svc.dispatch("approve",dict(id=k,stage=0,accept=False,note="请补盖章"),"teacher","counselor")
        (self.rag.data_dir/"样例.txt").write_text("初稿","utf8")
        content=self.rag.create_full_backup(self.admin)
        (self.rag.data_dir/"样例.txt").write_text("新稿","utf8")
        self.apply(original=k)
        return content

    def test_roundtrip_and_legacy(self):
        content=self.backup()
        self.assertEqual(self.rag.restore_full_backup(self.admin,self.modify(content,legacy=True)),1)
        self.assertEqual(len(svc.dispatch("inbox",{},"student","student")),2)
        self.assertEqual(self.rag.restore_full_backup(self.admin,content),2)
        items=svc.dispatch("inbox",{},"student","student")
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["reason"],"请补盖章")
        self.assertEqual((self.rag.data_dir/"样例.txt").read_text("utf8"),"初稿")

    @staticmethod
    def modify(content,legacy=False):
        out=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(content)) as z,zipfile.ZipFile(out,"w") as revised:
            for name in z.namelist():
                if name=="rulelens.db":continue
                data=z.read(name)
                if legacy and name=="manifest.json":
                    data=json.dumps(dict(json.loads(data),version=1))
                revised.writestr(name,data)
        return out.getvalue()

    def test_incomplete_and_failed_restore_do_not_replace_data(self):
        content=self.backup()
        with self.assertRaisesRegex(ValueError,"缺少制度"):
            self.rag.restore_full_backup(self.admin,self.modify(content))
        with patch.object(self.rag,"_init_system_db",side_effect=RuntimeError("模拟初始化失败")):
            with self.assertRaisesRegex(RuntimeError,"模拟初始化"):
                self.rag.restore_full_backup(self.admin,content)
        self.assertEqual((self.rag.data_dir/"样例.txt").read_text("utf8"),"新稿")
        self.assertEqual(len(svc.dispatch("inbox",{},"student","student")),2)
        self.assertFalse(list(self.root.glob(".campus_restore_*")))
