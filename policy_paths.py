"""可审计规则分支。每条路径内部同时满足，路径之间任选一条。"""
import re
from itertools import product

FLAGS={"hardship":"家庭经济困难","prize":"省级及以上竞赛一等奖","penalty":"有处分记录"}
EXAMPLE=("成绩排名前30%的学生可以申请，家庭经济困难学生放宽至前50%，"
         "获得省级以上竞赛一等奖者可以破格申请，但存在处分记录者除外。"
         "需提交成绩单和申请表。审批流程：辅导员→学院。")
TRIGGER=r"或|破格|放宽|处分|经济困难|任选|任一|一等奖|免除|豁免|任意一"
AWARD=r"(?:曾?获得|获)?省级(?:及以上|以上|或以上)竞赛一等奖"
AID=r"(?:经认定的?)?家庭经济困难(?:的?学生|者)?"
VETO=r"(?:但)?(?:(?:存在|有|受到)处分(?:记录)?(?:者|的学生)?(?:除外|不得申请|不予受理|不能申请)|(?:无|没有|不得有)处分(?:记录)?)"
MAX_ROUTES=24


def cross(xs,ys):
    if len(xs)*len(ys)>MAX_ROUTES:
        raise ValueError("申请路径超过 24 条，请按事项拆分")
    return [list(dict.fromkeys(a+b)) for a,b in product(xs,ys)]


def split_top(text,ops):
    depth=0
    start=0
    out=[]
    for i,ch in enumerate(text):
        if ch in "（(": depth+=1
        elif ch in "）)": depth-=1
        if not 0<=depth<=8:
            raise ValueError("请检查括号和嵌套层数")
        if not depth and ch in ops:
            out.append(text[start:i].strip())
            start=i+1
    if depth:
        raise ValueError("括号未闭合")
    return out+[text[start:].strip()]


def compile_paths(source,title,plain):
    policy=dict(title=title.strip() or source.splitlines()[0][:50],source=source,rules=[],materials=[],
                steps=[],unresolved=[],mode="local",reviewed=False)
    rules=policy["rules"]
    paths=[[]]
    gate=[]
    relax=None
    prize=None
    def atom(field,op,value,evidence):
        if len(rules)>=100:
            raise ValueError("条件超过 100 项")
        rules.append(dict(field=field,op=op,value=value,evidence=evidence))
        return len(rules)-1

    def predicate(text):
        text=text.strip()
        if not text: raise ValueError("条件不完整")
        if re.fullmatch(AWARD,text):
            return [[atom("prize","==",1,text)]]
        for sep in ("或","且"):
            parts=split_top(text,sep)
            if len(parts)==1: continue
            out=[] if sep=="或" else [[]]
            for part in parts:
                group=predicate(part)
                out=out+group if sep=="或" else cross(out,group)
                if len(out)>MAX_ROUTES: raise ValueError("可选路径过多")
            return out
        if text.startswith(("(","（")) and text.endswith((")","）")):
            return predicate(text[1:-1])
        if re.fullmatch(AID,text):
            return [[atom("hardship","==",1,text)]]
        if re.fullmatch(VETO,text):
            return [[atom("penalty","==",0,text)]]
        normalized=re.sub(r"^(?:成绩排名|专业成绩排名)","专业排名",text)
        q=plain(normalized,"单条")
        if q["unresolved"] or not q["rules"] or q["steps"] or q["materials"]:
            raise ValueError("请拆解或解释该条件")
        return [[atom(r["field"],r["op"],r["value"],text) for r in q["rules"]]]

    try:
        for line in re.split(r'[。；;\n]+',source):
            line=line.strip()
            if not line or (line.startswith("《") and line.endswith("》")): continue
            if re.match(r"^(?:需提交|须提交|需提供|须提供|申请材料[：:]|材料[：:]|提交材料[：:]|(?:审批流程|办理流程|流程)[：:])",line):
                q=plain(line,title)
                if q["unresolved"] or q["rules"] or re.search(r"破格|放宽|除外|不得申请",line):
                    policy["unresolved"].append(line)
                policy["materials"]+=q["materials"]
                policy["steps"]+=q["steps"]
                continue
            for clause in split_top(line,"，,"):
                if not clause: continue
                if re.fullmatch(VETO,clause):
                    gate.append(atom("penalty","==",0,clause))
                    continue
                m=re.fullmatch(AID+r"(?:的?排名)?(?:可)?放宽(?:至|到)(?:排名)?前\s*(\d+(?:\.\d+)?)\s*[%％]",clause)
                if m:
                    if relax: raise ValueError("存在多个放宽条件")
                    relax=[atom("hardship","==",1,clause),atom("rank","<=",float(m[1]),clause)]
                    continue
                if re.fullmatch(AWARD+r"(?:者|的学生)?可(?:以)?破格(?:申请|申报)",clause):
                    prize=atom("prize","==",1,clause)
                    continue
                raw=re.sub(r"(?:的学生|者)?(?:可以|可)申[请报]$","",clause)
                raw=re.sub(r"^(?:满足以下任一条件|申请条件|条件)[：:]","",raw)
                paths=cross(paths,predicate(raw))
        if relax or prize is not None:
            # 不擅自推断破格是否可以绕过其他强制要求。
            if len(paths)!=1 or len(paths[0])!=1:
                raise ValueError("有多项普通门槛，请用括号、且、或写清每条破格路径的适用范围")
            normal=rules[paths[0][0]]
            if normal["field"]!="rank" or normal["op"]!="<=":
                raise ValueError("请明确普通路径的排名要求")
            if relax and rules[relax[1]]["value"]<=normal["value"]:
                raise ValueError("放宽后的排名范围应更大")
            paths+=[p for p in (relax,[prize] if prize is not None else None) if p]
        if not rules or any(not (p+gate) for p in paths):
            raise ValueError("请补充申请条件")
        policy["routes"]=[{"name":("困难放宽" if p==relax else "竞赛破格" if p==[prize] else
                             "普通路径" if relax or prize is not None else f"路径 {i+1}"),
                           "ids":p+gate} for i,p in enumerate(paths)]
        policy["gates"]=gate
    except ValueError as exc:
        policy["unresolved"].append(str(exc)+" · "+str(locals().get("clause",locals().get("line","")))[:140])
    policy["materials"]=list(dict.fromkeys(policy["materials"]))
    return policy


