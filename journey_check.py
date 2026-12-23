"""在隔离目录中用 Streamlit 组件测试完成跨角色操作。"""
import os
import sys
from pathlib import Path
import shutil
import tempfile

temp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
p=Path(temp.name)
origin=Path(__file__).resolve().parent
for f in origin.glob("*.py"):
    shutil.copyfile(f,p/f.name)
for f in ("campus.css","campus.webp","handbook.webp","studio.webp","motion.css","cohort.html","visit.html"):
    (p/"assets").mkdir(exist_ok=True)
    shutil.copyfile(origin/"assets"/f,p/"assets"/f)
os.chdir(p)
os.environ["CAMPUS_ISOLATED_DEMO"]="1"
import rulelens_service
rulelens_service.DB=p/"rulelens.db"

from campus_demo import seed
rag=seed(p,include_funds="--all-pages" in sys.argv)
from campus_hub import Hub
import logging
logging.disable(logging.WARNING)
from streamlit.testing.v1 import AppTest
import campus_nav, hub_ui
app=None
def check():
 if app.exception or app.error:
  for v in list(app.exception)+list(app.error):print('PROBLEM',v.value,getattr(v,'stack_trace',[])[:6],flush=True)
  raise RuntimeError("app test")
def visit(role,page):
 if app.session_state["user"]["role"]!=role:
  login(role)
 app.session_state['pending_navigation']=(page,'')
 app.run()
 check()
 assert app.session_state['active_route']==page,(role,page,app.session_state['active_route'])

def pick(seq,label):
 return next(x for x in seq if x.label==label)
def click(label):
 pick(app.button,label).click().run()
 check()
def radio(label,value):
 pick(app.radio,label).set_value(value).run()
 check()
def write(label,value):
 pick(app.text_input,label).input(value)
def tick(label):
 pick(app.checkbox,label).check()
def login(role):
 global app
 app=AppTest.from_file(str(p/'app.py'),default_timeout=60).run()
 write("用户名",role)
 write("密码",{"admin":"Admin@123","counselor":"Counselor@123","student":"Student@123"}[role])
 click("登录")
 assert app.session_state["user"]["username"]==role
 check()

def check_routes():
 failures=[]
 counts={}
 for role in ('student','counselor','admin'):
    login(role)
    pages=list(campus_nav.routes(campus_nav.sections(role),role))
    targets=[(x,'') for x in pages if x!='校园社区']+[('校园社区',sub) for sub in campus_nav.COMMUNITY+(('内容审核',) if role=='admin' else ())]
    counts[role]=len(targets)
    for page,sub in targets:
        try:
            app.session_state['pending_navigation']=(page,sub)
            app.run()
            check()
            assert app.session_state['active_route']==page
            if sub:assert pick(app.radio,"社区功能").value==sub
        except Exception as exc:
            print('ERROR',role,page,sub,str(exc)[:200],flush=True)
            failures.append((role,page,sub))
            login(role)
    print(role,len(targets),"entries checked",flush=True)
 assert not failures,failures
 print(sum(counts.values()),"entries OK",flush=True)

def check_submission():
 login("student")
 visit("student","业务目录")
 pick(app.selectbox,"选择业务").select(1).run()
 for k,v in (("绩点",3.6),("专业排名百分比",17.),("挂科门数",0.)):
     pick(app.number_input,k).set_value(v)
 click("带入申请并核对材料")
 assert app.session_state["active_route"]=="协同申办"
 assert pick(app.number_input,"绩点").value==3.6
 def upload(score):
     app.file_uploader[0].set_value([("a.txt",f"成绩单\n绩点{score}，专业排名前17%，无挂科".encode(),"text/plain"),
                                     ("b.txt","申请表\n校内模拟".encode(),"text/plain")]).run()
     check()
 def submit(label):
     tick("我已核对本人信息和材料，确认提交校内模拟审批")
     app.run();check()
     assert not pick(app.button,label).disabled
     click(label)
 assert pick(app.button,"提交申请").disabled
 upload(3.2)
 assert pick(app.button,"提交申请").disabled
 assert any("不一致" in m.value for m in app.warning)
 upload(3.6)
 submit("提交申请")
 click("体验教师端")
 assert app.session_state["active_route"]=="申请进度"
 pick(app.text_area,"审批意见（退回必填）").input("补交清晰的成绩单")
 click("退回")
 click("体验学生端")
 click("按意见补正")
 assert pick(app.button,"提交补正申请").disabled
 upload(3.6)
 submit("提交补正申请")
 click("体验教师端")
 click("通过")
 click("体验管理员端")
 click("通过")
 click("体验学生端")
 rows=rulelens_service.dispatch("inbox",{},"student","student")
 assert rows[0]["status"]=="approved" and rows[1]["reason"]=="补交清晰的成绩单"
 assert rows[0]["original"]==rows[1]["id"]
 print("Manual form, conflict, return, resubmit and approvals OK",flush=True)

