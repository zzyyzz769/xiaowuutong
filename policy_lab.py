"""Synthetic population only. No real profiles enter this module."""
from pathlib import Path
import json
import pandas as pd
import streamlit as st


def impact_table(students, minimum):
    data = pd.DataFrame(students)
    known = (data["旧版"]!="unknown") & (data["试算"]!="unknown")
    observed = data[known].copy()
    if observed.empty:
        return [], []
    observed["old"] = observed["旧版"].eq("pass")
    observed["new"] = observed["试算"].eq("pass")
    def rates(group):
        a,b = group.old.mean()*100, group.new.mean()*100
        return {"样本":len(group),"旧版 %":round(a,2),"试算 %":round(b,2),"变化（百分点）":round(b-a,2)}
    colleges = [{"学院":name, **rates(group)} for name,group in observed.groupby("学院")]
    cells = [{"学院":name,"年级":int(grade), **rates(group)}
             for (name,grade),group in observed.groupby(["学院","年级"]) if len(group)>=minimum]
    return colleges, cells


def show_impact(result):
    st.markdown("#### 全校学生分布")
    students = result["students"]
    labels = ["均未符合","始终符合","新增符合","失去资格","待核实"]
    active = st.multiselect("选择显示群体", labels, default=labels)
    points = [[s["编号"],s["排名百分比"],s["绩点"],s["德育排名"],labels.index(s["资格变化"])]
              for s in students if s["资格变化"] in active]
    html = Path(__file__).with_name("assets").joinpath("cohort.html").read_text("utf-8")
    st.iframe(html.replace("__POINTS__",json.dumps(points)), height=365, alt="合成学生三维分布，坐标为专业排名、绩点、德育排名。下方提供分组表格。")
    st.caption(f"显示 {len(points)} 人。拖动旋转，悬停查看个体，双击复位。学院随机分配，所有数据均为合成样本。")
    if result["unknown"]:
        st.warning(f"有 {result['unknown']} 名样本未能确定两个版本的资格，已从预算和分组比较中排除。")
    if result["unknown"]==result["n"]:
        return
    st.markdown("#### 资助预算试算")
    a,b = st.columns(2)
    cost = a.number_input("每名符合者的金额（元）", 0, 1000000, 2000, step=100)
    budget = b.number_input("本次预算（元）", 0, 10000000000, 100000, step=1000)
    old,new = cost*result["old"],cost*result["new"]
    a,b,c = st.columns(3)
    a.metric("旧版测算", f"¥{old:,}")
    b.metric("试算支出", f"¥{new:,}", f"{new-old:+,}", delta_color="inverse")
    c.metric("预算缺口" if new>budget else "剩余预算", f"¥{abs(new-budget):,}")
    if new>budget:
        st.warning(f"按每人等额发放，现有预算可覆盖 {budget//cost} 人。建议复核经费或分档测算。")
    st.caption("按符合条件者全部获资助估算，未考虑名额限制。")
    st.markdown("#### 各学院的机会变化")
    minimum = st.slider("每组最少可比较样本数", 1,100,10)
    colleges,cells = impact_table(students, minimum)
    eligible = [row for row in colleges if row["样本"]>=minimum]
    if len(eligible)>1:
        def gap(key):
            values = [r[key] for r in eligible]
            return max(values)-min(values)
        a,b = gap("旧版 %"),gap("试算 %")
        lowest = min(eligible,key=lambda r:r["试算 %"])
        st.write(f"学院间最高与最低符合率相差 {b:.2f} 个百分点，旧版为 {a:.2f}。")
        if b>a:
            st.info(f"差距扩大，建议优先检查{lowest['学院']}各年级的门槛影响，并用实际脱敏样本复核。")
    else:
        st.caption("达到样本要求的学院不足两个，暂不比较差距。")
    if cells:
        names = sorted({r["学院"] for r in cells})
        metric = st.radio("热力图指标", ["变化（百分点）","试算 %","旧版 %"], horizontal=True)
        values = [[r["年级"]-1,names.index(r["学院"]),r[metric]] for r in cells]
        bound = max([1]+[abs(v[2]) for v in values])
        st.echarts_chart({"tooltip":{"renderMode":"richText"},"grid":{"left":85,"right":20,"top":15,"bottom":85},
            "xAxis":{"type":"category","data":["大一","大二","大三","大四"]},
            "yAxis":{"type":"category","data":names},
            "visualMap":{"min":-bound if metric.startswith("变化") else 0,"max":bound,
                         "orient":"horizontal","bottom":0,"left":"center","calculable":True,
                         "inRange":{"color":["#e89573","#fff6df","#57bfaa"] if metric.startswith("变化") else ["#fff6df","#57bfaa"]}},
            "series":[{"name":metric,"type":"heatmap","data":values,"label":{"show":True,"color":"#183d39"}}]},
            height=310,alt="学院与年级的符合率比较，详情可展开分组数据。")
    st.caption("空格代表可比较人数不足。学院差距用于发现需复核的群体，不能据此断定存在不公平。")
    with st.expander("分组数据与明细"):
        st.dataframe(colleges,hide_index=True)
        if cells:
            st.dataframe(cells,hide_index=True)
        st.download_button("导出合成学生明细", pd.DataFrame(students).to_csv(index=False).encode("utf-8-sig"), "cohort.csv")

