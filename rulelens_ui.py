"""RuleLens pages rendered using the campus application's Streamlit theme."""

import base64
import json
import re
from datetime import date, datetime

import streamlit as st

from rulelens_engine import FIELDS, BOUNDS, OPS, compare, compile_local, evaluate, simulate
import altair as alt
import pandas as pd
from copy import deepcopy
from rulelens_service import DEMO, dispatch, init
from campus_motion import approval_track
from campus_advisor import matching_services, display_value, gap_lines, condition, question_values, generic_request
from growth import step_for
from policy_paths import FLAGS, EXAMPLE, explain, options as path_options


STATUS = {"pass": "符合条件", "fail": "不符合条件", "unknown": "资料不足",
          "pending": "待审批", "approved": "已通过", "rejected": "已退回"}


def show_table(rows):
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
    else:
        st.info("暂无记录。")


def question_tools(question, user, open_page, sources, catalog, record_id):
    topics = ("奖学金", "助学金", "缓考", "转专业", "请假", "优秀学生")
    topic = next((word for word in topics if word in question), None)
    published = sources[0] if sources and (sources[0].get("policy_id") or sources[0].get("candidates")) else None
    if sources and not published:
        with st.expander("对照资料依据"):
            evidence_data = pd.DataFrame([{"出处":f"资料 {item['id']}", "文件":item["source"],
                "匹配分":float(item.get("confidence") or 0)} for item in sources])
            bars = alt.Chart(evidence_data).mark_bar(cornerRadiusEnd=4,color="#aa693e").encode(
                y=alt.Y("出处:N",sort=None,title=None),x=alt.X("匹配分:Q",scale=alt.Scale(domain=[0,100])),
                tooltip=["出处","文件","匹配分"]).properties(height=max(72,24*len(sources)))
            st.altair_chart(bars,width="stretch")
            st.caption("悬停查看文件与检索匹配分，下面可逐条核对原文。")
            selected_source = st.select_slider("沿引用编号查看原文",
                options=list(range(len(sources))), format_func=lambda i: f"资料 {sources[i]['id']}") if len(sources)>1 else 0
            source = sources[selected_source]
            st.markdown(f"**{source['source']}**")
            if source.get("page"):
                st.caption(f"第 {source['page']} 页")
            st.write(source.get("evidence") or source.get("content") or "")
    if published:
        ids = published.get("candidates") or [published["policy_id"]]
        matches = [item for item in catalog if item["id"] in ids]
        if len(matches) != len(ids):
            st.warning("这份制度已有新版本。请重新提问，核对更新后的要求。")
            return
    else:
        matches = matching_services(question, catalog)
    if not topic and not matches:
        return
    st.markdown("#### 接下来可以做什么")
    if matches or (topic == "奖学金" and generic_request(question,topic) and not sources):
        trial(matches, published, record_id, user, open_page, question)
    if not topic:
        topic = matches[0]["title"] if len(matches) == 1 else ""
    if not topic:
        return
    if st.button(f"整理{topic}办理清单"):
        st.session_state["guide_prefill"] = topic
        st.session_state["auto_build_guide"] = True
        open_page("办事向导")


