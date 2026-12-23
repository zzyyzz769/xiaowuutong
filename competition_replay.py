"""Run a synthetic review using the same operations as the campus application."""
import sys
import tempfile
import time
from pathlib import Path

import rulelens_service as service
from campus_advisor import advisor_probe

TITLE = "科研实践资助（虚拟制度）"
FLOW = "需提交成绩单和申请表。审批流程：辅导员→教务处。"


def check(label, actual, expected):
    if actual != expected:
        raise RuntimeError(f"{label}：预期 {expected}，实际 {actual}")
    print(f"通过 · {label} [{actual}]")


def replay():
    service.init()
    def admin(action, **data):
        return service.dispatch(action, data, "admin", "review-admin")
    def student(action, **data):
        return service.dispatch(action, data, "student", "review-student")

    ambiguous = admin("compile", source="绩点不低于3.5，须通过学院面试。" + FLOW, title=TITLE)
    check("发现无法从绩点判断的面试条件", len(ambiguous["issues"]) > 0, True)
    try:
        admin("publish", policy=ambiguous["policy"], confirm=True)
    except ValueError:
        print("通过 · 含待解释条款的制度被阻止发布")
    else:
        raise RuntimeError("不完整制度被发布")

    # These are deliberately different hypothetical policies, not edits made to
    # an actual school rule to make an application pass.
    draft = admin("compile", source="绩点不低于3.5。学分至少40。" + FLOW, title=TITLE)
    old = admin("publish", policy=draft["policy"], confirm=True)["id"]
    for gpa, credits, expected in [(3.49,40,"fail"), (3.5,40,"pass"), (3.5,None,"unknown")]:
        result = student("evaluate", id=old, profile={"gpa":gpa,"credits":credits})
        check(f"绩点 {gpa}，学分 {credits}", result["status"], expected)
    application = student("submit", id=old, profile={"gpa":3.5,"credits":40},
                          proof_texts={"a":"成绩单\n绩点3.5 学分40","b":"申请表\n校内模拟"})["id"]
    service.dispatch("approve", {"id":application,"accept":False,"note":"请核对成绩单盖章"},
                     "teacher", "review-teacher")
    check("退回原因传达给本人",student("inbox")[0]["reason"],"请核对成绩单盖章")
    original = application
    application = student("submit", id=old, original=original, profile={"gpa":3.5,"credits":40},
                          proof_texts={"a":"成绩单（已盖章）\n绩点3.5 学分40","b":"申请表\n校内模拟"})["id"]
    check("补正与原申请关联",student("inbox")[0]["original"],original)
    first = service.dispatch("approve", {"id":application,"accept":True}, "teacher", "review-teacher")
    check("辅导员审核后待终审", first["status"], "pending")
    check("管理员终审", admin("approve",id=application,accept=True)["status"], "approved")
    new = admin("compile",source="绩点不低于3.6。学分至少40。"+FLOW,title=TITLE)
    admin("publish",policy=new["policy"],confirm=True,previous_id=old)
    notice = student("updates")[0]
    check("制度更新后重新试算", (notice["old"],notice["new"]), ("pass","fail"))
    check("保留原审批结论", student("applications")[0]["status"], "approved")
    check("另一学生无法查看本人的更新", service.dispatch("updates", {}, "student", "other"), [])
    probe = advisor_probe()
    check("单份模拟制度 · 500 组模板提问的字段和资格核验",
          sum(r["结果"]=="一致" for r in probe["样本"]),500)
    print(f"本机规则问答 P95 为 {probe['P95 ms']:.4f} ms。未包含数据库、页面、文档检索或大模型。")


if __name__ == "__main__":
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as directory:
        service.DB = Path(directory) / "review.db"
        replay()
    print(f"复验完成 · Python {sys.version.split()[0]} · {time.perf_counter()-start:.2f} 秒")
