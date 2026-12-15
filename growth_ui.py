"""Student opportunity discovery and assisted filing, with explicit opt-in."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit
import pandas as pd
import streamlit as st

from growth import (SAMPLE, STATUS, benchmark, coach, suggest_proof, discover, examples, form_agent,
                    material_agent, nearest_targets, read_material, review_agent,
                    search_agent, step_for, workflow_benchmark)
from rulelens_engine import BOUNDS, FIELDS, OPS, evaluate
from rulelens_service import init, dispatch


def context(user):
    init()
    def run(action, **payload):
        return dispatch(action, payload, user["role"], user["username"])
    history = run("growth_history") if user["role"] == "student" else []
    return run, history, run("catalog")


def deadline(entry):
    days = entry["days_left"]
    if days is None:
        return "未设置截止日"
    return entry["due"] + (" · 已截止" if days < 0 else " · 今天截止" if not days else f" · 剩 {days} 天")


def jump(target, open_page, choice=None):
    if choice is not None:
        st.session_state["growth_choice"] = choice
    open_page(target)


def highlights(user, open_page):
    with st.container(border=True):
        if user["role"] == "student":
            run, history, catalog = context(user)
            feed = discover(catalog, history[0] if history else {})
            pending = {a["policy_id"] for a in run("applications") if a["status"] == "pending"}
            feed = [e for e in feed if (e["days_left"] or 0) >= 0 and e["id"] not in pending]
            st.markdown("#### 我的机会")
            if feed:
                top = feed[0]
                st.write(top["title"], " · ", STATUS[top["status"]], " · ", deadline(top))
                st.caption("按资格、目标相关性和剩余天数排序。已排除截止和正在审批的业务。")
            else:
                st.caption("当前没有新的可申报业务，可先完善档案或试算示例。")
            a, b = st.columns(2)
            if a.button("查看机会雷达", type="primary"):
                jump("机会雷达", open_page, feed[0]["id"] if feed else None)
            if b.button("更新我的成长档案" if history else "建立成长档案"):
                open_page("我的成长档案")
        else:
            st.markdown("#### 从制度到办理")
            c = st.columns(3)
            for col, name in zip(c, ["制度图谱", "政策实验室", "智能体评测"] if user["role"] == "admin"
                                 else ["制度图谱", "机会雷达", "协同申办"]):
                if col.button(name, width="stretch"):
                    open_page(name)


def number(field, value, key):
    low, high = BOUNDS[field]
    return st.number_input(FIELDS[field], float(low), float(high),
                           None if value is None else float(value),
                           step=float(step_for(field)), key=key, placeholder="暂未填写")


def archive(history, run, open_page):
    last = history[0] if history else {}
    revision = last.get("revision")
    if st.session_state.pop("growth_notice", ""):
        st.success("档案已更新。")
    st.caption("可选填，排名百分比越小越靠前。仅保留最近 20 次记录，不需要填写姓名、学号或证件号码。")
    with st.form(f"record_{revision}"):
        cols = st.columns(3)
        profile = {}
        for i, field in enumerate(("gpa", "credits", "grade", "rank", "moral", "failed", "days", "income")):
            with cols[i % 3]:
                profile[field] = number(field, last.get("profile", {}).get(field), f"archive_{revision}_{field}")
        goals = st.text_input("目标", last.get("goals", ""), max_chars=300, placeholder="例如，申报创新项目和学业奖学金")
        experience = st.text_area("经历与成果", last.get("experience", ""), max_chars=600)
        consent = st.checkbox("允许在本机保存以上信息，用于机会匹配和申请预填")
        if st.form_submit_button("保存成长记录", type="primary"):
            run("growth_save", revision=revision, profile=profile, goals=goals, experience=experience, consent=consent)
            st.session_state.growth_notice = True
            st.rerun()
    if st.button("按当前档案匹配机会"):
        open_page("机会雷达")
    if not history:
        return
    st.markdown("#### 我的变化")
    data = pd.DataFrame([{"记录时间":datetime.fromisoformat(h["created"]).astimezone().strftime("%Y-%m-%d %H:%M:%S"),
                          **{FIELDS[k]: v for k, v in h["profile"].items()},
                          "目标":h["goals"], "经历":h["experience"]} for h in reversed(history)])
    options = [f for f in FIELDS.values() if f in data]
    if options and len(history) > 1:
        f = st.selectbox("趋势指标", options)
        st.line_chart(data[[f]].set_axis(range(1, len(data)+1)), color="#277960", x_label="记录顺序", height=190)
    st.dataframe(data, hide_index=True)
    with st.expander("清除成长档案"):
        delete = st.checkbox("确认移除本账号全部成长记录，已提交的申请不变")
        if st.button("删除档案", disabled=not delete):
            run("growth_delete", revision=revision)
            st.session_state.growth_notice = True
            st.rerun()


def show_targets(policy, profile):
    for field, target in nearest_targets(policy, profile).items():
        if target is None:
            st.warning(FIELDS[field] + "在输入范围内没有同时满足所有条件的值，请联系发布人。")
        else:
            diff = abs(profile[field] - target)
            unit = " 个百分点" if field in ("rank", "moral") else ""
            st.write(f"{FIELDS[field]}从 {profile[field]:g} 调整到 {target:g}，相差 {diff:g}{unit}。")


def local_model(rag):
    url = urlsplit(rag.llm.base_url or "")
    return rag.llm if url.hostname in {"localhost","127.0.0.1","::1"} and url.scheme in {"http","https"} else None


def radar(feed, record, open_page, student, rag):
    counts = [sum(e["status"] == s and (e["days_left"] or 0) >= 0 for e in feed) for s in STATUS]
    cols = st.columns(3)
    for col, label, count in zip(cols, STATUS.values(), counts):
        col.metric(label, count)
    st.caption("统计未截止的业务。目标与经历中的关键词只影响排序，不影响资格。")
    st.dataframe([{"业务": e["title"], "资格":STATUS[e["status"]], "截止":deadline(e),
                   "目标或经历相关": "是" if e["interest"] else "—"} for e in feed], hide_index=True)
    entry = select_entry(feed, "选择机会")
    policy = entry["policy"]
    profile = record["profile"]
    st.markdown("#### 离申请还差多少")
    st.write("当前", STATUS[entry["status"]], " · ", deadline(entry))
    show_targets(policy, profile)
    missing = [FIELDS[k] for k in dict.fromkeys(r["field"] for r in policy["rules"]) if profile.get(k) is None]
    if missing:
        st.info("待填写 " + "、".join(missing) + "。下方空缺项用最低值试算。")
    st.caption("拖动滑块，右侧同步核验。排名数值越低越好。试算不修改档案，不能替代审核。")
    a, b = st.columns(2)
    draft = {}
    with a:
        for field in dict.fromkeys(r["field"] for r in policy["rules"]):
            lo, hi = map(float, BOUNDS[field])
            draft[field] = st.slider(FIELDS[field], lo, hi, float(profile.get(field, lo)),
                float(step_for(field)), key=f"preview_{entry['id']}_{field}_{record.get('revision')}")
    with b:
        result = evaluate(policy, draft)
        n = sum(r["status"] == "pass" for r in result["rows"])
        st.progress(n/max(1,len(result["rows"])), text=f"试算 · {STATUS[result['status']]} · {n}/{len(result['rows'])} 项")
        for r in result["rows"]:
            st.write(("✓ " if r["status"] == "pass" else "◇ ") + r["evidence"])
        show_targets(policy, draft)
    st.write("需准备", "、".join(policy["materials"]) or "未列出材料")
    st.write("办理路线", " → ".join(policy["steps"]))
    if student and record.get("revision") and entry["id"]>0:
        with st.expander("我的本周行动建议"):
            st.caption("仅调用本机模型。发送目标、经历、业务名称和条件核验结果，不发送实际成绩。建议仅供参考。")
            model = local_model(rag)
            if not model:
                st.caption("请将本地模型地址设为本机地址。")
            if st.button("生成两条个性化建议", disabled=model is None):
                try:
                    for i, item in enumerate(coach(model, record, entry),1):
                        st.text(f"{i}. {item}")
                except Exception:
                    st.info("本机模型暂未生成建议。请先核对上方差距，再按清单准备材料。")
    if st.button("进入协同申办", type="primary", disabled=(entry["days_left"] or 0)<0):
        jump("协同申办", open_page, entry["id"])
    if student and st.button("补充档案"):
        open_page("我的成长档案")


def select_entry(feed, label):
    options = {e["id"]:e for e in feed}
    selected = st.session_state.pop("growth_choice", None)
    widget = "growth_select_"+label
    if selected in options:
        st.session_state[widget] = selected
    elif st.session_state.get(widget) not in options:
        st.session_state.pop(widget, None)
    key = st.selectbox(label, list(options), key=widget,
                       format_func=lambda k: f"{options[k]['title']} · {k if k>0 else '示例 '+str(-k)}")
    return options[key]


@st.cache_resource
def ocr_reader():
    from rapidocr import RapidOCR
    return RapidOCR()


def read_ocr(content):
    return "\n".join(ocr_reader()(content).txts or ())


def filing(feed, record, student, run, rag, open_page):
    st.markdown("#### 01　找到办事入口")
    query = st.text_input("一句话描述需求", placeholder="我想申请奖学金，绩点 3.7，专业排名前 12%，无挂科")
    ranked = search_agent(query, feed)
    if ranked and query and st.session_state.get("last_intent") != query:
        st.session_state.growth_choice = ranked[0]["id"]
    st.session_state.last_intent = query
    if query and st.button("请配置的模型辅助选择业务", help="会将本次描述和业务名称发送给侧栏配置的模型，材料和档案不会发送。"):
        ranked = search_agent(query, feed, rag.llm)
        if ranked:
            st.session_state.growth_choice = ranked[0]["id"]
    if query and not ranked:
        st.info("没有匹配到业务名称，请从完整目录手动选择。")
    ordered = ranked + [e for e in feed if e not in ranked]
    entry = select_entry(ordered, "确认办理事项")
    p, pid = entry["policy"], entry["id"]
    st.write(deadline(entry), " · ", " → ".join(p["steps"]))
    with st.expander("核对依据"):
        st.text(p["source"])
    st.markdown("#### 02　核对材料")
    st.write("材料清单", "、".join(p["materials"]) or "无")
    st.caption("仅用脱敏样例。按正文开头的材料名称和文内数值初筛，不核验真伪。提交时仅保存表单和核对摘要，不保存原文件。")
    ocr = st.checkbox("本机识别图片与扫描件")
    files = st.file_uploader("每份不超过 10 MB", type=["txt","pdf","docx","jpg","jpeg","png"],
                             accept_multiple_files=True, key=f"proof_{pid}", max_upload_size=10)
    texts = {}
    errors = []
    for i, f in enumerate(files):
        try:
            content = read_material(f.name, f.getvalue(), read_ocr if ocr else None)
            if not content.strip():
                raise ValueError
            texts[f"{i+1} · {f.name}"] = content
        except Exception:
            errors.append(f.name)
    if errors:
        st.warning("以下文件无法读取，请移除后换用文字版，或开启识别并检查本机 OCR 组件。" + "、".join(errors))
    report = material_agent(p, texts)
    for m in p["materials"]:
        st.write(m, " · ", "、".join(report["matches"].get(m, [])) or "尚未识别")
    if texts and len(report["matches"]) < len(p["materials"]):
        st.caption("材料名称未匹配时，可用本机模型查看前 4 份材料各前 1200 字。仅提供核对线索，不自动放行。")
        model = local_model(rag)
        if st.button("查找可能使用其他名称的材料", disabled=model is None):
            try:
                clues = suggest_proof(model,p,texts,report)
                for name, material, evidence in clues:
                    st.text(f"{name} 可能是{material}，请核对文件标题。依据「{evidence}」")
                if not clues:
                    st.info("未找到可复核的原文线索，请确认文件标题。")
            except Exception:
                st.info("本机模型暂不可用，已保留上方材料核对结果。")
    st.markdown("#### 03　确认预填信息")
    draft = form_agent(p, record["profile"], query, report)
    stamp = sha256(str((pid, draft, report)).encode()).hexdigest()[:16]
    profile = {}
    cols = st.columns(2)
    for i, (field, (value, origin)) in enumerate(draft.items()):
        with cols[i % 2]:
            profile[field] = number(field, value, f"fill_{field}_{stamp}")
            st.caption(origin + (" · 材料读数 " + " / ".join(map(str, report["readings"][field]))
                                  if field in report["readings"] else ""))
    result = review_agent(p, profile, report)
    st.markdown("#### 04　独立复核")
    st.write("规则判定", STATUS[result["outcome"]["status"]])
    st.dataframe([{"条件":FIELDS[r["field"]], "要求":r["evidence"], "核验":STATUS[r["status"]]}
                  for r in result["outcome"]["rows"]], hide_index=True)
    show_targets(p, profile)
    for key, message in [("missing","请补交"), ("conflicts","材料和表单数值不一致，请核对")]:
        if result[key]:
            st.warning(message + " · " + "、".join(result[key]))
    summary = {"事项":p["title"], "申请信息":{FIELDS[k]:v for k,v in profile.items()},
               "缺少材料":result["missing"], "读数冲突":result["conflicts"], "未读文件数":len(errors),
               "流程":p["steps"], "资格":STATUS[result["outcome"]["status"]]}
    st.download_button("下载申请草稿", json.dumps(summary, ensure_ascii=False, indent=2), file_name="申请草稿.json")
    if not student or pid < 0:
        st.caption("仅学生账号可以提交已发布的业务。")
        return
    if (entry["days_left"] or 0)<0:
        st.warning("该事项已截止。")
        return
    signature = sha256(str((stamp, profile)).encode()).hexdigest()
    ready = result["ready"] and not errors
    confirmed = st.checkbox("我已核对本人信息和材料，确认提交校内模拟审批", disabled=not ready, key="ok_"+signature)
    if st.button("提交申请", type="primary", disabled=not (ready and confirmed)):
        receipt = run("submit", id=pid, profile=profile, materials=p["materials"],
                      review={"核对材料":p["materials"], "已比较字段":[FIELDS[k] for k in profile if k in report["readings"]]})
        st.success(f"已提交申请 #{receipt['id']}，等待 {p['steps'][0]} 审核。")
    if st.button("查看申请进度"):
        st.session_state.requested_rules_tab = "申请进度"
        open_page("智行办事")


def graph(feed):
    entry = select_entry(feed, "图谱中心")
    policy = entry["policy"]
    kinds = ["业务", "条件", "证明材料", "审批节点", "关联业务"]
    nodes, links, detail = [], [], {}
    def node(name, kind, text):
        idx = str(len(nodes))
        nodes.append({"id":idx, "name":name, "category":kind, "symbolSize":[48,26,24,34,19][kind]})
        detail[idx] = text
        return idx
    root = node(entry["title"], 0, policy["source"])
    def link(a, b):
        links.append({"source":a, "target":b})
    shared = {}
    for rule in policy["rules"]:
        label = FIELDS[rule["field"]] + rule["op"] + str(rule["value"])
        link(root, node(label, 1, rule["evidence"]))
    for material in policy["materials"]:
        idx = node(material, 2, "需提交 " + material)
        link(root, idx)
        shared[("materials", material)] = idx
    prev = root
    for order, step in enumerate(policy["steps"], 1):
        idx = node(str(order)+" · "+step, 3, "审批顺序 " + " → ".join(policy["steps"]))
        link(prev, idx)
        prev = idx
        shared[("steps", step)] = idx
    for other in feed:
        if other["id"] == entry["id"]:
            continue
        sources = [idx for (key, name), idx in shared.items() if name in other["policy"][key]]
        if sources:
            idx = node(other["title"]+" · "+str(other["id"]), 4, other["policy"]["source"])
            for a in sources:
                link(a, idx)
    st.caption("拖动节点整理关系，滚轮缩放，悬停突出相邻项。相同材料或审批部门会连到其他业务。")
    st.echarts_chart({"color":["#186253","#de9151","#588fb2","#8462a1","#b88e51"],
        "tooltip":{"renderMode":"richText"}, "legend":{"data":kinds,"bottom":4},
        "series":[{"type":"graph","layout":"force","roam":True,"draggable":True,
        "categories":[{"name":k} for k in kinds],"data":nodes,"links":links,
        "force":{"repulsion":440,"edgeLength":[82,146],"gravity":.12},
        "edgeSymbol":["none","arrow"],"edgeSymbolSize":7,
        "label":{"show":True,"position":"bottom","width":140,"overflow":"truncate"},
        "lineStyle":{"color":"source","width":2,"curveness":.1},
        "emphasis":{"focus":"adjacency"}}]}, height=455, alt="业务条件、材料和审批关系。可在下方逐项核对原文。")
    choice = st.selectbox("核对节点依据", list(detail),
                          format_func=lambda x: kinds[nodes[int(x)]["category"]]+" · "+nodes[int(x)]["name"])
    st.text(detail[choice])


def evaluation():
    st.markdown("#### 资格判断对照实验")
    st.caption("同一段制度分别只检查第一条和执行完整审核，比较结果与标注是否一致。计时含编译及两次检查。")
    default = Path(__file__).with_name("tests").joinpath("competition_cases.json").read_bytes()
    st.download_button("下载标注示例", default, "cases.json")
    upload = st.file_uploader("自定义脱敏用例，最多 500 条", type="json", max_upload_size=3)
    raw = upload.getvalue() if upload else default
    if st.button("运行评测", type="primary"):
        try:
            rows = benchmark(json.loads(raw))
        except (KeyError, TypeError, ValueError, ArithmeticError, RecursionError):
            st.error("文件内容不符合标注示例，请检查字段、数值和样本量。")
            return
        a,b,c = st.columns(3)
        for col, field in [(a,"首条规则"),(b,"完整审核")]:
            hits = sum(r[field]==r["预期"] for r in rows)
            col.metric(f"{field} · {hits}/{len(rows)}", f"{hits/len(rows):.1%}")
        c.metric("平均耗时", f"{sum(r['耗时 ms'] for r in rows)/len(rows):.2f} ms")
        st.dataframe(rows,hide_index=True)
        st.markdown("#### 申办全流程回放")
        flow = workflow_benchmark()
        st.write(f"业务选择、材料识别、预填和核验共 {len(flow)} 个固定场景，{sum(r['结果']=='一致' for r in flow)} 个符合预期。")
        st.dataframe(flow, hide_index=True)
        st.download_button("导出本次结果", json.dumps({"资格":rows,"申办":flow},ensure_ascii=False,indent=2),
                           file_name="评测结果.json", on_click="ignore")
    st.caption("内置数据均为合成用例，只反映本机规则和流程的运行情况，不代表真实学校准确率或大模型能力。")


def show_growth(page, user, open_page, rag):
    try:
        run, history, catalog = context(user)
        student = user["role"] == "student"
        if page == "我的成长档案" and student:
            return archive(history, run, open_page)
        if page == "智能体评测" and user["role"] == "admin":
            return evaluation()
        if page == "政策实验室" and user["role"] == "admin":
            from rulelens_ui import campus_simulator
            if catalog and st.toggle("试调已发布制度"):
                original = select_entry(catalog, "选取基准制度")["policy"]
            else:
                st.caption("虚拟学业奖学金，以当前规则为基准。要对比两个草案，可进入智行办事中的版本沙盘。")
                original = examples()[1]["policy"]
            return campus_simulator(original, original)
        if not catalog:
            st.info("暂无已发布业务。以下为虚拟样例，无法提交，不代表学校政策。")
        if page == "制度图谱":
            return graph(catalog or examples())
        if not student:
            st.caption("教职工预览使用虚拟学生数据，不读取学生个人档案。")
        record = (history[0] if history else {"profile":{}}) if student else {"profile":SAMPLE}
        feed = discover(catalog or examples(), record)
        if page == "机会雷达":
            radar(feed, record, open_page, student, rag)
        elif page == "协同申办":
            filing(feed, record, student, run, rag, open_page)
    except (ValueError, PermissionError) as error:
        st.warning(str(error))