@st.fragment
def trial(matches, published, record_id, user, open_page, question=""):
    choices = {item["id"]: item for item in matches}
    if not choices:
        choices[0] = {"policy":compile_local(DEMO, "演示奖学金"), "due":None}
    if len(choices) > 1:
        selected = st.selectbox("请选择要核验的事项", list(choices), index=None,
            format_func=lambda i: f"{choices[i]['title']} · #{i}", key=f"trial_pick_{record_id}")
        if selected is None:
            return
    else:
        selected = next(iter(choices))
    policy = choices[selected]["policy"]
    due = choices[selected]["due"]
    expired = bool(due and due < date.today().isoformat())
    inputs = published["inputs"] if published else question_values(question)
    st.caption((f"已发布 · {policy['title']} · #{selected}" if selected else "虚拟奖学金示例 · 不代表学校要求") +
               "　拖动滑块仅作试算，试算数值不会写入申请。")
    fields = list(dict.fromkeys(r["field"] for r in policy["rules"]))
    profile = {}
    prefix = f"qa_trial_{record_id}_{selected}_"
    left, right = st.columns([1, 1])
    with left:
        for field in fields:
            lo, hi = map(float, BOUNDS[field])
            value = inputs.get(field)
            if field in FLAGS:
                from growth_ui import number
                profile[field]=number(field,value,prefix+field)
                continue
            step = float(step_for(field))
            if value is None:
                profile[field] = st.number_input(FIELDS[field], lo, hi, value=None, step=step,
                    placeholder="待补充，仅试算", key=prefix+field)
            else:
                profile[field] = st.slider(FIELDS[field], lo, hi, float(value), step, key=prefix+field)
    result = evaluate(policy,profile)
    with right:
        passed = sum(row["status"]=="pass" for row in result["rows"])
        if result.get("paths"):
            st.write(explain(result))
        else:
            st.progress(passed/len(result["rows"]), text=f"试算 · {STATUS[result['status']]} · {passed}/{len(result['rows'])} 项")
        for row in result["rows"]:
            mark = {"pass":"✅", "fail":"🔸", "unknown":"⚪"}[row["status"]]
            st.write(f"{mark} {condition(row)} · {STATUS[row['status']]}")
        for line in gap_lines(policy, profile):
            st.caption(line + "。")
    if not published or published.get("candidates"):
        st.write("准备材料", "、".join(policy["materials"]) or "请核对原文")
        st.write("审核顺序", " → ".join(policy["steps"]))
        if selected:
            st.write("申请截止", due or "未设置，请向受理老师确认")
    if not selected:
        return
    if expired:
        st.warning("已过申请截止日，仅可查看和试算。")
        return
    if choices[selected].get("visit"):
        from campus_access import describe
        st.write(f"{due} 下午 · "+describe(choices[selected]["visit"]))
        if user["role"]=="student" and st.button("按我的课表算一下能不能赶上",key=prefix+"visit"):
            st.session_state.growth_choice=selected
            st.session_state.filing_seed={"pid":selected,"values":{k:v for k,v in inputs.items()
                if v is not None and k in fields},"owner":user["username"]}
            open_page("协同申办")
    known = {k:v for k,v in inputs.items() if v is not None and k in fields}
    if known:
        st.caption("可带入申请的提问信息 · " + "、".join(FIELDS[k] + " " + display_value(k,v) for k,v in known.items()))
    with st.container(horizontal=True):
        if st.button("预填申请并核对材料", type="primary"):
            st.session_state.growth_choice = selected
            st.session_state.filing_seed = {"pid":selected, "values":known, "owner":user["username"]}
            open_page("协同申办")
        if st.button("查看已发布业务"):
            st.session_state["requested_business"] = selected
            open_page("业务目录")


def simulation_sources(catalog, current, baseline):
    options = {}
    if current and current.get("rules"):
        if baseline and baseline.get("rules"):
            options["对照版本与最新草案"] = (baseline, current)
        options["试调草案 · " + current["title"]] = (current, current)
    for row in catalog:
        policy = row["policy"]
        options[f"已发布 · {row['title']}（{row['id']}）"] = (policy, policy)
    original = compile_local(DEMO, "奖学金示例")
    options["示例 · 排名从前 20% 放宽到前 30%"] = (
        original, compile_local(DEMO.replace("前20%", "前30%"), "奖学金示例"))
    options["示例 · 自选奖学金门槛"] = (original, original)
    return options