def check_links():
 login("student")
 visit("student","教务问答")
 for question in ("我绩点3.4，专业排名前17%，无挂科，能申请校级奖学金吗？","那绩点3.6呢？"):
     app.chat_input[0].set_value(question).run()
     check()
     recent=rag.get_qa_records({"username":"student","role":"student"})[0]
     assert recent["question"]==question and recent["retrieval_mode"]=="policy"
     expected="相差 0.1" if "3.4" in question else "3 项信息都符合"
     assert expected in recent["answer"],recent["answer"]
 rag.send_private_message({"username":"counselor","role":"counselor"},"student","核对新通知")
 visit("student","消息中心")
 click("查看并前往相关页面")
 assert app.session_state["active_route"]=="校园社区"
 assert pick(app.radio,"社区功能").value=="站内私信"
 assert pick(app.selectbox,"选择联系人").value=="counselor"
 print("Message links OK",flush=True)

def check_import_and_review():
 from unittest.mock import patch
 student={"role":"student","username":"student"}
 admin={"role":"admin","username":"admin"}
 with patch.object(type(rag.llm),"invoke",side_effect=ConnectionError("offline")):
    post=rag.create_forum_post(student,"组队","讨论课","一起准备期末报告")
 assert post["status"]=="review"
 login("admin")
 app.session_state["pending_navigation"]=("校园社区","内容审核")
 app.run()
 check()
 app.button(key=f"reject_forum_posts_{post['id']}").click().run()
 check()
 assert not any(row["table"]=="forum_posts" and row["id"]==post["id"]
                for row in rag.get_moderation_queue(admin))
 visit("admin","文档管理")
 pick(app.file_uploader,"可一次选择多个 PDF / TXT / DOCX").set_value(
    [("复验.txt","校内模拟办事规定。请在申请前向辅导员核实材料。".encode(),"text/plain")]).run()
 check()
 write("失效日期","2026-02-29")
 pick(app.button,"导入文档").click().run()
 assert not app.exception and any("失效日期" in x.value for x in app.error)
 assert not rag._path("student","复验.txt").exists()
 group=pick(app.selectbox,"上传到权限分组")
 group.select("管理员文档").run()
 check()
 assert pick(app.button,"仅重试失败文件").disabled
 pick(app.selectbox,"上传到权限分组").select("学生文档").run()
 write("失效日期","")
 with patch.object(type(rag),"_vectorstore",side_effect=ConnectionError("offline")):
    click("仅重试失败文件")
 assert not app.session_state["failed_imports"]
 assert "复验.txt" in rag._keyword_pending("student")
 assert not rag._path("admin","复验.txt").exists()
 print("Community review, document retry and keyword search OK",flush=True)

if "--all-pages" in sys.argv:
 try:
  check_routes()
  check_links()
  check_submission()
  check_import_and_review()
 finally:
  os.chdir(origin)
  temp.cleanup()
 raise SystemExit(0)

