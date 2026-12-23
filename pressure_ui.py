"""Stress tests and public explanations for a synthetic cohort."""
import json
from collections import Counter
import streamlit as st
from campus_cards import chart, ribbon
from campus_resilience import experiment, council, SHOCKS


@st.cache_data(max_entries=12,show_spinner=False)
def compute(result,alt,kind,amount,pct):
    return experiment(result,alt,kind,amount,pct)


def flow(rows):
    totals=Counter()
    for r in rows:
        groups=[title+("办完" if r[k][1]["ok"] else "未办完")
                for title,k in [("原先 · ","original"),("受压 · ","before"),("备选 · ","after")]]
        totals.update(zip(groups,groups[1:]))
    nodes=list(dict.fromkeys(s for edge in totals for s in edge))
    chart([dict(type="sankey",left=5,right=125,top=14,bottom=12,nodeWidth=14,nodeGap=22,
                draggable=False,emphasis=dict(focus="adjacency"),
                data=[dict(name=n,itemStyle={"color":"#cd714d" if "未" in n else "#26846c"}) for n in nodes],
                links=[dict(source=a,target=b,value=n) for (a,b),n in totals.items()],
                lineStyle=dict(color="gradient",opacity=.33,curveness=.55))],210,
          "无障碍路线在原场景、压力场景和调整后的办结流向")


def panel(result,alt,tag,replay,adopt,api=None):
    a,b,c=st.columns([1.4,1,1])
    kind=a.selectbox("如果发生了…",SHOCKS,key=tag+"risk")
    amount=b.slider("集中推迟出发（分钟）" if kind==SHOCKS[4] else "变化（分钟）",0,30,10,key=tag+"delay")
    pct=c.slider("每条路线至少办完（%）",50,100,80,5,key=tag+"pct")
    st.caption("逐人对照两种路线。只有两条路线都达到目标，且每个人换路线都不影响成败，才算达标。")
    if kind==SHOCKS[4]:
        st.caption("每个人出发时间向 16:30 推迟，最迟到 16:30。人数不变，不预测客流排队长度。")
    with st.spinner("正在复算同一批人并寻找最低成本组合…"):
        x=compute(result,alt,kind,amount,pct)
    hit,fix,proposal=x["stress"],x["fix"],x["proposed"]
    first=x["first"]
    msg=("不施加压力时就未达标" if first==0 else "在 0 至 30 分钟内均达标" if first is None
         else f"第 {first} 分钟首次不达标")
    ribbon("压力测试   /   合成样本   ·   "+msg,
           f'{kind} {amount} 分钟，{"仍达标" if x["ok"] else "未达标"}',
           f'共 {x["n"]} 人，无障碍路线有 {sum(r["lost"] for r in x["rows"])} 人从来得及变成赶不上。'
           +("最低成本为 "+str(fix["cost"])+" 点。" if fix else "现有组合都无法达标，以下展示预算内优先缩小差距的备选。"),
           0 if x["ok"] else 1)
    for col,p,name in zip(st.columns(3),(alt,hit,proposal),("正常","受压","受压后换方案")):
        col.metric(name+" · 无障碍办完",f'{p["stepfree"]} / {x["n"]}')
        col.caption(f'普通 {p["normal"]} 人 · 差异 {p["gap"]} 人 · {p["cost"]} 点')
    view=st.segmented_control("查看影响",["人员流向","压力曲线","逐人回放"],required=True,default="人员流向",key=tag+"trend")
    if view=="压力曲线":
        chart([dict(name=name,type="line",data=[r[i] for r in x["curve"]],symbolSize=7)
               for i,name in enumerate(("普通办完","无障碍办完","差异人数"),1)],245,
              "每五分钟抽样，首次失守按逐分钟计算",legend=dict(bottom=0),grid=dict(left=46,right=24,top=18,bottom=58),
              xAxis=dict(type="category",data=[str(r[0])+" 分" for r in x["curve"]]),yAxis=dict(type="value",minInterval=1),
              tooltip=dict(trigger="axis",renderMode="richText"))
        st.caption("图上每 5 分钟取一点，首次不达标从 0 分钟起逐分钟搜索。")
    elif view=="人员流向":
        flow(x["rows"])
        st.caption("每条流带代表一组走无障碍路线的人。悬停看人数，切到逐人回放查原因。")
    else:
        subset=st.selectbox("筛选无障碍路线",["全部","受压后新增赶不上","被备选挽回","换方案后反而赶不上"])
        field={"受压后新增赶不上":"lost","被备选挽回":"fixed","换方案后反而赶不上":"displaced"}.get(subset)
        rows=[r for r in x["rows"] if not field or r[field]]
        if rows:
            i=st.selectbox("对照受压时的两种方案",range(len(rows)),
                           format_func=lambda j:f'#{rows[j]["id"]} · '+(rows[j]["before"][1]["reason"] or "可办完"))
            replay(rows[i],hit,proposal)
        else:
            st.info("该组没有样本。")
    notes=council(x)
    st.markdown("#### 联合复核")
    st.write(notes[-1][1])
    with st.expander("核对各方依据与不同意见"):
        st.caption("六项本地计算依次核查同一批样本。这里展示计算结论，不代表校方真实意见。")
        for role,reason in notes[:-1]:
            st.markdown("**"+role+"**　"+reason)
        st.caption("各方分别追求最小差距、最高总办结次数、最低路线覆盖最大化、达标成本最低。前三项受预算限制。相同方案可以获得多方推荐。")
        order=[r["role"] for r in x["debate"]]
        if api:
            st.caption("可选用本次登录配置的问答 API 排序。只发送模拟汇总与风险类别，不发原文、个人编号或申请。")
            if st.button("用模型安排讨论顺序"):
                from campus_resilience import agenda
                try:order=agenda(x,api)
                except (OSError,ValueError,IndexError,KeyError,TypeError,AttributeError):
                    st.info("模型未能给出可核对的顺序，保留本地顺序。")
                else:st.caption("本次按模型建议排序，以下人数、异议和预算均由程序独立计算。")
        st.dataframe([{"立场":r["role"],"点数":r["cost"],"普通":r["normal"],"无障碍":r["stepfree"],
                       "无障碍新增受损":len(r["lost"]),"异议":"、".join(r["issues"]) or "满足目标",
                       "措施":"、".join(r["actions"]) or "原安排"}
                      for r in sorted(x["debate"],key=lambda r:order.index(r["role"]))],
                     hide_index=True,width="stretch",alt="按目标分列的提案和逐项复核结果")
    st.write("备选措施　"+("、".join(proposal["actions"]) or "维持原安排"))
    if fix and fix["mask"]!=alt["mask"]:
        delta=max(0,fix["cost"]-x["budget"])
        if delta:st.warning(f"还需 {delta} 点模拟预算。仅在试办中调整预算，不改已发布制度。")
        label="切换到低成本方案并复算" if x["ok"] else "切换到达标方案并复算"
        st.button(label,key=tag+"fix",on_click=adopt,args=(fix,),type="primary")
    st.download_button("保存压力测试与逐人依据",json.dumps(dict(synthetic=True,checks=notes,**x),ensure_ascii=False),
                       "resilience.json","application/json")
    st.caption("切回常规试办可核对地点及带回编辑。压力情景仅用于测试，不会写入正式安排。")
