"""RuleLens pages rendered using the campus application's Streamlit theme."""

import base64
import json
import re

import streamlit as st

from rulelens_engine import FIELDS, BOUNDS, OPS, compare, compile_local, evaluate, simulate
import altair as alt
import pandas as pd
from copy import deepcopy
from rulelens_service import DEMO, dispatch, init


STATUS = {"pass": "符合条件", "fail": "不符合条件", "unknown": "资料不足",
          "pending": "待审批", "approved": "已通过", "rejected": "已退回"}


def show_table(rows):
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
    else:
        st.info("暂无记录。")


def question_tools(question, user, open_page, sources):
    topics = ("奖学金", "助学金", "缓考", "转专业", "请假", "优秀学生")
    topic = next((word for word in topics if word in question), None)
    if sources:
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
    if not topic:
        return
    init()
    catalog = dispatch("catalog", {}, user["role"], user["username"])
    matches = [item for item in catalog if topic in item["title"]]
    st.markdown("#### 接下来可以做什么")
    if matches or topic == "奖学金":
        choices = {item["id"]: item["policy"] for item in matches}
        if not choices:
            choices[0] = compile_local(DEMO, "演示奖学金")
        selected = st.selectbox("试算依据", list(choices), format_func=lambda i: choices[i]["title"])
        policy = choices[selected]
        st.caption("已发布制度 · 可拖动数值预估资格" if selected else "虚拟示例 · 尚无匹配的已发布制度，以下门槛仅供体验")
        profile = {}
        for field in dict.fromkeys(r["field"] for r in policy["rules"]):
            lo, hi = BOUNDS[field]
            profile[field] = st.slider(FIELDS[field], float(lo), float(hi),
                float({"gpa":3.6,"rank":18}.get(field,lo)), 0.01 if field=="gpa" else 1.0,
                key=f"qa_trial_{selected}_{field}")
        result = evaluate(policy,profile)
        passed = sum(row["status"]=="pass" for row in result["rows"])
        if result["rows"]:
            st.progress(passed/len(result["rows"]), text=f"{STATUS[result['status']]} · 满足 {passed}/{len(result['rows'])} 项")
        for row in result["rows"]:
            st.write(("✓ " if row["status"]=="pass" else "◇ ") + row["evidence"] + " · " + STATUS[row["status"]])
        st.write("准备材料", "、".join(policy["materials"]) or "请核对原文")
        if selected and st.button("预填申请并核对材料"):
            st.session_state["growth_choice"] = selected
            open_page("协同申办")
        if selected and st.button("查看已发布业务"):
            st.session_state["requested_business"] = selected
            open_page("智行办事")
    if st.button(f"整理{topic}办理清单"):
        st.session_state["guide_prefill"] = topic
        st.session_state["auto_build_guide"] = True
        open_page("办事向导")


def campus_simulator(old, current):
    st.subheader("哪些模拟学生会受到影响？")
    st.caption("每个点代表一名合成学生。拖动门槛，观察同一批学生的资格变化；试算不会修改制度。")
    proposed = deepcopy(current)
    if proposed["rules"]:
        rules = proposed["rules"]
        index = st.selectbox("试调哪一项条件", range(len(rules)), format_func=lambda i: rules[i]["evidence"])
        rule = rules[index]
        lo, hi = BOUNDS[rule["field"]]
        value = float(rule["value"])
        rule["value"] = st.slider("试算门槛 · " + FIELDS[rule["field"]], min(float(lo),value),
            max(float(hi),value),value,0.01 if rule["field"]=="gpa" else 1.0)
    n = st.slider("合成学生样本数",100,5000,1000,100)
    result = simulate(old,proposed,n,include_students=True)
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


