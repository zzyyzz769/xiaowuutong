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
            "scenarios":[{k:v for k,v in p.items() if k not in ("ids","fund","policy")} for p in
                         propose("资助",1000000,3000,1000,30,50,True,"演示")]}


if __name__=="__main__":
    data=summary()
    print(json.dumps(data,ensure_ascii=False,indent=2))
    if data["test"]["total"]!=data["test"]["exact"]:raise SystemExit(1)

