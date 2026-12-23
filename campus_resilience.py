"""Paired scenario experiments. No student or policy record is written here."""
from campus_access import scoring, target, run_path, preference, clock

SHOCKS=("排队变长","雨天步行变慢","接驳车途中延误","收件窗口提前关闭","集中到访")


def perturb(items,config,kind,amount):
    if kind not in SHOCKS or not isinstance(amount,int) or not 0<=amount<=60:
        raise ValueError("请核对压力场景和强度。")
    c=dict(config)
    if kind==SHOCKS[3]:
        c["end"]-=amount
    changed=[]
    for ident,(start,queue,walk,ride,desk) in items:
        # Bunch arrivals towards 16:30. Keep the number and identities of people fixed.
        if kind==SHOCKS[4]:
            start+=min(990-start,amount)
        changed.append((ident,(start,queue+amount*(kind==SHOCKS[0]),walk+amount*(kind==SHOCKS[1]),
                               ride+amount*(kind==SHOCKS[2]),desk)))
    return changed,c


def passes(plan,n,pct):
    return not plan["gap"] and plan["stepfree"]*100>=n*pct


def experiment(result,selected,kind,amount,pct):
    items=result["items"]
    n=len(items)
    if not n or not 1<=pct<=100:
        raise ValueError("需要有资格样本和有效的覆盖目标。")
    c=result["base"]["config"]
    mask=selected["mask"]
    scenarios,conf=perturb(items,c,kind,amount)
    plans=[scoring(conf,scenarios,p["mask"]) for p in result["plans"]]
    stress=next(p for p in plans if p["mask"]==mask)
    fix=target(plans,n,pct)
    feasible=[p for p in plans if p["cost"]<=result["budget"]]
    cheap=min(feasible,key=lambda p:preference(p,True))
    reach=min(feasible,key=lambda p:preference(p,False))
    proposed=fix or cheap
    rows=[]
    for (ident,old),(_,new) in zip(items,scenarios):
        def paths(plan,values):
            return [run_path(plan["config"],*values,adapt=access) for access in (False,True)]
        original,hit,repaired=paths(selected,old),paths(stress,new),paths(proposed,new)
        rows.append(dict(id=ident,params=new,original=original,before=hit,after=repaired,
                         lost=original[1]["ok"] and not hit[1]["ok"],fixed=not hit[1]["ok"] and repaired[1]["ok"],
                         displaced=hit[1]["ok"] and not repaired[1]["ok"],diff=hit[0]["ok"]!=hit[1]["ok"]))
    rows.sort(key=lambda r:(not r["lost"],not r["displaced"],not r["fixed"],r["before"][1]["ok"],r["id"]))
    # Fairness can recover as more people fail. Check every integer, never bisect this condition.
    first=None
    curve=[]
    for i in range(31):
        if first is not None and i%5:
            continue
        args,setup=perturb(items,c,kind,i)
        p=scoring(setup,args,mask)
        if first is None and not passes(p,n,pct):
            first=i
        if i%5==0:
            curve.append((i,p["normal"],p["stepfree"],p["gap"]))
    debate=deliberate(plans,scenarios,stress,result["budget"],pct)
    return dict(n=n,kind=kind,amount=amount,pct=pct,first=first,selected=selected,stress=stress,debate=debate,
                ok=passes(stress,n,pct),fix=fix,proposed=proposed,cheap=cheap,reach=reach,
                budget=result["budget"],curve=curve,rows=rows,plans=len(plans),unknown=result["unknown"])


def deliberate(plans,items,selected,budget,pct):
    """Propose independently, then challenge each proposal against the same hard constraints."""
    n=len(items)
    cap=[p for p in plans if p["cost"]<=budget]
    equal=min(cap,key=lambda p:preference(p,True))
    coverage=min(cap,key=lambda p:preference(p,False))
    cheapest=target(plans,n,pct)
    safety=min(cap,key=lambda p:(-min(p["stepfree"],p["normal"]),p["gap"],p["cost"],p["mask"]))
    proposals=[("机会公平",equal),("办结效率",coverage),("弱势路线保障",safety),("最低达标成本",cheapest)]
    checks=[]
    for title,p in proposals:
        if not p:continue
        issues=[]
        if p["cost"]>budget:issues.append(f'超预算 {p["cost"]-budget} 点')
        if p["gap"]:issues.append(f'{p["gap"]} 人路线结果不同')
        if min(p["normal"],p["stepfree"])*100<n*pct:issues.append("覆盖未达标")
        lost=[ident for ident,params in items
              if run_path(selected["config"],*params,adapt=True)["ok"]
              and not run_path(p["config"],*params,adapt=True)["ok"]]
        checks.append(dict(role=title,proposal=p["mask"],cost=p["cost"],actions=p["actions"],
                           normal=p["normal"],stepfree=p["stepfree"],issues=issues,lost=lost))
    return checks


