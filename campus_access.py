"""资格以校务通制度引擎为准。单独测算截止日下午的两站办理安排。"""
from __future__ import annotations
from datetime import datetime, time, timedelta
from collections import Counter
from random import Random
import hashlib
import json

START = 13*60
DEFAULT = dict(stamp=990, end=1020, bus=20, access=3, extra=False, saved=0,
               first="东区学院办公室", last="西区学生服务中心")
MEASURES = (("延长取章 30 分钟",2),("延长收件 20 分钟",3),("每班均可无障碍乘坐",4),
            ("班次中间加车",2),("自助取章最多节约 10 分钟",2))
REASONS = ("取章时间太短","接驳赶不上","收件截止过早","与本人日程冲突","其他办理困难")


def clock(m):
    return f"{m//60:02d}:{m%60:02d}"


def fingerprint(policy):
    fields={k:policy.get(k) for k in ("source","title","rules","materials","steps","unresolved","routes","gates")}
    return hashlib.sha256(json.dumps(fields,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def check_plan(data):
    if not isinstance(data,dict) or set(data)!=set(DEFAULT):
        raise ValueError("办理安排不完整，请重新试办。")
    for key,lo,hi in (("stamp",START+5,1190),("end",START+5,1240),("bus",5,60),("access",1,6),("saved",0,10)):
        if type(data[key]) is not int or not lo<=data[key]<=hi:
            raise ValueError("请核对办理时间、班次和用时。")
    if type(data["extra"]) is not bool:
        raise ValueError("请核对加班车设置。")
    for key in ("first","last"):
        if not isinstance(data[key],str) or not 1<=len(data[key].strip())<=48:
            raise ValueError("请填写两个实际办理地点，各不超过 48 字。")
    return dict(data)


def describe(c):
    return (f'{c["first"]} 盖章至 {clock(c["stamp"])}，{c["last"]} 收件至 {clock(c["end"])}。'
            f'13:00 起每 {c["bus"]} 分钟一班，'
            +("每班均可无障碍乘坐。" if c["access"]==1 else f'从首班起每 {c["access"]} 班有一班可无障碍乘坐。')
            +("两班中间加开一班车。" if c["extra"] else "")
            +(f'自助取章最多减少 {c["saved"]} 分钟。' if c["saved"] else ""))


def change(c,mask):
    return {**c, "stamp":c["stamp"]+30*bool(mask&1), "end":c["end"]+20*bool(mask&2),
            "access":1 if mask&4 else c["access"],"extra":c["extra"] or bool(mask&8),
            "saved":10 if mask&16 else c["saved"]}


def run_path(c,ready,queue,walk,ride,desk,adapt=False):
    stamp=ready+max(1,queue-c["saved"])
    arrive=stamp+walk
    gap=c["bus"]*(c["access"] if adapt else 1)
    depart=START+((arrive-START+gap-1)//gap)*gap
    earlier=depart-gap//2
    if c["extra"] and (not adapt or c["access"]==1) and earlier>=arrive:
        depart=earlier
    finish=depart+ride+desk
    reason=(REASONS[0] if stamp>c["stamp"] else
            REASONS[1] if depart>arrive and finish>c["end"] and arrive+ride+desk<=c["end"] else
            REASONS[2] if finish>c["end"] else "")
    return dict(start=ready,stamp=stamp,arrive=arrive,depart=depart,land=depart+ride,
                finish=finish,reason=reason,ok=not reason)


def case(s):
    # 同一编号在不同门槛、政策及预算下保持相同的通行假设。
    rng=Random(81173+s["编号"])
    return (rng.randrange(810,991,5),rng.choice((5,10,15,20)),rng.choice((3,6,9,12)),
            rng.choice((16,22)),rng.choice((4,7,10,13)))


def scoring(c,items,mask):
    conf=change(c,mask)
    violations=Counter()
    served=gap=normal=stepfree=0
    for _,p in items:
        a=run_path(conf,*p)
        b=run_path(conf,*p,adapt=True)
        normal+=a["ok"]
        stepfree+=b["ok"]
        served+=a["ok"]+b["ok"]
        gap+=a["ok"]!=b["ok"]
        for t in (a,b):
            if not t["ok"]:
                violations[t["reason"]]+=1
    edits=[action for i,action in enumerate(MEASURES) if mask&(1<<i)]
    return dict(config=conf,mask=mask,normal=normal,stepfree=stepfree,served=served,gap=gap,
                cost=sum(c for _,c in edits),actions=[x for x,_ in edits],causes=dict(violations))


def preference(v,equal_first):
    criteria=(v["gap"],-v["served"]) if equal_first else (-v["served"],v["gap"])
    return (*criteria,v["cost"],v["mask"])


def target(plans, pairs, percent):
    """穷举全部可实施组合，反求两条路线结果相同且达到覆盖目标的最低成本。"""
    return min((v for v in plans if not v["gap"] and v["stepfree"]*100>=pairs*percent),
               key=lambda v:(v["cost"],-v["served"],v["mask"]),default=None)


def stress(students,settings,budget,equal_first=True):
    c=check_plan(settings)
    items=[(s["编号"],case(s)) for s in students if s["试算"]=="pass"]
    order=lambda v:preference(v,equal_first)
    valid=[i for i in range(32) if change(c,i)["end"]<=1240 and change(c,i)["stamp"]<=1190
           and all(not (i & bit) or change(c,bit)!=c for bit in (4,8,16))]
    plans=[scoring(c,items,m) for m in valid]
    best=min((x for x in plans if x["cost"]<=budget),key=order)
    base=plans[0]
    return dict(total=len(students),pairs=len(items),budget=budget,equal_first=equal_first,best=best,base=base,plans=plans,
                items=items,unknown=sum(s["试算"]=="unknown" for s in students))


def traces(result,alt):
    rows=[]
    for ident,p in result["items"]:
        old=[run_path(result["base"]["config"],*p,adapt=i) for i in (False,True)]
        new=[run_path(alt["config"],*p,adapt=i) for i in (False,True)]
        fixed=not old[1]["ok"] and new[1]["ok"]
        diff=old[0]["ok"]!=old[1]["ok"]
        rows.append(dict(id=ident,params=p,before=old,after=new,fixed=fixed,diff=diff))
    return sorted(rows,key=lambda x:(not x["diff"],not x["fixed"],x["before"][1]["ok"],x["id"]))


def find_slot(c,day,earliest,queue,walk,ride,desk,adapt,events,buffer=10):
    """包含乘车和等候的完整区间不得撞上已知安排。遇冲突跳至最晚结束时间后。"""
    origin=datetime.combine(day,time.min)
    limit=min(c["stamp"],c["end"])
    ready=max(START,earliest)
    blocks=[]
    while ready<limit:
        path=run_path(c,ready,queue,walk,ride,desk,adapt=adapt)
        if not path["ok"]:
            return None,blocks,path["reason"]
        start=origin+timedelta(minutes=ready-buffer)
        end=origin+timedelta(minutes=path["finish"]+buffer)
        hits=[e for e in events if e[0]<end and e[1]>start]
        if not hits:
            return path,blocks,""
        blocks.extend(hits)
        ready=int(((max(e[1] for e in hits)-origin).total_seconds()+59)//60)+buffer
    return None,blocks,REASONS[3] if blocks else "已过办理时间"


def latest_slot(c,day,earliest,queue,walk,ride,desk,adapt,events,buffer=10):
    """逆推每一分钟，避免把不同课间的可行时间误当成连续空档。"""
    origin=datetime.combine(day,time.min)
    for ready in range(min(c["stamp"],c["end"])-1,max(START,earliest)-1,-1):
        path=run_path(c,ready,queue,walk,ride,desk,adapt=adapt)
        if path["ok"]:
            a=origin+timedelta(minutes=ready-buffer)
            b=origin+timedelta(minutes=path["finish"]+buffer)
            if all(e[0]>=b or e[1]<=a for e in events):
                return path


def to_agenda(entry,path):
    origin=datetime.combine(datetime.fromisoformat(entry["due"]).date(),time.min)
    at=lambda k:origin+timedelta(minutes=path[k])
    c=entry["visit"]
    return [(at(a),at(b),f"{entry['title'][:60]} · {action}",place) for a,b,action,place in (
        ("start","stamp","取章",c["first"]),("stamp","land","前往收件处",f'乘 {clock(path["depart"])} 班车'),
        ("land","finish","交材料",c["last"]))]