def check_routes(p):
    if not p.get("routes"): return
    ids=set()
    for group in p["routes"]:
        if not group.get("ids") or any(type(i)!=int or i<0 or i>=len(p["rules"]) for i in group["ids"]):
            raise ValueError("路径引用无效")
        if not set(p.get("gates",[])).issubset(group["ids"]):
            raise ValueError("存在遗漏全局限制的路径")
        ids.update(group["ids"])
    if len(ids)!=len(p["rules"]): raise ValueError("有未纳入路径的条件")


def decision(p,rows):
    result=[]
    for path in p["routes"]:
        subset=[rows[i] for i in path["ids"]]
        failed=[r["field"] for r in subset if r["status"]=="fail"]
        missing=[r["field"] for r in subset if r["status"]=="unknown"]
        result.append(dict(name=path["name"],status="fail" if failed else "unknown" if missing else "pass",
                           failed=failed,missing=missing,ids=path["ids"]))
    best=min(result,key=lambda x:(["pass","unknown","fail"].index(x["status"]),len(x["failed"]),len(x["missing"])))
    return dict(status="unknown" if p["unresolved"] else best["status"],rows=rows,paths=result,chosen=best)


def explain(out):
    from rulelens_engine import FIELDS
    if not out.get("chosen"):return ""
    path=out["chosen"]
    if out["status"]=="pass":return f'你符合「{path["name"]}」的条件。只需满足一条完整路径，最终以人工审核为准。'
    if out["status"]=="unknown":
        return f'可先核对「{path["name"]}」，还需确认'+"、".join(FIELDS[x] for x in path["missing"])+"。"
    return "暂时没有通过的路径。"+"。".join(t["name"]+"未满足"+"、".join(FIELDS[f] for f in t["failed"]) for t in out["paths"])+"。"


def options(p):
    from rulelens_engine import FIELDS
    def render(i):
        r=p["rules"][i]
        if r["field"] in FLAGS:
            return FIELDS[r["field"]] if r["value"] else "无处分记录"
        return FIELDS[r["field"]]+r["op"]+f'{r["value"]:g}'+("%" if r["field"] in ("rank","moral") else "")
    return [g["name"]+" · "+" 且 ".join(render(i) for i in g["ids"]) for g in p.get("routes",[])]