def agenda(x,api,opener=None):
    """Optional external model chooses verified discussion points. No raw free text is displayed."""
    import json
    import urllib.request
    if not api or not api["base"].startswith("https://"):raise ValueError("未配置接口")
    facts=[{k:v for k,v in r.items() if k not in ("lost","actions")} | {"affected":len(r["lost"])}
           for r in x["debate"]]
    data=dict(model=api["model"],temperature=0,messages=[
        dict(role="system",content="你是试办会议主持人。按超预算、路线不公平、有人失去机会等风险的紧迫性对各方提案排序。仅返回包含每个角色名称一次的JSON字符串数组，不返回理由。"),
        dict(role="user",content=json.dumps(facts,ensure_ascii=False))])
    req=urllib.request.Request(api["base"].rstrip("/")+"/chat/completions",data=json.dumps(data).encode(),
        headers={"Content-Type":"application/json","Authorization":"Bearer "+api["key"]})
    with (opener or urllib.request.urlopen)(req,timeout=12) as resp:
        text=json.load(resp)["choices"][0]["message"]["content"]
    order=json.loads(text.strip().removeprefix("```json").removesuffix("```"))
    if not isinstance(order,list) or sorted(order)!=sorted(r["role"] for r in facts):
        raise ValueError("未通过提案核对")
    return order


def council(x):
    """Six deterministic checks over one scenario. Each statement cites its inputs."""
    s,p,n=x["stress"],x["proposed"],x["n"]
    affected=[r for r in x["rows"] if r["lost"]]
    downside=sum(r["displaced"] for r in x["rows"])
    money=p["cost"]-x["budget"]
    alt,reach=x["cheap"],x["reach"]
    current=f'普通路线 {s["normal"]}/{n}，无障碍路线 {s["stepfree"]}/{n}。'
    witness="没有新增延误导致的无障碍未办结。"
    if affected:
        r=affected[0]
        witness=(f'无障碍路线新增 {len(affected)} 人赶不上。#{r["id"]} 原可办完，'
                 f'现在 {clock(r["before"][1]["stamp"])} 才能完成取章步骤，首个障碍为{r["before"][1]["reason"]}。')
    dissent=(f'预算内追求总办结次数可达 {reach["served"]} 次，但有 {reach["gap"]} 人结果不同。'
             f'优先公平则 {alt["served"]} 次、{alt["gap"]} 人结果不同。' if reach["mask"]!=alt["mask"]
             else f'预算内两种优先顺序选中同一组合，共办完 {reach["served"]} 人次。')
    verdict=("当前方案仍达标。可比较更低成本方案是否会减少覆盖人数。" if x["ok"] and p["cost"]<s["cost"] else
             "保留原方案，当前压力下仍达标。" if x["ok"] else
             "现有措施无法同时达标，需重设办理窗口或增设服务点。" if not x["fix"] else
             f"建议先申请增加 {money} 点，再复验。不得按当前预算直接采用。" if money>0 else
             "建议用预算内的达标组合再试办。")
    return [("学生体验",witness),("机会公平",current+f'其中 {s["gap"]} 人因路线不同得到不同结果。'),
            ("经费核算",f'可用 {x["budget"]} 点。'+(f'最低达标成本 {p["cost"]} 点。' if x["fix"] else '没有达标组合。')+dissent),
            ("资源调度",f'比较了 {x["plans"]} 种组合。备选措施为'+("、".join(p["actions"]) or "维持原安排")+"。"),
            ("反例核查",f'换到备选后，无障碍路线有 {downside} 人从办得完变为办不完。另有 {x["unknown"]} 人资格待核，未纳入。'),
            ("综合建议",verdict+"模拟不能替代现场核实，发布仍需管理员确认。")]