def show_rulelens(user, api=None):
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

    pages = ["业务目录", "申请进度"]
    if role == "student":
        pages.append("政策更新")
    if role == "admin":
        pages = ["制度编译", "测试与修订", "版本沙盘", "审核发布", *pages, "制度审计"]
    requested = st.session_state.pop("requested_business", None)
    tab = st.session_state.pop("requested_rules_tab", None)
    if tab in pages:
        st.session_state.rules_tab = tab
    if requested is not None:
        st.session_state.rules_tab = "业务目录"
        st.session_state.rules_selected = requested
    page = st.radio("规镜功能", pages, horizontal=True, key="rules_tab")
    current = st.session_state.get("rules_current")
    baseline = st.session_state.get("rules_baseline")
    try:
        if page == "制度编译":
            st.session_state.setdefault("rules_source", st.session_state.get("rules_draft_source", ""))
            st.session_state.setdefault("rules_title", st.session_state.get("rules_draft_title", "奖学金申请"))
            left, right = st.columns(2)
            if left.button("载入奖学金示例"):
                st.session_state.rules_source = DEMO
            if right.button("载入冲突示例"):
                st.session_state.rules_source = DEMO + "绩点低于3.0。"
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
            ai = st.checkbox("使用已配置的大模型编译", help="未勾选时，直接从原文提取可执行规则。")
            if ai and api:
                st.caption(f"本次会把制度正文发送至侧栏配置的模型 {api['model']}。")
            if st.button("编译并检测", type="primary"):
                result = run("compile", source=source, title=title, ai=ai, model_config=api)
                st.session_state.rules_compile_notice = result.get("notice")
                current = result["policy"]
                st.session_state.rules_current = current
            if current:
                if st.session_state.get("rules_compile_notice"):
                    st.info(st.session_state.rules_compile_notice)
                st.subheader(current["title"])
                st.caption("大模型编译" if current["mode"] == "ai" else "本地编译")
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
                if st.button("将本次编译设为对照版本"):
                    st.session_state.rules_baseline = current
                    st.success("已保存对照版本。可以修改正文并重新编译。")
        elif page in ("测试与修订", "版本沙盘", "审核发布"):
            if page == "版本沙盘" and (not current or not baseline):
                st.caption("示例场景：把奖学金排名范围从前 20% 放宽到前 30%。编译并保存自己的对照版本后，可比较实际草案。")
                baseline = compile_local(DEMO, "奖学金示例")
                current = compile_local(DEMO.replace("前20%", "前30%"), "奖学金示例")
            if not current:
                st.info("请先在「制度编译」中编译一份制度。")
                return
            st.subheader(current["title"])
            if page == "测试与修订":
                st.markdown("#### 边界与缺项用例")
                show_table(run("test", policy=current))
                st.markdown("#### 修订建议")
                for item in run("repair", policy=current):
                    st.warning(item["detail"])
                    st.write(item["suggestion"])
                    st.write("原文依据", item["evidence"])
            elif page == "版本沙盘":
                if not baseline:
                    st.info("请先在「制度编译」中保存对照版本。")
                    return
                campus_simulator(baseline,current)
                pair = {"old": baseline, "new": current}
                st.caption("以下明细比较原始对照版本和编译草案。")
                st.markdown("#### 条款差异")
                changes = run("diff", **pair)
                show_table([{"变化": label, "条件": FIELDS[field], "比较": op, "阈值": value}
                            for key, label in (("removed", "移除"), ("added", "新增"))
                            for field, op, value in changes[key]])
                st.write("材料清单", "有变化" if changes["materials_changed"] else "无变化")
                st.write("审批流程", "有变化" if changes["steps_changed"] else "无变化")
                st.markdown("#### 回归测试")
                show_table(run("regression", **pair))
            else:
                issues = run("inspect", policy=current)
                if issues:
                    st.warning(f"还有 {len(issues)} 项疑点，请修改制度正文后重新编译。")
                published = {item["id"]: item["title"] for item in run("catalog")}
                with st.form("rules_publish"):
                    previous = st.selectbox("发布方式", [None, *published],
                        format_func=lambda i: "新建业务" if i is None else f"更新 {published[i]}（{i}）")
                    due = st.date_input("申请截止日（可留空，更新时请重新指定）", value=None)
                    confirm = st.checkbox("我已核对规则、材料、审批流程和原文依据")
                    if st.form_submit_button("发布制度", disabled=bool(issues), type="primary"):
                        result = run("publish", policy=current, confirm=confirm, previous_id=previous,
                                     deadline=due.isoformat() if due else None)
                        st.success(f"制度已发布，编号 {result['id']}。")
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
            with st.form(f"rules_application_{selected}_{query}"):
                fields = dict.fromkeys(rule["field"] for rule in policy["rules"])
                profile = {}
                for field in fields:
                    found = values.get(field, set())
                    profile[field] = st.number_input(FIELDS[field], value=next(iter(found)) if len(found)==1 else None)
                materials = [m for m in policy["materials"] if st.checkbox(m)]
                preview = st.form_submit_button("预审")
                submit = role == "student" and st.form_submit_button("提交模拟申请", type="primary")
            if preview or submit:
                result = run("evaluate", id=selected, profile=profile)
                st.info(STATUS.get(result["status"], result["status"]))
                show_table([{"条件": FIELDS[row["field"]], "输入值": row["actual"],
                             "判定": STATUS[row["status"]], "原文依据": row["evidence"]}
                            for row in result["rows"]])
            if submit:
                result = run("submit", id=selected, profile=profile, materials=materials)
                st.success(f"申请已提交，编号 {result['id']}。请到「申请进度」查看。")
        elif page == "申请进度":
            rows = run("applications")
            if not rows:
                st.info("暂无申请。")
            for row in rows:
                status = row["status"]
                steps = json.loads(row["body"])["steps"]
                step = steps[row["stage"]] if status == "pending" and row["stage"] < len(steps) else ""
                with st.expander(f"#{row['id']} · {row['title']} · {STATUS[status]}"):
                    st.write("申请人", row["owner"])
                    st.write("提交时间", row["created"])
                    if step:
                        st.write("当前审批节点", step)
                    st.write("材料清单", "、".join(json.loads(row["materials"])) or "无")
                    if row.get("review"):
                        note = json.loads(row["review"])
                        st.caption("协同申办 · 已比对 " + ("、".join(note["已比较字段"]) or "材料名称") +
                                   "。未核验真伪，原件需另行审核。")
                    else:
                        st.caption("自报材料清单，未经文件预审。")
                    expected = "teacher" if "辅导员" in step or "教师" in step else "admin"
                    if step and role == expected:
                        st.write({FIELDS.get(field, field): value
                                  for field, value in json.loads(row["profile"]).items()})
                        left, right = st.columns(2)
                        accept = left.button("通过", key=f"rules_accept_{row['id']}")
                        reject = right.button("退回", key=f"rules_reject_{row['id']}")
                        if accept or reject:
                            run("approve", id=row["id"], accept=accept)
                            st.rerun()
        elif page == "政策更新":
            st.caption("根据你历史申请中的资料重新计算。历史审批状态仍按提交时的版本保留。")
            show_table([{"申请": item["application"], "业务": item["title"],
                         "原版资格": STATUS[item["old"]], "新版资格": STATUS[item["new"]],
                         "新版编号": item["version"]} for item in run("updates")])
        else:
            show_table(run("audit"))
    except (ValueError, PermissionError, RuntimeError, OSError) as exc:
        st.error(str(exc))