def simulation_page(run, current, baseline, open_page,api=None):
    if st.session_state.pop("budget_requested",False):
        st.session_state.sim_view="资助方案"
    if st.session_state.pop("visit_requested",False):
        st.session_state.sim_view="能否按时办完"
    st.session_state.setdefault("sim_view","资格与预算")
    mode=st.segmented_control("试算内容",["资格与预算","能否按时办完","资助方案"],
                              required=True,key="sim_view")
    if mode=="资助方案":
        from funding_ui import planner
        planner(open_page)
        return
    catalog = run("catalog")
    options = simulation_sources(catalog, current, baseline)
    if st.session_state.pop("pilot_from_desk",False):
        visit=next((e for e in catalog if e.get("visit")),None)
        if visit:st.session_state.sim_source=f'已发布 · {visit["title"]}（{visit["id"]}）'
    published_id = st.session_state.pop("sim_published_id", None)
    if st.session_state.pop("sim_draft_requested", False):
        st.session_state.sim_source = next(iter(options))
    elif published_id is not None:
        st.session_state.sim_source = next(
            (name for name in options if name.startswith("已发布 · ") and name.endswith(f"（{published_id}）")),
            next(iter(options)))
    choice = st.selectbox("选择要模拟的制度或版本", list(options), key="sim_source")
    old, new = options[choice]
    if not baseline:
        st.caption("如需对比两个版本，可在「编辑与发布」中保存对照版本，再修改并重新生成规则。")
    if choice.startswith("示例"):
        st.caption("当前演示使用虚拟奖学金制度。")
    if mode=="能否按时办完":
        from access_ui import preview
        entry=next((r for r in catalog if choice==f"已发布 · {r['title']}（{r['id']}）"),{})
        with st.expander("调整资格门槛和模拟人数"):
            proposed,result=simulation_data(old,new)
        preview(result["students"],new,proposed,entry,open_page,api)
        return
    proposed = campus_simulator(old, new)
    with st.expander("查看条款、材料、审批流程和边界测试的变化"):
        compare_draft = old is not new and st.checkbox("对比原始版本，忽略本次滑块调整")
        pair = {"old": old, "new": new if compare_draft else proposed}
        changes = run("diff", **pair)
        show_table([{"变化": label, "条件": FIELDS[field], "比较": op, "阈值": value}
                    for key, label in (("removed", "移除"), ("added", "新增"))
                    for field, op, value in changes[key]])
        st.write("材料清单", "有变化" if changes["materials_changed"] else "无变化")
        st.write("审批流程", "有变化" if changes["steps_changed"] else "无变化")
        st.write("申请路径","有变化" if changes.get("routes_changed") else "无变化")
        st.markdown("#### 回归测试")
        show_table(run("regression", **pair))
    if st.button("返回编辑与发布"):
        open_page("制度编译")


def simulation_data(old, current):
    proposed = deepcopy(current)
    if proposed["rules"]:
        rules = proposed["rules"]
        initial = next((i for i,r in enumerate(rules) if r not in old["rules"]), 0)
        index = st.selectbox("试调哪一项条件", range(len(rules)), index=initial,
                             format_func=lambda i: rules[i]["evidence"])
        rule = rules[index]
        lo, hi = BOUNDS[rule["field"]]
        value = float(rule["value"])
        if rule["field"] in FLAGS:
            st.caption("身份和否决项不允许滑动修改。")
        else:
            rule["value"] = st.slider("试算门槛 · " + FIELDS[rule["field"]], min(float(lo),value),
            max(float(hi),value),value,0.01 if rule["field"] in {"gpa", "rank", "moral"} else 1.0,
            key=f"sim_limit_{st.session_state.get('sim_source')}_{index}_{value}")
    n = st.slider("合成学生样本数",100,5000,1000,100)
    result = simulate(old,proposed,n,include_students=True)
    return proposed,result


def campus_simulator(old, current):
    st.subheader("哪些模拟学生会受到影响？")
    st.caption("每个点代表一名合成学生。拖动门槛，观察同一批学生的资格变化；试算不会修改制度。")
    proposed,result=simulation_data(old,current)
    n=len(result["students"])
    for col, (key,label) in zip(st.columns(4), (("old","旧版符合"),("new","试算符合"),("gained","新增符合"),("lost","失去资格"))):
        col.metric(label,result[key])
    from policy_lab import show_impact
    show_impact(result)
    st.markdown("#### 按年级核对学生明细")
    data = pd.DataFrame(result["students"])
    grade = st.selectbox("图中显示的年级", ["全校",1,2,3,4])
    subset = data if grade=="全校" else data[data["年级"]==grade]
    chart = alt.Chart(subset).mark_circle(size=44,opacity=0.74).encode(
        x=alt.X("排名百分比:Q",title="专业排名百分比（越靠左排名越高）"),
        y=alt.Y("绩点:Q",scale=alt.Scale(domain=[0,4])),
        color=alt.Color("资格变化:N",scale=alt.Scale(domain=["新增符合","失去资格","始终符合","均未符合","待核实"],
            range=["#00866e","#d85844","#3270b5","#a9b4c3","#b78122"])),
        tooltip=["编号","年级","绩点","排名百分比","资格变化"])
    st.altair_chart(chart.interactive(),width="stretch")
    st.caption(f"全校共 {n} 名合成学生，{result['unknown']} 人待核实。图中显示 {len(subset)} 人。")
    show_table([{"年级":year,"样本":g["n"],"旧版符合":g["old"],"试算符合":g["new"]} for year,g in sorted(result["groups"].items())])


    return proposed


