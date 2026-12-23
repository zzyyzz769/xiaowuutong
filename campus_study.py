"""可复验的合成规则压力测试和匿名配对试用统计。只用标准库。"""
import csv
from io import StringIO
import itertools
import json
import re
from statistics import median
from rulelens_engine import compile_local, evaluate
from campus_funding import plan_body,propose

HEADER="匿名编号,角色,任务,人工秒数,校务通秒数,人工成功,校务通成功,人工答案正确,校务通答案正确,同意统计"
TASKS=["查条件","填申请","审制度","选方案"]


def trial_kit():
    """Counterbalanced task sheets. Never prefill outcomes, consent or personal details."""
    from io import BytesIO
    from zipfile import ZipFile,ZIP_DEFLATED
    cases={
        "查条件":("申请人绩点 3.50，专业前 20%，没有挂科。能否申请？","申请人绩点 3.49，专业前 18%，没有挂科。能否申请？"),
        "填申请":("表上绩点 3.60，成绩单 3.20，缺少什么处理步骤？","表上绩点 3.60，成绩单 3.60，申请表缺失。能否提交？"),
        "审制度":("另加一条「绩点低于 3.5」。能直接发布吗？","另加一条「特殊情况由学院决定」。能直接发布吗？"),
        "选方案":("预算 100 万元，每人 3000 元，342 人合格。最多覆盖几人？还差多少元？","预算 80 万元，每人 3000 元，312 人合格。最多覆盖几人？还差多少元？")}
    ref="虚构奖学金。绩点不低于3.5。专业排名前20%。无挂科记录。需提交成绩单和申请表。审批流程：辅导员→学院。"
    instructions="""匿名配对试用。请先征求自愿同意，退出者不录入。不要记录姓名、学号或任何真实材料。
每人仅使用分配的匿名编号。学生做前两项，教师做后两项。单项任务限时建议 180 秒。
按分组表交叉顺序完成相同任务的 A、B 两种情形。人工组查下方文字并使用纸笔，系统组使用隔离体验版。
每次从看到题目开始到口头给出答案为止，含操作时间。未完成记到超时，不得删去失败样本。
每人每任务一行，成功和答案正确分别填 0 或 1。仅保留同意者，最后一列填是。
在管理员的申办测试页导入记录。只对双方均完成且正确的配对计算节时，另外报告人数、成功与正确数。
同一人不重复计入同一类任务。实际记录请在代码仓库外另存，仅分享匿名汇总。"""
    answers="""查条件 A 刚好满足，仍需审批。B 未满足，绩点少 0.01。
填申请 A 不能直接提交，需核实并纠正不一致。B 需补申请表。
审制度 A 条件互相矛盾，应修订。B 缺少可执行条件，需人工解释。
选方案 A 333 人，差 26000 元。B 266 人，差 136000 元。"""
    buf=BytesIO()
    with ZipFile(buf,"w",compression=ZIP_DEFLATED) as z:
        def write(name,body):z.writestr(name,body.encode("utf-8-sig"))
        write("试用说明.txt",instructions)
        write("仅主持人查看的判分表.txt",answers)
        write("匿名记录.csv",HEADER+"\r\n")
        groups=["匿名编号,角色,第一次,第二次"]
        for role,prefix,size in [("学生","S",20),("教师","T",4)]:
            for i in range(size):
                order=("人工 A,系统 B","系统 B,人工 A","人工 B,系统 A","系统 A,人工 B")[i%4]
                groups.append(f"{prefix}{i+1:02d},{role},{order}")
        write("分组预案_非试用结果.csv","\r\n".join(groups))
        for i,label in enumerate("AB"):
            write("任务卡"+label+".txt",ref+"\n\n"+"\n\n".join(k+"　"+v[i] for k,v in cases.items()))
    return buf.getvalue()


def aggregate(raw):
    lines=csv.DictReader(StringIO(raw.lstrip("\ufeff")))
    if lines.fieldnames!=HEADER.split(","):raise ValueError("请按模板填写表头。")
    samples={}
    for line,row in enumerate(lines,2):
        if line>1001:raise ValueError("一次最多分析 1000 对任务。")
        uid,role,task,a,b,ok,win,correct,verified,consent=[row[k] for k in lines.fieldnames]
        if consent!="是":continue
        if (not all(row.values()) or None in row or not re.fullmatch(r"[A-Z][0-9]{2,4}",uid)
                or role not in ("学生","教师") or task not in TASKS or
                any(x not in ("0","1") for x in (ok,win,correct,verified))):
            raise ValueError(f"第 {line} 行请核对匿名编号、角色、任务和 0/1 结果。")
        if (uid,task) in samples:raise ValueError(f"第 {line} 行重复登记了同一人同一任务。")
        try:a,b=float(a),float(b)
        except ValueError:raise ValueError(f"第 {line} 行时长格式错误。") from None
        if not (0<a<=86400 and 0<b<=86400):raise ValueError("用时应在 0 到 86400 秒内。")
        samples[uid,task]=(role,a,b,int(ok),int(win),int(correct),int(verified))
    report=[]
    for role,task in itertools.product(["学生","教师"],TASKS):
        data=[s for (_,t),s in samples.items() if t==task and s[0]==role]
        if not data:continue
        timed=[x[1]-x[2] for x in data if all(x[3:])]
        report.append({"角色":role,"任务":task,"配对数":len(data),"人工成功":sum(x[3] for x in data),
                       "校务通成功":sum(x[4] for x in data),"人工正确":sum(x[5] for x in data),
                       "校务通正确":sum(x[6] for x in data),"双方均成功且正确":len(timed),
                       "中位节省秒数":round(median(timed),2) if timed else None})
    return report


def independently_check():
    counts=dict(total=0,exact=0,rank_only=0,unsafe=0)
    for x,y in [(10,30),(20,40),(23,57),(30,50),(40,65),(50,73),(60,88),(65,90),(70,95),(80,100)]:
        p=compile_local(plan_body(x,y,True),"合成资助")
        for r,h,w,d in itertools.product([0,x-.01,x,x+.01,y-.01,y,min(y+.01,100),100,None],*[ [0,1,None] ]*3):
            if d==1:expected="fail"
            elif w==1 or (r is not None and (r<=x or (h==1 and r<=y))):
                expected="pass" if d==0 else "unknown"
            elif r is not None and r>x and w==0 and (r>y or h==0):expected="fail"
            else:expected="unknown"
            actual=evaluate(p,dict(rank=r,hardship=h,prize=w,penalty=d))["status"]
            shortcut="unknown" if r is None else "pass" if r<=x else "fail"
            counts["total"]+=1
            counts["rank_only"]+=shortcut==expected
            counts["exact"]+=actual==expected
            counts["unsafe"]+=actual=="pass" and expected!="pass"
    return counts


def summary():
    return {"type":"合成边界组合，含重合边界，不代表学校准确率","test":independently_check(),
            "scenarios":[{k:v for k,v in p.items() if k not in ("ids","fund","policy","priority_list")} for p in
                         propose("资助",1000000,3000,1000,30,50,True,"演示")]}


if __name__=="__main__":
    data=summary()
    print(json.dumps(data,ensure_ascii=False,indent=2))
    if data["test"]["total"]!=data["test"]["exact"]:raise SystemExit(1)

