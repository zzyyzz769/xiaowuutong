"""嵌入原有沙盘和学生办理页。"""
import json
import streamlit as st
from campus_cards import ribbon, bars
from campus_funding import GOALS, SAMPLE, preferences, propose, analyze
from campus_access import fingerprint
from growth import STATUS


def money(e):
    f=e["fund"]
    return (f'每人 {f["unit"]:,} 元 · 已批 {f.get("used",0)} / {f["budget"]//f["unit"]} 个名额'
            +(" · 同组不可兼得「"+f["group"]+"」" if f["group"] else ""))


def planner(open_page):
    ribbon("校务通   /   资助政策推演","如果有 100 万元，怎样让更多人受益？",
           "在同一批合成学生上改变排名条件与分配方式，核对受益人数、缺口和互斥限制。",2)
    ss=st.session_state
    ss.setdefault("aid_base",1000000)
    def interpret():
        values=preferences(ss.budget_text)
        base=values.get("budget",ss.aid_base)
        new=base+values.get("delta",0)
        ss.aid_message=""
        if (values.get("unclear") or not 1<=new<=100000000 or not 1<=base<=100000000
                or values.get("unit",1)<1 or (not set(values)&{"budget","unit","delta"})):
            ss.aid_message="金额有歧义或超出范围，已保留原值。请核对下方控件。"
            return
        ss.aid_goal=values["goal"]
        if "unit" in values:ss.aid_unit=values["unit"]
        if "budget" in values or "delta" in values:
            ss.aid_base=base
            ss.aid_budget=new
    a,b=st.columns([5,1.3],vertical_alignment="bottom")
    st.session_state.setdefault("budget_text","预算100万元，每人3000元，兼顾学业和家庭困难")
    a.text_input("写下目标",key="budget_text")
    if st.session_state.pop("budget_autoread",False):
        interpret()
    b.button("读入目标",on_click=interpret,width="stretch")
    if ss.get("aid_message"):st.warning(ss.aid_message)
    st.caption("试试「把预算减少二十万元，困难学生优先」。增减始终相对原预算计算，重复读入不会重复扣减。")
    before=st.number_input("对照用原预算（元）",1,100000000,key="aid_base",step=10000)
    for key,v in dict(budget=1000000,unit=3000,goal=GOALS[2]).items():
        st.session_state.setdefault("aid_"+key,v)
    a,b,c=st.columns(3)
    budget=a.number_input("本期总预算（元）",1,100000000,key="aid_budget",step=10000)
    unit=b.number_input("每人金额（元）",1,100000000,key="aid_unit",step=100)
    n=c.select_slider("合成学生人数",[500,1000,2000,3000,5000],value=1000)
    a,b=st.columns(2)
    normal=a.slider("普通路径排名前（%）",5,75,30,5)
    relaxed=b.slider("困难路径排名前（%）",10,100,50,5)
    with st.expander("调整业务名称、互斥组和破格条件"):
        title=st.text_input("资助名称","学业发展助学金",max_chars=48).strip()
        group=st.text_input("同一期不能兼得的资助请填相同组名，可留空","本学年学业资助",max_chars=36).strip()
        prize=st.checkbox("允许省级及以上竞赛一等奖破格",True)
    if not title:
        st.warning("请填写资助名称。")
        return
    if relaxed<=normal or unit>budget:
        st.warning("困难路径的排名范围需更宽，单人金额不能超过总预算。请调整后再试。")
        return
    cases=propose(title,budget,unit,n,normal,relaxed,prize,group)
    goal=st.segmented_control("选择要研究的方案",GOALS,required=True,key="aid_goal")
    plan=next(p for p in cases if p["goal"]==goal)
    if budget!=before:
        from campus_funding import impact
        x=impact(plan,before)
        ribbon(f'同一资格条件与排序   /   {before:,} 元 → {budget:,} 元',
               f'可覆盖人数从 {x["old"]} 人变为 {x["now"]} 人',
               "　".join(f'{k}样本 {v[0]} → {v[1]} 人' for k,v in x["groups"].items()),1)
        bars(list(x["groups"]),[(key,[v[i] for v in x["groups"].values()]) for i,key in enumerate(("原预算","调整后"))],
             "原预算与调整预算按困难情况的覆盖人数",190)
        if x["restore"]:
            st.write(f'保留原名额还差 {x["restore"]:,} 元。'
                     + (f'若允许等额调整，每人最多发 {x["safe_unit"]:,} 元。' if x["safe_unit"] else '当前预算不足以每人发放 1 元。'))
        if x["changes"]:
            from collections import Counter
            name,count=Counter(r["学院"] for r in x["changes"]).most_common(1)[0]
            st.write(f'按变动人数，{name}位居首位，共 {count} 人。下表只展示合成编号，失去名额不等于资格被取消。')
            with st.expander(f'逐一核对 {len(x["changes"])} 个变动名额'):
                st.dataframe(x["changes"],hide_index=True,width="stretch",alt="预算增减使名额变动的合成样本及排序")
                st.download_button("保存预算影响明细",json.dumps(dict(synthetic=True,before=before,after=budget,goal=goal,unit=unit,**x),ensure_ascii=False),"changes.json")
    for col,k,label in zip(st.columns(4),["qualified","covered","need","high"],
                           ["符合资格","预算可覆盖","其中困难学生","其中排名前 10%"]):
        col.metric(label,f'{plan[k]:,} 人')
    bars(list(GOALS),[(label,[p[k] for p in cases]) for k,label in
         (("covered","可覆盖"),("need","困难学生"),("high","排名前 10%"))],"三套资助方案比较",235)
    st.write(f'选中方案 · 普通生前 {plan["rank"]}%，困难生前 {plan["relax"]}%。'
             f'预计使用 {plan["spent"]:,} 元，结余 {budget-plan["spent"]:,} 元。')
    if plan["shortfall"]:
        st.warning(f'若给所有符合资格的学生发放，还差 {plan["shortfall"]:,} 元。'
                   f'至少有 {plan["qualified"]-plan["covered"]} 人符合条件但暂时没有名额。')
    with st.expander("查看推演方法与受益人变化"):
        st.caption("扩大覆盖将两个排名范围各放宽 20 个百分点，按随机生成的样本编号取人。困难优先将普通门槛收紧 10 个百分点，困难放宽 15 个百分点，先按困难身份再按排名排序。兼顾方案把困难学生的排序值减 15，数值越小越优先。排名截在 1–100%。并列按编号。")
        st.caption("困难为模拟月收入不超过 3500 元的合成标签，竞赛和处分按固定随机种子生成，真实资格须另行认定。两项分组可能重叠。三种策略仅供比较，发布后保留金额、互斥组和资格规则，人工终审决定名额，系统不按模拟排序自动录取或付款。")
        st.dataframe([{"方案":p["goal"],"普通前 %":p["rank"],"困难前 %":p["relax"],"覆盖":p["covered"],
                       "相比选中新增":len(set(p["ids"])-set(plan["ids"])),"相比选中失去":len(set(plan["ids"])-set(p["ids"])),
                       "全覆盖缺口（元）":p["shortfall"]} for p in cases],hide_index=True)
    st.download_button("下载方案、规则与合成编号",json.dumps(dict(synthetic=True,n=n,cases=cases),ensure_ascii=False,indent=2),
                       "funding.json","application/json")
    st.markdown("#### 核对将生成的制度")
    st.write(plan["policy"]["source"])
    st.caption(money(plan)+" · 金额与名额另行确认。若需困难认定或获奖证明，请在发布前确认材料清单。")
    if st.session_state.get("rules_draft_source","") and not st.checkbox("允许将本次选定方案带入编辑框并替换未发布草稿"):
        return
    if st.button("生成资助业务草稿",type="primary"):
        st.session_state.rules_next_fund=dict(policy=plan["policy"],fund=plan["fund"],signature=fingerprint(plan["policy"]))
        open_page("制度编译")