def explore_rule(policy):
    rules = policy["rules"]
    if not rules:
        return
    st.markdown("#### 条款试算尺")
    index = st.selectbox("选择要核对的条款", range(len(rules)), format_func=lambda i:
                         f"{i+1} · {FIELDS[rules[i]['field']]}{OPS[rules[i]['op']]}{float(rules[i]['value']):g}")
    rule = rules[index]
    field = rule["field"]
    limit = float(rule["value"])
    low, high = map(float, BOUNDS[field])
    value = st.slider("模拟填写 · " + FIELDS[field], low, high, limit,
                      step=.01 if field == "gpa" else 1., key=f"rule_ruler_{index}_{field}_{limit}")
    marks = pd.DataFrame([{"位置": limit, "类型": "制度门槛"}, {"位置": value, "类型": "模拟填写"}])
    axis = alt.Chart(marks).encode(x=alt.X("位置:Q", scale=alt.Scale(domain=[low, high]), title=FIELDS[field]))
    limit_mark = axis.transform_filter(alt.datum.类型 == "制度门槛").mark_rule(color="#98662e", strokeDash=[4,3])
    point = axis.transform_filter(alt.datum.类型 == "模拟填写").mark_circle(size=180, color="#266951").encode(
        tooltip=["类型:N","位置:Q"])
    st.altair_chart((limit_mark + point).properties(height=44), width="stretch")
    verdict = "满足" if compare(value, rule["op"], limit) else "未满足"
    st.caption(f"填写 {value:g}，{verdict}本条条件。原文为「{rule['evidence']}」。")


def local_time(iso):
    return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M")


