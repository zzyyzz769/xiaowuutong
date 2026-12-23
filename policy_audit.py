"""Find short, reproducible witnesses to changes in eligibility on a finite test set."""
from rulelens_engine import evaluate, test_cases, inspect, FIELDS, WHOLE_FIELDS, valid_input, num
from itertools import chain
from decimal import Decimal
from collections import Counter


def challenge(current,previous=None):
    outcomes=Counter()
    changed={}
    seen=set()
    checked=0
    examples={}
    policies=[current]+([previous] if previous else [])
    for case in chain.from_iterable(test_cases(p) for p in policies):
        profile=case["profile"]
        key=tuple(sorted(profile.items()))
        if key in seen:continue
        seen.add(key)
        current_state=evaluate(current,profile)["status"]
        outcomes[current_state]+=1
        if previous:
            old=evaluate(previous,profile)["status"]
            if old!=current_state:
                changed.setdefault((old,current_state),dict(before=old,after=current_state,profile=profile))
    for case in test_cases(current):
        profile=case["profile"]
        if evaluate(current,profile)["status"]!="pass":continue
        for rule in current["rules"]:
            f=rule["field"]
            if f in examples or f not in profile:continue
            step=Decimal(1) if f in WHOLE_FIELDS else Decimal("0.01")
            limit=num(rule["value"])
            for left,right in ((limit-step,limit),(limit,limit+step)):
                if not all(valid_input(f,v) for v in (left,right)):continue
                a,b=({**profile,f:float(v)} for v in (left,right))
                ra,rb=(evaluate(current,s)["status"] for s in (a,b))
                checked+=1
                if set((ra,rb))=={"pass","fail"}:
                    examples[f]=dict(field=f,first=a,second=b,before=ra,after=rb,evidence=rule["evidence"])
                    break
    return dict(counts=dict(outcomes),n=len(seen),checks=checked,pairs=list(examples.values()),
                issues=inspect(current),changes=list(changed.values()))


def verify_source(p,reference):
    """Recompute simple policies too, even if an upstream preview was already checked."""
    if p.get("routes") or reference.get("routes"):
        return all(reference.get(k)==p.get(k) for k in ("routes","rules","gates","steps","materials","unresolved"))
    def signature(policy):
        return Counter((r["field"],r["op"],num(r["value"])) for r in policy["rules"])
    if reference["unresolved"] or any(p[k]!=reference[k] for k in ("steps","materials")):
        return False
    return signature(p)==signature(reference) and all(
        any(r["evidence"] in src["evidence"] and r["field"]==src["field"] and r["op"]==src["op"]
            and num(r["value"])==num(src["value"]) for src in reference["rules"]) for r in p["rules"])


def audit_view(current,previous):
    import streamlit as st
    import json
    from growth import STATUS
    def describe(row):
        return "　".join(FIELDS[k]+(" 未提供" if v is None else f" {v:g}") for k,v in row.items())
    report=challenge(current,previous)
    with st.expander("找出只差一步的两份申请",expanded=bool(report["changes"])):
        st.caption(f'检查 {report["n"]} 组不同的构造输入，完成 {report["checks"]} 次相邻值比较。以下展示找到的反例，不代表实际通过率。')
        if report["issues"]:st.warning("有待复核问题，请先解决标出的原文疑点。")
        if previous:
            if not report["changes"]:st.caption("本次有限测试没有发现结论变化，仍需人工对照正文。")
            for row in report["changes"]:
                st.write("对照版"+STATUS[row["before"]]+" → 本版"+STATUS[row["after"]])
                st.text(describe(row["profile"]))
        if report["pairs"]:
            pairs=report["pairs"]
            index=st.selectbox("只改变一个条件",range(len(pairs)),format_func=lambda i:FIELDS[pairs[i]["field"]])
            pair=pairs[index]
            f=pair["field"]
            for col,k,state in zip(st.columns(2),("first","second"),("before","after")):
                col.metric(FIELDS[f],f'{pair[k][f]:g}',border=True)
                col.write(STATUS[pair[state]])
            shared={k:v for k,v in pair["first"].items() if k!=f}
            if shared:st.caption("其余条件保持相同　"+describe(shared))
            st.text("原文　"+pair["evidence"])
        else:
            st.caption("未找到相邻值翻转。可检查是否为不可能满足的条件或存在其他通过路径。")
        st.download_button("导出临界值与版本差异",json.dumps(dict(synthetic=True,current=current,previous=previous,
                           audit=report),ensure_ascii=False,indent=2),"policy-audit.json","application/json")