try:
 app=AppTest.from_file(str(p/'app.py'),default_timeout=60).run()
 check()
 assert not app.session_state["user"]
 assert all(pick(app.button, label) for label in ("学生端", "教师端", "管理员端", "登录"))
 click("学生端")
 assert app.session_state["user"]["role"]=="student"
 click("体验管理员端")
 assert app.session_state["user"]["role"]=="admin"
 click("体验教师端")
 assert app.session_state["user"]["role"]=="counselor"
 print("Login and demo role switches OK",flush=True)
 visit("counselor","我想学")
 write("讲师","演示老师")
 write("具体地点","机房 A")
 write("课程内容与排班理由","上机课")
 tick("已向讲师及场地负责人核对时段、容量和设备，场次均为 90 分钟。")
 app.run();check()
 click("提交开班方案")
 login("admin")
 visit("admin","我想学")
 radio("筹办工作","审核与记录")
 write("审核意见","同意")
 click("通过并发布活动")
 print("Open workshop OK",flush=True)
 login("student")
 visit("student","我想学")
 assert len([b for b in app.button if b.label=="确认报名"])==2
 [b for b in app.button if b.label=="确认报名"][-1].click().run()
 check()
 visit("student","校园出题")
 write("我愿意负责","字幕")
 click("申请加入")
 visit("counselor","校园出题")
 click("同意分工并入队")
 visit("student","校园出题")
 for t in ["说明借书步骤","给关键镜头配字幕","注明素材来源与授权"]:tick(t)
 write("我实际完成的部分","分镜")
 pick(app.text_area,"交付内容、复现步骤或修改说明").input("开头准备借书卡，接着展示图书条码，最后给出借出确认。自制素材。")
 app.run();check()
 click("提交作品")
 visit("counselor","校园出题")
 pick(app.text_area,"验收意见与改进建议").input("步骤完整，已采用")
 tick("交付物已被项目方采纳")
 tick("同意作者在校内发布交接说明及获授权的成果链接")
 click("通过验收")
 visit("student","我的作品")
 pick(app.text_area,"启动步骤与依赖").input("文本阅读器")
 write("待办与新人第一项任务","剪出视频")
 tick("我已核对授权与隐私，同意在校内展示账号、交接说明和上述链接")
 app.run();check()
 click("发布交接")
 visit("student","项目传承")
 assert "分镜" in Hub(rag,app.session_state["user"]).portfolio()[0]["contribution"]
 print("Workshop to accepted work to handover OK",flush=True)
 visit("student","技能互助")
 visit("student","日程安排")
 radio("我的日历","一周总览")
 radio("我的日历","顺路一起办")
 assert any(b.label=="确认将整条路线加入日程" for b in app.button)
 visit("student","学期推演")
 click("保存这组假设")
 click("把下一步排进日程")
 click("确认保存到我的日程")
 print("Agenda OK")
 visit("student","校园出题")
 radio("项目工作区","发起组队")
 write("队伍名称","组队")
 pick(app.text_area,"要解决什么问题？有哪些素材和限制？").input("小组一起开发网站")
 app.run();check()
 click("拆成任务并生成体验题")
 click("确认发布")
 assert len(Hub(rag,app.session_state["user"]).objects("project"))==2
 print("Contest OK")
 visit("admin","校园资源")
 visit("admin","通知体检")
 visit("admin","我想学")
 radio("筹办工作","排班实验")
 login("student")
 click("按我的课表找空档 · 校级奖学金（演示）")
 pick(app.selectbox,"哪一步最难办？").select("接驳赶不上")
 click("提交困难反馈")
 assert rulelens_service.dispatch("visit_counts",{},"admin","admin")==[dict(policy_id=1,n=1,reason="接驳赶不上")]
 login("admin")
 click("试办一次，看看学生能否按时办完")
 assert app.session_state["active_route"]=="版本沙盘"
 click("带回编辑与发布")
 assert app.session_state["active_route"]=="制度编译"
 tick("我已核实两处地点、截止时间和接驳安排")
 tick("我已核对规则、材料、审批流程和原文依据")
 click("发布制度")
 fresh=rulelens_service.dispatch("catalog",{},"admin","admin")
 assert len(fresh)==1 and fresh[0]["id"]==2 and fresh[0]["visit"]["access"]==1, fresh
 login("student")
 click("核对新版")
 click("把三段行程加入我的日程")
 assert sum(e["note"]=="线下办理 · 制度 #2" for e in Hub(rag,app.session_state["user"]).calendar())==3
 click("去日程安排核对")
 assert app.session_state["active_route"]=="日程安排"
 print("Visit feedback, version review and calendar OK")
 login("admin")
 click("给定预算，比较资助方案")
 click("生成资助业务草稿")
 from datetime import date,timedelta
 pick(app.date_input,"申请截止日（资助必填）").set_value(date.today()+timedelta(days=9))
 tick("我已确认本期预算、单人金额、互斥组和人工终审方式")
 tick("我已核对规则、材料、审批流程和原文依据")
 click("发布制度")
 funded=rulelens_service.dispatch("catalog",{},"admin","admin")[0]
 assert funded["fund"]["budget"]==1000000 and funded["policy"]["routes"]
 visit("admin","智能体评测")
 click("复验 2430 组分支判断")
 login("student")
 click("说说困难，帮我找资助")
 click("填入示例")
 click("带入申请并核对材料")
 assert app.session_state["filing_seed"]["pid"]==funded["id"]
 assert app.session_state["active_route"]=="协同申办"
 print("Budget draft, human approval and student prefill OK")
 print("所有关键页面操作完成。演示记录未写回。")
except Exception as exc:
 print("buttons",[b.label for b in app.button][:30],"warnings",[w.value for w in app.warning],"errors",[e.value for e in app.error])
 print("texts",[b.label for b in app.text_input][:30])
 raise
finally:
 os.chdir(origin)
 temp.cleanup()