def review_queue(run, role, owner, open_page):
    rows = run("inbox")
    student = role == "student"
    if notice := st.session_state.pop("rules_feedback", None):
        st.toast(notice, icon="✅")
    if not rows:
        st.info("暂无申请。")
        return
    todo = "can_correct" if student else "can_review"
    rows.sort(key=lambda r: (not r[todo], r["status"] != "pending"))
    names = {r["id"]:r for r in rows}
    focus = st.session_state.pop("focus_application", None)
    if st.session_state.pop("advance_queue", False):
        st.session_state.pop("rules_queue", None)
        st.session_state.pop("rules_filter", None)
    if focus in names:
        st.session_state.rules_queue = focus
        st.session_state.rules_filter = ""
    pending = sum(r["status"] == "pending" for r in rows)
    ready = sum(r[todo] for r in rows)
    st.progress((len(rows)-pending)/len(rows),
        text=("可补正" if student else "待我审批") + f" {ready} 份　·　审批中 {pending} 份　·　已结束 {len(rows)-pending} 份")
    if len(rows) > 5:
        text = st.text_input("筛选申请", placeholder="输入编号、事项、申请人或状态", key="rules_filter")
    else:
        text = ""

    def title(i):
        row = names[i]
        label = "等待" + row["step"] if row["status"] == "pending" else STATUS[row["status"]]
        if (student and row[todo]) or (not student and row[todo] and row["status"]=="pending"):
            label = "可补正" if student else "待我审批"
        who = "" if student else row["owner"] + " · "
        return f"#{i} · {row['title']} · {who}{label}"

    options = [i for i in names if text.strip().lower() in title(i).lower()]
    if not options:
        st.info("暂无匹配的申请，请修改筛选条件。")
        return
    if st.session_state.get("rules_queue") not in options:
        st.session_state.pop("rules_queue",None)
    selected = st.selectbox("选择申请", options, format_func=title, key="rules_queue")
    item = names[selected]
    row = run("detail", id=selected)
    if row["status"] != item["status"] or row["stage"] != item["stage"]:
        st.rerun()
    steps = json.loads(row["body"])["steps"]
    profile = json.loads(row["profile"])
    with st.container(border=True):
        approval_track(row, steps)
        entry=next((r for r in run("catalog") if r["id"]==row["policy_id"]),None)
        if entry and entry.get("fund"):
            from funding_ui import money
            st.info(money(entry)+"。终审会再次检查预算和互斥资助。")
        if json.loads(row["body"]).get("routes"):
            check=evaluate(json.loads(row["body"]),profile)
            st.write("申请资格核对 · "+check["chosen"]["name"]+" · "+STATUS[check["status"]])
            st.caption("请人工核实适用路径的困难认定、获奖情况及处分记录。")
        st.caption(f"申请人 {row['owner']} · 提交于 {local_time(row['created'])} · 制度版本 #{row['policy_id']}")
        for key, label in [("original","查看原申请"), ("revised","查看补正申请")]:
            if item[key] in names and st.button(f"{label} #{item[key]}"):
                st.session_state.focus_application = item[key]
                st.rerun()
        if item.get("original"):
            prior = names[item["original"]]
            if prior["reason"]:
                st.text("上次退回原因 · " + prior["reason"])
        for event in row["history"]:
            outcome = "通过" if event["accepted"] else "退回"
            st.caption(f"{local_time(event['created'])} · {steps[event['stage']]} · {outcome}")
            if event["note"]:
                st.text("审批意见 · " + event["note"])
        if row["status"] == "rejected" and not item["reason"]:
            st.info("这份历史申请没有留下退回原因，请联系审核老师。")
        if student and item["can_correct"]:
            if st.button("按意见补正", type="primary"):
                st.session_state.correction_id = selected
                st.session_state.growth_choice = row["policy_id"]
                open_page("协同申办")
        elif student and item["new_id"]:
            st.info("制度已有新版，原申请仍保留。请核对下方的资格变化。")
        elif student and row["status"] == "rejected" and item["latest"] and not item["revised"]:
            st.caption("已过截止日，无法继续补交。")
        st.write("材料清单", "、".join(json.loads(row["materials"])) or "无")
        if row.get("review"):
            note = json.loads(row["review"])
            st.caption("材料预审 · 已比对 " + ("、".join(note.get("已比较字段", [])) or "材料名称") +
                       "。未核验真伪，原件需另行审核。")
        else:
            st.caption("自报材料清单，未经文件预审。")
        if student or item["can_review"]:
            st.text("　·　".join(FIELDS[k] + " " + display_value(k,v)
                              for k,v in profile.items() if k in FIELDS and isinstance(v,(int,float))))
        if item["can_review"]:
            with st.form(f"decision_{selected}_{row['stage']}",enter_to_submit=False):
                note = st.text_area("审批意见（退回必填）", max_chars=300, height=76,
                                    placeholder="例：请补交盖章版成绩单，再核对专业排名。意见将展示给申请人。")
                with st.container(horizontal=True):
                    accept = st.form_submit_button("通过", type="primary")
                    reject = st.form_submit_button("退回")
            if accept or reject:
                result = run("approve", id=selected, stage=row["stage"], accept=accept, note=note)
                st.session_state.rules_feedback = f"申请 #{selected} · " + (
                    "已转交下一节点" if result["status"] == "pending" else STATUS[result["status"]])
                st.session_state.advance_queue = True
                st.rerun()



