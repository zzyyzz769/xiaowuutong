"""Student opportunity discovery and assisted filing, with explicit opt-in."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit
import pandas as pd
import altair as alt
import streamlit as st

from growth import (SAMPLE, STATUS, benchmark, coach, suggest_proof, discover, examples, form_agent,
                    material_agent, nearest_targets, read_material, review_agent,
                    search_agent, step_for, workflow_benchmark)
from rulelens_engine import BOUNDS, FIELDS, OPS, evaluate
from rulelens_service import init, dispatch
from campus_motion import track
from campus_advisor import advisor_probe
from policy_paths import FLAGS, explain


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
            inbox = run("inbox")
            active = {a["policy_id"] for a in inbox if a["latest"] and
                      (a["status"] in ("pending","approved") or a["can_correct"])}
            feed = [e for e in feed if (e["days_left"] or 0) >= 0 and e["id"] not in active]
            from access_ui import student_alerts
            student_alerts(run,catalog,open_page)
            if st.button("说说困难，帮我找资助"):
                open_page("机会雷达")
            for candidate in feed:
                if candidate.get("fund") and candidate["status"]=="pass" and candidate["fund"]["used"]<candidate["fund"]["budget"]//candidate["fund"]["unit"]:
                    if st.button(f'档案初筛符合 · {candidate["title"]}',key=f'offer_{candidate["id"]}'):
                        jump("协同申办",open_page,candidate["id"])
            corrections = [r for r in inbox if r["can_correct"]]
            if corrections:
                item = min(corrections, key=lambda r:r["due"] or "9999-12-31")
                st.markdown(f"#### 有 {len(corrections)} 份申请可以补正")
                st.text(f"#{item['id']} · {item['title']} · " + (item["due"] or "未设置日期") +
                        (" 截止" if item["due"] else ""))
                st.text("退回原因 · " + (item["reason"] or "历史记录未填写原因，请联系老师核对。"))
                if st.button("按意见补正", type="primary"):
                    st.session_state.correction_id = item["id"]
                    jump("协同申办", open_page, item["policy_id"])
            if inbox:
                latest = inbox[0]
                label = ("等待" + latest["step"] if latest["status"]=="pending" else
                         "已通过" if latest["status"]=="approved" else "已退回")
                if st.button(f"查看申请进度 · #{latest['id']} {latest['title']} · {label}"):
                    st.session_state.focus_application = latest["id"]
                    open_page("申请进度")
            st.markdown("#### 我的机会")
            if feed:
                top = feed[0]
                st.write(top["title"], " · ", STATUS[top["status"]], " · ", deadline(top))
                st.caption("按资格、目标相关性和剩余天数排序。已排除截止、审批中、待补正和已通过的业务。")
            else:
                st.caption("当前没有新的可申报业务，可先完善档案或试算示例。")
            a, b = st.columns(2)
            if a.button("查看申请条件", type="primary"):
                jump("机会雷达", open_page, feed[0]["id"] if feed else None)
            if b.button("更新成绩与目标" if history else "填写成绩与目标"):
                open_page("我的成长档案")
        else:
            st.markdown("#### 待办申请")
            init()
            role = "admin" if user["role"] == "admin" else "teacher"
            todo = [r for r in dispatch("inbox", {}, role, user["username"]) if r["can_review"]]
            text = f"有 {len(todo)} 份申请等你审核。" if todo else "目前没有需要你审核的申请。"
            left, right = st.columns([3,1])
            left.write(text)
            if right.button("查看申请", width="stretch"):
                open_page("申请进度")
            if role=="admin":
                if st.button("给定预算，比较资助方案",type="primary"):
                    st.session_state.budget_requested=True
                    open_page("版本沙盘")
                from access_ui import admin_alerts
                admin_alerts(user,open_page)


def number(field, value, key):
    if field in FLAGS:
        return st.selectbox(FLAGS[field],[None,0,1],index=0 if value is None else 1+int(value),
            format_func=lambda x:{None:"尚未确认",0:"否",1:"是"}[x],key=key)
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
        for i, field in enumerate(("gpa", "credits", "grade", "rank", "moral", "failed", "days", "income",*FLAGS)):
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
    if student:
        from funding_ui import advisor
        advisor(feed,record,rag,open_page,lambda action:dispatch(action,{},"student",st.session_state.user["username"]))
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
    if missing and not policy.get("routes"):
        st.info("待填写 " + "、".join(missing) + "。下方空缺项用最低值试算。")
    if policy.get("routes"):
        st.write(explain(entry))
    st.caption("拖动滑块，右侧同步核验。排名数值越低越好。试算不修改档案，不能替代审核。")
    a, b = st.columns(2)
    draft = {}
    with a:
        for field in dict.fromkeys(r["field"] for r in policy["rules"]):
            if policy.get("routes") and (field in FLAGS or field not in profile):
                draft[field]=number(field,profile.get(field),f"trial_{entry['id']}_{field}_{record.get('revision')}")
                continue
            lo, hi = map(float, BOUNDS[field])
            draft[field] = st.slider(FIELDS[field], lo, hi, float(profile.get(field, lo)),
                float(step_for(field)), key=f"preview_{entry['id']}_{field}_{record.get('revision')}")
    with b:
        result = evaluate(policy, draft)
        n = sum(r["status"] == "pass" for r in result["rows"])
        if result.get("paths"):
            st.write(explain(result))
        else:
            st.progress(n/max(1,len(result["rows"])), text=f"试算 · {STATUS[result['status']]} · {n}/{len(result['rows'])} 项")
        for r in result["rows"]:
            st.write(STATUS[r["status"]]+" · "+FIELDS[r["field"]]+" · "+r["evidence"])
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
    if st.button("填写申请", type="primary", disabled=(entry["days_left"] or 0)<0):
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


def filing(feed, record, student, run, rag, open_page, owner):
    journey = st.empty()
    steps = ["选择事项", "核对材料", "填写信息", "资格复核", "提交申请"]
    st.markdown("#### 01　找到办事入口")
    seed = st.session_state.get("filing_seed") or {}
    original = st.session_state.get("correction_id")
    if original is not None:
        item = next((r for r in run("inbox") if r["id"] == original and r["can_correct"]), None)
        if not item:
            st.warning("这次补正已失效、已提交或超过截止日，请到申请进度核对。")
            if st.button("查看申请进度"):
                open_page("申请进度")
            return
        old = run("detail", id=original)
        seed = {"pid":item["policy_id"], "values":json.loads(old["profile"]), "owner":owner}
        st.info(f"正在补正申请 #{original}。已带入原表数值，请核对并重新上传材料。补交后将从首个节点重新审批。")
        st.text("退回原因 · " + (item["reason"] or "历史记录未填写原因，请联系老师。"))
    if seed and (seed["owner"] != owner or not any(e["id"] == seed["pid"] for e in feed)):
        st.warning("原事项已不可用，请重新选择当前版本。")
        if st.button("查看申请条件"):
            open_page("机会雷达")
        return
    query = st.text_input("一句话描述需求", value=st.session_state.get("hub_input",("", ""))[1], placeholder="我想申请奖学金，绩点 3.7，专业排名前 12%，无挂科")
    ranked = search_agent(query, feed)
    if not original and ranked and query and st.session_state.get("last_intent") != query and "growth_choice" not in st.session_state:
        st.session_state.growth_choice = ranked[0]["id"]
    st.session_state.last_intent = query
    if not original and query and st.button("请配置的模型辅助选择业务", help="会将本次描述和业务名称发送给侧栏配置的模型，材料和档案不会发送。"):
        ranked = search_agent(query, feed, rag.llm)
        if ranked:
            st.session_state.growth_choice = ranked[0]["id"]
    if query and not ranked and not original:
        st.info("没有匹配到业务名称，请从完整目录手动选择。")
    ordered = ranked + [e for e in feed if e not in ranked]
    entry = select_entry([r for r in ordered if r["id"] == seed["pid"]] if original else ordered, "确认办理事项")
    p, pid = entry["policy"], entry["id"]
    if entry.get("fund"):
        from funding_ui import money
        st.info(money(entry)+"。预审通过不占用名额。")
    if seed and pid != seed["pid"]:
        st.session_state.pop("filing_seed", None)
        seed = {}
    pending = run("pending_id", id=pid) if student and pid > 0 else None
    if student and entry.get("visit"):
        from access_ui import student_visit
        student_visit(entry,rag,owner,run,open_page)
    if pending:
        st.info("已提交该事项，当前正在审批，无需重复填写。")
        if st.button("查看申请进度"):
            st.session_state.focus_application = pending
            open_page("申请进度")
        return
    st.write(deadline(entry), " · ", " → ".join(p["steps"]))
    with st.expander("核对依据"):
        st.text(p["source"])
    st.markdown("#### 02　核对材料")
    st.write("材料清单", "、".join(p["materials"]) or "无")
    st.caption("仅用脱敏样例。每份文件开头写明材料名称，后面附正文。排名请写成百分比，例如“专业排名前 17%”。系统只核对材料名称和可读取的数值，不核验真伪。提交时仅保存表单和核对摘要。")
    ocr = st.checkbox("本机识别图片与扫描件")
    files = st.file_uploader("每份不超过 10 MB", type=["txt","pdf","docx","jpg","jpeg","png"],
                             accept_multiple_files=True, key=f"proof_{pid}", max_upload_size=10)
    texts = {}
    errors = []
    cache = st.session_state.get("proof_text_cache", {})
    next_cache = {}
    fingerprints = []
    meter = st.progress(0., text=f"读取材料 · 0 / {len(files)}") if files else None
    for i, f in enumerate(files):
        try:
            data = f.getvalue()
            key = (owner,pid,ocr,f.name,sha256(data).hexdigest())
            fingerprints.append(key)
            content = cache.get(key)
            if content is None:
                content = read_material(f.name, data, read_ocr if ocr else None)
            if not content.strip():
                raise ValueError
            next_cache[key] = content
            texts[f"{i+1} · {f.name}"] = content
        except Exception:
            errors.append(f.name)
        meter.progress((i+1)/len(files), text=f"已处理 {i+1} / {len(files)} 份 · 读取成功 {len(texts)} 份")
    st.session_state.proof_text_cache = next_cache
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
    draft = form_agent(p, record["profile"], query, report, seed.get("values"),
                       "原申请" if original else seed.get("origin","校务问答"))
    stamp = sha256(str((owner, pid, original, draft, report)).encode()).hexdigest()[:16]
    profile = {}
    cols = st.columns(2)
    for i, (field, (value, origin)) in enumerate(draft.items()):
        with cols[i % 2]:
            profile[field] = number(field, value, f"fill_{field}_{stamp}")
            st.caption(origin + (" · 材料读数 " + " / ".join(map(str, report["readings"][field]))
                                  if field in report["readings"] else ""))
    result = review_agent(p, profile, report)
    done = (1 if result["missing"] or errors else
            2 if result["outcome"]["status"]=="unknown" or result["conflicts"] else
            3 if not result["ready"] else 4)
    can_submit = student and pid > 0 and (entry["days_left"] or 0)>=0
    track(steps if can_submit else steps[:-1], done, slot=journey,
          title="申请进度" if can_submit else "预审体验 · 不提交")
    st.markdown("#### 04　独立复核")
    st.write("规则判定", STATUS[result["outcome"]["status"]])
    if result["outcome"].get("paths"):
        st.write(explain(result["outcome"]))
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
    signature = sha256(str((stamp, profile, fingerprints)).encode()).hexdigest()
    ready = result["ready"] and not errors
    confirmed = st.checkbox("我已核对本人信息和材料，确认提交校内模拟审批", disabled=not ready, key="ok_"+signature)
    if st.button("提交补正申请" if original else "提交申请", type="primary", disabled=not (ready and confirmed)):
        receipt = run("submit", id=pid, profile=profile, proof_texts=texts, original=original)
        st.session_state.focus_application = receipt["id"]
        st.session_state.pop("proof_text_cache", None)
        st.session_state.pop("correction_id", None)
        track(steps, len(steps), title="申请已送达", slot=journey)
        st.success(f"已提交申请 #{receipt['id']}，等待 {p['steps'][0]} 审核。")
    if st.button("查看申请进度"):
        open_page("申请进度")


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
    from campus_study import HEADER, aggregate, independently_check,trial_kit
    with st.expander("新规则压力测试与匿名试用对照",expanded=True):
        if st.button("复验 2430 组分支判断"):
            m=independently_check()
            a,b,c=st.columns(3)
            a.metric("只看普通排名",f'{m["rank_only"]}/{m["total"]}')
            b.metric("完整路径判断",f'{m["exact"]}/{m["total"]}')
            c.metric("误放行",m["unsafe"])
            st.caption("固定模板的 10 组门槛与边界、缺失值组合，含重合边界。对照独立判断逻辑，不能代替陌生制度测试或真实用户试用。")
        st.caption("同一人完成同一类任务的两种方式。编号仅用 S01、T02 等匿名代码，角色填学生或教师。任务选查条件、填申请、审制度或选方案。结果填 0 或 1，同意统计填是。")
        st.download_button("下载试用包 · 两组任务、分组预案与判分表",trial_kit(),"study-kit.zip","application/zip")
        st.download_button("下载空白配对试用表",("\ufeff"+HEADER+"\r\n").encode(),"study.csv","text/csv")
        study=st.file_uploader("导入匿名试用表，仅在本次页面汇总",type=["csv"],max_upload_size=1)
        if study:
            try:
                import csv
                report=aggregate(study.getvalue().decode("utf-8-sig"))
                if report:
                    st.dataframe(report,hide_index=True)
                    st.caption("中位节省秒数只统计双方成功且正确的任务。负数表示校务通用时更长。")
                    st.download_button("下载汇总",json.dumps(report,ensure_ascii=False,indent=2),"summary.json")
                else:st.info("尚无同意统计的有效试用数据。")
            except (UnicodeError,ValueError,csv.Error) as err:st.error("请核对 UTF-8 格式和表格内容。"+str(err)[:100])
    st.markdown("#### 资格判断对照实验")
    st.caption("同一段制度分别只检查第一条和执行完整审核，比较结果与标注是否一致。计时含编译及两次检查。")
    default = Path(__file__).with_name("tests").joinpath("competition_cases.json").read_bytes()
    st.download_button("下载标注示例", default, "cases.json")
    upload = st.file_uploader("自定义脱敏用例，最多 500 条", type="json", max_upload_size=3)
    raw = upload.getvalue() if upload else default
    if st.button("运行评测", type="primary"):
        try:
            stages = ["规则对照", "申办回放", "问答核验"]
            slot = st.empty()
            track(stages,0,title="运行评测",busy=True,slot=slot)
            rows = benchmark(json.loads(raw))
        except (KeyError, TypeError, ValueError, ArithmeticError, RecursionError):
            slot.empty()
            st.error("文件内容不符合标注示例，请检查字段、数值和样本量。")
            return
        a,b,c = st.columns(3)
        for col, field in [(a,"首条规则"),(b,"完整审核")]:
            hits = sum(r[field]==r["预期"] for r in rows)
            col.metric(f"{field} · {hits}/{len(rows)}", f"{hits/len(rows):.1%}")
        c.metric("平均耗时", f"{sum(r['耗时 ms'] for r in rows)/len(rows):.2f} ms")
        st.dataframe(rows,hide_index=True)
        st.markdown("#### 申办全流程回放")
        track(stages,1,title="运行评测",busy=True,slot=slot)
        flow = workflow_benchmark()
        track(stages,2,title="核验模拟提问",busy=True,slot=slot)
        st.write(f"业务选择、材料识别、预填和核验共 {len(flow)} 个固定场景，{sum(r['结果']=='一致' for r in flow)} 个符合预期。")
        st.dataframe(flow, hide_index=True)
        st.markdown("#### 一句话查资格 · 500 组模拟提问")
        st.caption("在同一份虚拟制度上，组合绩点、专业排名、德育排名和挂科记录。包含临界值与缺项，按独立编写的条件核对提取值和判定。")
        probe = advisor_probe()
        cases = probe["样本"]
        track(stages,3,title="评测完成",slot=slot)
        issues = [r for r in cases if r["结果"]=="复查"]
        one,two,three = st.columns(3)
        one.metric("提取和判定均一致", f"{len(cases)-len(issues)} / {len(cases)}")
        two.metric("待复查", len(issues))
        three.metric("95% 的核验耗时不超过", f"{probe['P95 ms']:.4f} ms")
        st.caption("仅计本机单次事项匹配、数值提取、资格判断与答复生成。未计数据库、文档检索、外部模型和页面加载。")
        st.text(probe["模拟制度"])
        matrix = pd.DataFrame(cases).replace({"pass":"符合","fail":"不符合","unknown":"信息不足"})
        counts = matrix.groupby(["预期","实际"]).size().reset_index(name="数量")
        chart = alt.Chart(counts).mark_bar(cornerRadiusTopLeft=5,cornerRadiusTopRight=5).encode(
            x=alt.X("预期:N",title="独立计算的预期结果"),
            y=alt.Y("数量:Q",title="问题数"),color=alt.Color("实际:N",title="核验结果",
                scale=alt.Scale(domain=["符合","不符合","信息不足"],range=["#24705d","#bd6a39","#80669a"])),
            tooltip=["预期","实际","数量"]).properties(height=180)
        st.altair_chart(chart, width="stretch")
        st.dataframe(matrix.sort_values("结果",ascending=False),hide_index=True,height=225)
        st.download_button("导出本次结果", json.dumps({"资格":rows,"申办":flow,"模拟问答":probe},ensure_ascii=False,indent=2),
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
            filing(feed, record, student, run, rag, open_page, user["username"])
    except (ValueError, PermissionError) as error:
        st.warning(str(error))