def advisor(feed,record,rag,open_page,run):
    from growth_ui import local_model
    ribbon("我的校务   /   资助与申请","你想解决什么困难？","从当前业务中找机会，核对资格、材料和互斥项，再带到申请表。",0)
    a,b=st.columns([5,1],vertical_alignment="bottom")
    a.text_input("描述我的情况",placeholder=SAMPLE,key="help_query",max_chars=360)
    def fill():
        st.session_state.help_query=SAMPLE
    b.button("填入示例",on_click=fill)
    model=local_model(rag)
    assist=st.checkbox("用已配置的本机模型辅助查找业务",disabled=not model,
                       help="仅在勾选后，把描述与事项名称交给本机模型。所有金额与资格仍单独计算。")
    text=st.session_state.help_query.strip()
    if not text:
        st.caption("下方仍可逐一检查全部事项。")
        return
    inbox=run("inbox")
    signature=(text,record.get("revision"),[(e["id"],e.get("fund")) for e in feed],[(a["id"],a["status"]) for a in inbox])
    if assist:
        if st.button("开始本机辅助规划"):
            with st.spinner("本机模型正在查找业务，规则引擎会再核对一遍。"):
                st.session_state.help_check=(signature,analyze(text,record.get("profile",{}),feed,inbox,model))
        cached=st.session_state.get("help_check")
        if not cached or signature!=cached[0]:
            st.caption("点击开始后将把本次描述发送给本机模型。")
            return
        result=cached[1]
    else:
        result=analyze(text,record.get("profile",{}),feed,inbox)
    if not result["rows"]:
        st.warning("目录里没找到对应事项。请在下方查看所有业务，或换成具体事项名称。")
        return
    for names in result["conflicts"]:
        st.warning("以下事项同组只能获批一项，请比较后选择。"+"、".join(names))
    for i,row in enumerate(result["rows"]):
        with st.container(border=True):
            st.markdown(("##### 先核对 · " if i==0 else "##### ")+row["title"])
            st.write((row["block"] or STATUS[row["status"]])+"　·　"+(row["due"] or "未设截止日期"))
            st.write(row["why"])
            if row["fund"]:st.caption(money(row))
            st.write("请准备 "+"、".join(row["materials"]) if row["materials"] else "未列出指定材料，请向经办人确认。")
            st.caption(" → ".join(row["steps"])+(" · 进入申请可按课表找空档" if row["steps_ready"] else ""))
            if row["id"]>0 and not row["block"] and row["status"]!="fail":
                if st.button("带入申请并安排时间" if row["steps_ready"] else "带入申请并核对材料",key=f'assist_{row["id"]}'):
                    st.session_state.growth_choice=row["id"]
                    st.session_state.filing_seed={"pid":row["id"],"values":row["values"],
                        "owner":st.session_state.user["username"],"origin":"申请建议"}
                    open_page("协同申办")
    with st.expander("查看查找、预审与复核记录"):
        for i,t in enumerate(result["trace"],1):st.write(f"{i}　{t}")
        st.caption("建议按可办理状态、资格、截止时间、金额排序。金额为每人标准，未获批前不占用名额。")
        st.download_button("保存本人行动清单",json.dumps(result,ensure_ascii=False,indent=2),
                           "my-plan.json","application/json")
    st.divider()