def show_rulelens(user, api=None, *, page, open_page):
    role = {"counselor": "teacher"}.get(user["role"], user["role"])
    owner = user["username"]
    if st.session_state.get("rules_account") != (owner, role):
        for key in list(st.session_state.keys()):
            if key.startswith("rules_"):
                del st.session_state[key]
        st.session_state.rules_account = (owner, role)
    init()

    def run(action, **data):
        return dispatch(action, data, role, owner)

    if page not in ("申请进度", "业务目录") and role != "admin":
        raise PermissionError("仅管理员可管理制度")
    if page == "业务目录":
        requested = st.session_state.pop("requested_business", None)
        if requested is not None:
            st.session_state.rules_selected = requested
    if page=="制度编译" and (pending:=st.session_state.pop("rules_pending_visit",None)):
        p=pending.pop("policy")
        st.session_state.rules_current=p
        st.session_state.rules_title=p["title"]
        st.session_state.rules_source=p["source"]
        st.session_state.rules_visit=pending
        st.session_state.pop("rules_compile_notice",None)
    if page=="制度编译" and (aid:=st.session_state.pop("rules_next_fund",None)):
        p=aid.pop("policy")
        st.session_state.rules_current=p
        st.session_state.rules_source=p["source"]
        st.session_state.rules_title=p["title"]
        st.session_state.rules_fund=aid
        st.session_state.pop("rules_visit",None)
        st.session_state.pop("rules_compile_notice",None)
    current = st.session_state.get("rules_current")
    baseline = st.session_state.get("rules_baseline")
    try:
        if page == "制度编译":
            st.session_state.setdefault("rules_source", st.session_state.get("rules_draft_source", ""))
            st.session_state.setdefault("rules_title", st.session_state.get("rules_draft_title", "奖学金申请"))
            left, right = st.columns(2)
            def load_example(body):
                st.session_state.rules_source = body
                st.session_state.rules_draft_source = body
            left.button("载入奖学金示例", on_click=load_example, args=(DEMO,))
            right.button("载入冲突示例", on_click=load_example, args=(DEMO + "绩点低于3.0。",))
            st.button("载入含放宽、破格与否决的制度",on_click=load_example,args=(EXAMPLE,))
            document = st.file_uploader("导入制度文件", type=["txt", "docx", "pdf"])
            if document and st.button("读取文件正文"):
                st.session_state.rules_source = run(
                    "extract", filename=document.name,
                    data=base64.b64encode(document.getvalue()).decode("ascii"),
                )["source"]
            title = st.text_input("制度名称", key="rules_title")
            source = st.text_area("制度正文", height=220, key="rules_source")
            st.session_state.rules_draft_title = title
            st.session_state.rules_draft_source = source
            if st.button("带着原文检查办理时间和材料依赖",disabled=not source.strip()):
                st.session_state.hub_input=("通知体检",source[:40000])
                open_page("通知体检")
            ai = st.checkbox("用已配置的大模型提取条件", help="未勾选时，直接从原文提取可执行规则。")
            if ai and api:
                st.caption(f"本次会把制度正文发送至侧栏配置的模型 {api['model']}。")
            if st.button("生成规则并检查", type="primary", disabled=not source.strip()):
                result = run("compile", source=source, title=title, ai=ai, model_config=api)
                st.session_state.rules_compile_notice = result.get("notice")
                current = result["policy"]
                st.session_state.rules_current = current
            if current:
                if st.session_state.get("rules_compile_notice"):
                    st.info(st.session_state.rules_compile_notice)
                st.subheader(current["title"])
                st.caption("大模型编译" if current["mode"] == "ai" else "本地编译")
                if current.get("routes"):
                    st.markdown("#### 任意一条完整路径通过即可申请")
                    for line in path_options(current):
                        st.write(line)
                    if current.get("gates"):
                        st.caption("所有路径都要核对全局限制，未提供的信息不会自动视为通过。")
                    from growth_ui import number
                    trial_profile={}
                    cols=st.columns(2)
                    for i,k in enumerate(dict.fromkeys(r["field"] for r in current["rules"])):
                        with cols[i%2]:trial_profile[k]=number(k,None,"preview_path_"+k)
                    out=evaluate(current,trial_profile)
                    if not current["unresolved"]:
                        st.info(explain(out))
                        show_table([{"申请路径":r["name"],"结论":STATUS[r["status"]],
                                    "待确认":"、".join(FIELDS[k] for k in r["missing"]),
                                    "未通过":"、".join(FIELDS[k] for k in r["failed"])} for r in out["paths"]])
                show_table([{"条件": FIELDS[r["field"]], "比较": r["op"],
                             "阈值": r["value"], "原文依据": r["evidence"]}
                            for r in current["rules"]])
                explore_rule(current)
                st.write("材料清单", "、".join(current["materials"]) or "无")
                st.write("审批流程", " → ".join(current["steps"]) or "无")
                with st.expander("查看自动生成的申请表"):
                    for field in dict.fromkeys(rule["field"] for rule in current["rules"]):
                        st.write(f"数值输入 · {FIELDS[field]}")
                    for material in current["materials"]:
                        st.write(f"材料确认 · {material}")
                for issue in run("inspect", policy=current):
                    st.warning(f"{issue['type']} · {issue['detail']}")
                    st.write("原文依据", issue["evidence"])
                changed = current["source"].strip() != source.strip() or (
                    bool(title.strip()) and current["title"].strip() != title.strip())
                if changed:
                    st.warning("正文或名称已修改。请重新生成规则，再发布新版。")
                elif current["rules"]:
                    from policy_audit import audit_view
                    audit_view(current,baseline)
                with st.expander("检查临界值与缺失信息，查看修订建议"):
                    st.markdown("#### 边界与缺项用例")
                    show_table(run("test", policy=current))
                    st.markdown("#### 修订建议")
                    for item in run("repair", policy=current):
                        st.warning(item["detail"])
                        st.write(item["suggestion"])
                        st.write("原文依据", item["evidence"])
                left, right = st.columns(2)
                if left.button("保存为对照版本", disabled=changed):
                    st.session_state.rules_baseline = deepcopy(current)
                    st.success("已保存。修改正文并重新生成规则后，可以比较前后版本。")
                if right.button("模拟这份制度的影响", disabled=changed or not current["rules"]):
                    st.session_state.sim_draft_requested = True
                    st.session_state.sim_view="资格与预算"
                    open_page("版本沙盘")
                if st.button("试办这份制度",disabled=changed or not current["rules"]):
                    st.session_state.sim_draft_requested=True
                    st.session_state.visit_requested=True
                    open_page("版本沙盘")
                st.subheader("核对并发布")
                issues = run("inspect", policy=current)
                if issues:
                    st.warning(f"还有 {len(issues)} 项疑点，请修改制度正文后重新编译。")
                from campus_access import describe, fingerprint
                catalog=run("catalog")
                published = {item["id"]: item["title"] for item in catalog}
                stage=st.session_state.get("rules_visit")
                stale=False
                if stage:
                    st.markdown("##### 截止日下午的线下安排")
                    st.write(describe(stage["config"]))
                    stale=stage["signature"]!=fingerprint(current) or (
                        stage["previous"] is not None and stage["previous"] not in published)
                    if stale:
                        st.warning("制度版本已变动，请重新试办或移除这份安排。")
                    if st.button("移除试办安排"):
                        del st.session_state.rules_visit
                        st.rerun()
                due0=date.fromisoformat(stage["due"]) if stage and stage["due"] else None
                aid=st.session_state.get("rules_fund")
                if aid:
                    from funding_ui import money
                    st.write("本期资助 · "+money(aid))
                    if aid["signature"]!=fingerprint(current):
                        st.warning("规则已改变，请回沙盘核算预算，或取消本次资助安排。")
                        stale=True
                    if st.button("取消本次资助安排"):
                        st.session_state.pop("rules_fund",None)
                        st.rerun()
                targets=[None,*published]
                with st.form("rules_publish"):
                    previous = st.selectbox("发布方式", targets,disabled=bool(stage or aid),
                        index=targets.index(stage["previous"]) if stage and not stale else 0,
                        format_func=lambda i: "新建业务" if i is None else f"更新 {published[i]}（{i}）")
                    due = st.date_input("申请截止日（资助必填）" if aid else "申请截止日（线下安排必填）" if stage else "申请截止日（可留空，更新时请重新指定）",
                                        value=due0 if due0 and due0>=date.today() else None)
                    extra={}
                    if stage:
                        extra=dict(visit=stage["config"],visit_source=stage["signature"],
                                   confirm_visit=st.checkbox("我已核实两处地点、截止时间和接驳安排"))
                    elif any(r.get("visit") for r in catalog):
                        st.caption("直接更新不会沿用旧版的线下安排。需要保留时请先试办，再带回发布。")
                    if aid:
                        extra.update(fund=aid["fund"],fund_source=aid["signature"],
                                     confirm_fund=st.checkbox("我已确认本期预算、单人金额、互斥组和人工终审方式"))
                    confirm = st.checkbox("我已核对规则、材料、审批流程和原文依据")
                    if st.form_submit_button("发布制度", disabled=bool(issues) or changed or stale, type="primary"):
                        if stage and stage["previous"]!=previous:
                            raise ValueError("请重新选择试办版本。")
                        result = run("publish", policy=current, confirm=confirm, previous_id=previous,
                                     deadline=due.isoformat() if due else None,**extra)
                        st.session_state.pop("rules_visit",None)
                        st.session_state.pop("rules_fund",None)
                        st.session_state.sim_published_id = result["id"]
                        st.success(f"制度已发布，编号 {result['id']}。")
                if st.session_state.get("sim_published_id") and st.button("模拟刚发布的制度"):
                    open_page("版本沙盘")
        elif page == "版本沙盘":
            simulation_page(run, current, baseline, open_page,api)
        elif page == "业务目录":
            catalog = run("catalog")
            if not catalog:
                st.info("暂无已发布制度。")
                return
            query = st.text_input("一句话找业务", placeholder="例如：我想申请奖学金，绩点 3.7，排名 15，挂科 0")
            keywords = re.split(r"申请|办理|怎么|我想|我要|帮我|[，。！？、\s]+", query.strip())
            choices = {row["id"]: row for row in catalog if not query.strip() or
                       any(len(word) >= 2 and word in row["title"] for word in keywords)}
            if not choices:
                st.info("没有找到相关业务。")
                return
            selected = st.selectbox("选择业务", list(choices), key="rules_selected",
                                    format_func=lambda i: f"{choices[i]['title']}（{i}）")
            policy = choices[selected]["policy"]
            st.caption("截止日 · " + (choices[selected]["due"] or "未设置"))
            with st.expander("查看制度原文和审批流程"):
                st.write(policy["source"])
                st.write(" → ".join(policy["steps"]))
            st.subheader("资格预审")
            st.caption("输入用于演示的数据。未知字段可以留空。")
            from growth import extract_fields
            values = extract_fields(query)
            if policy["materials"]:
                st.caption("需上传 " + "、".join(policy["materials"]) + "。手动填报后进入材料核对，确认无误再提交。")
            with st.form(f"rules_application_{selected}_{query}",enter_to_submit=False):
                fields = dict.fromkeys(rule["field"] for rule in policy["rules"])
                profile = {}
                for field in fields:
                    found = values.get(field, set())
                    from growth_ui import number
                    profile[field] = number(field,next(iter(found)) if len(found)==1 else None,f"manual_{selected}_{field}_{query}")
                preview = st.form_submit_button("预审")
                submit = role == "student" and st.form_submit_button("带入申请并核对材料", type="primary")
            if preview or submit:
                result = run("evaluate", id=selected, profile=profile)
                st.info(STATUS.get(result["status"], result["status"]))
                show_table([{"条件": FIELDS[row["field"]], "输入值": row["actual"],
                             "判定": STATUS[row["status"]], "原文依据": row["evidence"]}
                            for row in result["rows"]])
            if submit:
                st.session_state.growth_choice = selected
                st.session_state.filing_seed = {"pid":selected, "values":profile, "owner":owner, "origin":"手动填报"}
                open_page("协同申办")
        elif page == "申请进度":
            review_queue(run, role, owner, open_page)
            if role == "student":
                st.markdown("#### 制度更新对我的影响")
                st.caption("根据你历史申请中的资料重新计算。历史审批状态仍按提交时的版本保留。")
                show_table([{"申请": item["application"], "业务": item["title"],
                             "原版资格": STATUS[item["old"]], "新版资格": STATUS[item["new"]],
                             "新版编号": item["version"]} for item in run("updates")])
        elif page == "制度审计":
            show_table(run("audit"))
    except (ValueError, PermissionError, RuntimeError, OSError) as exc:
        st.error(str(exc))

