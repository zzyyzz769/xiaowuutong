"""同一份制度、同一批模拟学生，试办结果需经管理员确认后发布。"""
from copy import deepcopy
from datetime import date, datetime, time
import json
from pathlib import Path

import streamlit as st

from campus_access import (DEFAULT, START, MEASURES, REASONS, check_plan, clock, describe,
                           fingerprint, find_slot, latest_slot, preference, stress, target, to_agenda, traces)
from campus_cards import bars, ribbon


def minute(label, initial, key):
    t=st.time_input(label,time(initial//60,initial%60),step=300,key=key)
    return t.hour*60+t.minute


def plan_inputs(entry, tag):
    c=dict(entry.get("visit") or DEFAULT)
    with st.expander("核对办理地点、窗口和接驳班次"):
        st.caption("适用于截止日下午先取章，再坐车交材料的事项。请按实际安排填写，示例值不代表学校承诺。")
        for col,key,when,name in zip(st.columns(2),["first","last"],["stamp","end"],["取章","收件"]):
            with col:
                c[key]=st.text_input(name+"地点",c[key],max_chars=48,key=tag+key).strip()
                c[when]=minute(name+"截止",c[when],tag+when)
        a,b=st.columns(2)
        c["bus"]=a.slider("发车间隔（分钟）",5,60,c["bus"],key=tag+"bus")
        c["access"]=b.slider("每几班有一班无障碍车",1,6,c["access"],key=tag+"access")
        c["extra"]=a.checkbox("在两班之间加车",c["extra"],key=tag+"extra")
        c["saved"]=b.slider("自助取章可节约的分钟数",0,10,c["saved"],key=tag+"saved")
        st.caption("取章 13:05 至 19:50，收件 13:05 至 20:40。13:00 首班可无障碍乘坐。仅在每班均可无障碍乘坐时，加开车也可无障碍乘坐。")
    return check_plan(c)


def replay(row, base, alt):
    data={k:dict(paths=row[k],rule={f:plan["config"][f] for f in ("stamp","end")})
          for k,plan in (("before",base),("after",alt))}
    html=Path(__file__).with_name("assets").joinpath("visit.html").read_text("utf8")
    st.iframe(html.replace("__PAYLOAD__",json.dumps(data)),height=436,alt="同一学生两条路径的办理时间回放")
    a,b=row["before"]
    diff=b["depart"]-a["depart"]
    if row["diff"]:
        st.write(f'原安排下，两次都在 {clock(a["arrive"])} 到站。无障碍接驳要多等 {diff} 分钟，'
                 f'交完材料已是 {clock(b["finish"])}，超过收件时间 {b["finish"]-base["config"]["end"]} 分钟。')
        after=row["after"][1]
        if after["ok"]:
            st.write(f'调整后，无障碍路线可乘 {clock(after["depart"])} 的车，{clock(after["finish"])} 交完材料。')
    else:
        st.write("两条路线原本都能办完。" if a["ok"] else "两条路线原本都没赶上，先解决" + a["reason"] + "的问题。")
    with st.expander("逐步查看这名学生的时间表"):
        rows=[]
        for k,plan in (("before",base),("after",alt)):
            for kind,p in zip(["普通","无障碍"],row[k]):
                stopped=p["stamp"]>plan["config"]["stamp"]
                rows.append({"方案":("原来" if k=="before" else "调整后")+" · "+kind,
                             "取章":clock(p["stamp"]),"到站":"—" if stopped else clock(p["arrive"]),
                             "乘车":"—" if stopped else clock(p["depart"]),
                             "交完":"—" if stopped else clock(p["finish"]),"结果":p["reason"] or "按时办完"})
        st.dataframe(rows,hide_index=True,width="stretch")


def preview(students, policy, edited, entry, open_page,api=None):
    tag="trial_"+str(entry.get("id",0))+fingerprint(policy)[:12]
    try:
        config=plan_inputs(entry,tag)
    except ValueError as exc:
        st.warning(str(exc))
        return
    a,b=st.columns(2)
    goal=a.segmented_control("优先目标",["缩小差距","办完更多"],default="缩小差距",required=True)
    budget=b.slider("可用调整预算（模拟点数）",0,sum(c for _,c in MEASURES),4,key=tag+"budget")
    equal=goal=="缩小差距"
    result=stress(students,config,budget,equal)
    n=result["pairs"]
    if not n:
        st.info(f'本次没有通过资格预审的样本，另有 {result["unknown"]} 人待核实。请先检查条件。')
        return
    base,best=result["base"],result["best"]
    ribbon(f'截止日下午  /  {len(students)} 名合成学生中 {n} 名符合，{result["unknown"]} 名待核实',
           f'符合条件的 {n} 人中，有 {n-base["stepfree"]} 人按无障碍路线赶不上',
           f'每个人走两次，只有接驳条件不同。原来有 {base["gap"]} 人能坐普通车办完，换成无障碍车却无法办完。')
    choices=sorted((p for p in result["plans"] if p["cost"]<=budget),
                   key=lambda p:preference(p,equal))
    def label(i):
        p=choices[i]
        return ("推荐 · " if not i else "")+("、".join(p["actions"]) or "保持原安排")+f'  /  {p["cost"]} 点'
    select_key=tag+f'_{goal}_{budget}_{best["mask"]}_{n}_{tuple(config.values())}'
    idx=st.selectbox(f'预算内有 {len(choices)} 种组合，可以换一个试试',range(len(choices)),format_func=label,key=select_key)
    alt=choices[idx]
    if st.session_state.pop("pilot_pressure",False):st.session_state[tag+"mode"]="压力测试"
    mode=st.segmented_control("试办视角",["常规试办","压力测试"],required=True,default="常规试办",key=tag+"mode")
    if mode=="压力测试":
        from pressure_ui import panel
        def recheck(fix):
            limit=max(budget,fix["cost"])
            st.session_state[tag+"budget"]=limit
            available=sorted([p for p in result["plans"] if p["cost"]<=limit],key=lambda p:preference(p,equal))
            k=tag+f'_{goal}_{limit}_{available[0]["mask"]}_{n}_{tuple(config.values())}'
            st.session_state[k]=next(i for i,p in enumerate(available) if p["mask"]==fix["mask"])
        panel(result,alt,tag,replay,recheck,api)
        return
    for col,k,title in zip(st.columns(3),("normal","stepfree","gap"),("普通路线办完","无障碍路线办完","两条路线结果不同")):
        col.metric(title,f'{alt[k]} 人',delta=f'{alt[k]-base[k]:+d} 人',delta_color="inverse" if k=="gap" else "normal")
    other=min(choices,key=lambda p:preference(p,not equal))
    if alt["gap"]>base["gap"]:
        st.warning(f'这组调整会使路线差异从 {base["gap"]} 人扩大到 {alt["gap"]} 人。')
    if (alt["served"],alt["gap"])!=(other["served"],other["gap"]):
        st.caption(f'同样预算，若优先{"办完更多" if equal else "缩小差距"}，普通路线能办完 {other["normal"]} 人，'
                   f'无障碍路线 {other["stepfree"]} 人，差异 {other["gap"]} 人。')
    st.caption(f'原安排 · {describe(config)}')
    ordered=traces(result,alt)
    def name(i):
        t=ordered[i]
        return f'学生 #{t["id"]}　{clock(t["params"][0])} 出发　'+(t["before"][1]["reason"] or "原可办完")+(
            " → 调整后赶得上" if t["fixed"] else "")
    pos=st.selectbox("看一名学生怎么走",range(n),format_func=name)
    replay(ordered[pos],base,alt)
    with st.expander("反过来算，消除差距至少需要多少预算？"):
        pct=st.slider("两种路线都能按时办完的比例至少达到（%）",0,100,70,5)
        plan=target(result["plans"],n,pct)
        if plan is None:
            attainable=max(p["stepfree"] for p in result["plans"] if not p["gap"])
            st.info(f'现有措施无法达到这个目标。在两条路线结果相同的前提下，最多能办完 {attainable}/{n} 人。')
        else:
            st.write(f'至少需要 {plan["cost"]} 点，两条路线各有 {plan["stepfree"]}/{n} 人办完。'
                     +("、".join(plan["actions"]) or "目前已经达到目标。"))
            if alt["mask"]!=plan["mask"]:
                def adopt():
                    st.session_state[tag+"budget"]=plan["cost"]
                    available=sorted([p for p in result["plans"] if p["cost"]<=plan["cost"]],
                                     key=lambda p:preference(p,equal))
                    k=tag+f'_{goal}_{plan["cost"]}_{available[0]["mask"]}_{n}_{tuple(config.values())}'
                    st.session_state[k]=available.index(plan)
                st.button("用这组预算和方案重新试办",on_click=adopt)
        curve=[max(p["stepfree"] for p in result["plans"] if not p["gap"] and p["cost"]<=i)
               if any(not p["gap"] and p["cost"]<=i for p in result["plans"]) else None
               for i in range(sum(c for _,c in MEASURES)+1)]
        bars([str(i) for i in range(len(curve))],[("结果相同时最多办完的人数",curve)],"预算与可办完人数")
        st.caption("横轴为模拟预算，空白表示该预算无法消除差距或无人办完。按这批样本计算，不能推断全校真实效果。")
    with st.expander("还有谁赶不上？核对原因和全部组合"):
        st.caption("两种路线各试一次，图中统计未办完的次数，每次只计首要原因。同一名学生可能计两次。")
        bars(list(REASONS[:3]),[(k,[p["causes"].get(r,0) for r in REASONS[:3]])
                                  for k,p in (("原安排",base),("调整后",alt))],"未办完的原因")
        st.caption("优先目标相同时比较另一项目标，再优先节约点数。点数为示例成本，不代表经费。")
        st.write("　".join(f"{s} {c} 点" for s,c in MEASURES))
        st.caption("模拟出发 13:30–16:30，排队 5–20 分钟，步行 3–12 分钟，车程 16 或 22 分钟，交材料 4–13 分钟。未模拟车辆容量与排队拥堵。")
        st.dataframe([{"组合":"、".join(p["actions"]) or "原安排","成本":p["cost"],"预算内":p["cost"]<=budget,
                       "普通办完":p["normal"],"无障碍办完":p["stepfree"],"差异人数":p["gap"]}
                       for p in result["plans"]],hide_index=True,width="stretch")
    record={"title":policy["title"],"synthetic":True,"rules":edited["rules"],"selected":alt["mask"],
            "example":ordered[pos],"target_percent":pct,"min_cost_plan":plan,**result}
    st.download_button("下载试办记录和比较结果",json.dumps(record,ensure_ascii=False,indent=2),
                       "trial.json","application/json")
    st.markdown("#### 带回发布页")
    st.write(describe(alt["config"]))
    if edited["rules"]!=policy["rules"]:
        st.warning("门槛滑块已改变资格范围。请恢复原值，或在正文改好门槛后重新生成规则再试办。")
        return
    if not entry and st.session_state.get("rules_current")!=policy:
        st.caption("这是一份示例。如要发布自己的制度，请先到编辑页生成规则。")
        if st.button("去编辑制度"):
            open_page("制度编译")
        return
    changed=any(st.session_state.get("rules_draft_"+k,"").strip()!=policy[k].strip() for k in ("title","source"))
    if changed and st.session_state.get("rules_draft_source"):
        if not st.checkbox("允许本次试办的版本替换编辑框里尚未发布的草案"):
            return
    if st.button("带回编辑与发布",type="primary"):
        st.session_state.rules_pending_visit=dict(policy=deepcopy(policy),config=alt["config"],
            signature=fingerprint(policy),previous=entry.get("id"),due=entry.get("due"))
        open_page("制度编译")


def admin_alerts(user,open_page):
    from rulelens_service import dispatch
    counts=dispatch("visit_counts",{},"admin",user["username"])
    catalog=dispatch("catalog",{},"admin",user["username"])
    names={r["id"]:r["title"] for r in catalog}
    if counts:
        st.markdown("#### 哪一步最难办？")
        st.caption("学生主动反馈的次数，按每人每个版本的最后一次选择汇总。与沙盘模拟结果分开统计。")
        for row in counts:
            st.text(f'{names.get(row["policy_id"],"历史制度")} · {row["reason"]}　{row["n"]} 人')
    if st.button("试办一次，看看学生能否按时办完"):
        if counts or catalog:
            st.session_state.sim_published_id=counts[0]["policy_id"] if counts else next(
                (e["id"] for e in catalog if e.get("visit")),catalog[0]["id"])
        st.session_state.visit_requested=True
        open_page("版本沙盘")


def student_alerts(run,catalog,open_page):
    for row in run("visit_mine"):
        if row["current"]!=row["original"]:
            st.write(f'你反馈过「{row["reason"]}」的事项《{row["title"]}》已有新版。请核对新安排，旧日程未自动修改。')
            a,b=st.columns(2)
            if a.button("核对新版",key=f'check_{row["original"]}'):
                st.session_state.growth_choice=row["current"]
                open_page("协同申办")
            if b.button("撤回旧反馈",key=f'dismiss_{row["original"]}'):
                run("visit_feedback",id=row["original"],reason="")
                st.rerun()
    active=[e for e in catalog if e.get("visit") and e["due"]>=date.today().isoformat()]
    if active:
        first=min(active,key=lambda e:e["due"])
        if st.button(f'按我的课表找空档 · {first["title"]}'):
            st.session_state.growth_choice=first["id"]
            open_page("协同申办")


def student_visit(entry,rag,owner,run,open_page):
    from campus_hub import Hub
    from campus_plans import busy
    hub=Hub(rag,{"username":owner,"role":"student"})
    day=date.fromisoformat(entry["due"])
    cfg=entry["visit"]
    pid=entry["id"]
    tag=f"v_{pid}_"
    now=datetime.now()
    if day<now.date():
        st.caption("这份线下安排已过期。")
        return
    with st.container(border=True):
        st.markdown(f"#### {day:%m 月 %d 日}　我能赶上吗？")
        st.write(describe(cfg))
        saved=[e for e in hub.calendar() if e["note"]==f"线下办理 · 制度 #{pid}"]
        if saved:
            st.success(f'个人日程中已有 {len(saved)} 段安排，起始时间 {saved[0]["start"][:16].replace("T"," ")}。')
            if st.button("去日程安排核对"):
                open_page("日程安排")
        else:
            a,b=st.columns(2,vertical_alignment="bottom")
            with a:
                earliest=minute("最早可到取章处",START,tag+"ready")
            adapt=b.toggle("需要无障碍接驳",key=tag+"stepfree")
            with st.expander("调整个人用时估计"):
                queue=st.slider("排队取章（分钟）",1,90,15,key=tag+"queue")
                walk=st.slider("走到车站（分钟）",1,60,8,key=tag+"walk")
                ride=st.slider("乘车（分钟）",1,120,20,key=tag+"ride")
                desk=st.slider("交材料（分钟）",1,60,10,key=tag+"desk")
            minimum=now.hour*60+now.minute+1 if day==now.date() else START
            events=busy(hub,day,day)
            path,blocks,reason=find_slot(cfg,day,max(minimum,earliest),queue,walk,ride,desk,adapt,events)
            last=latest_slot(cfg,day,minimum,queue,walk,ride,desk,adapt,events)
            if blocks:
                st.caption("已避开或遇到的日程 · "+"、".join(dict.fromkeys(e[2] for e in blocks)))
            if path:
                if last and last["start"]!=path["start"]:
                    mode=st.segmented_control("按哪个时间出发",["尽早办完","最晚出发"],default="尽早办完",
                                              required=True,key=tag+"mode")
                    if mode=="最晚出发":
                        path=last
                ribbon("按已录入的课表、活动、技能互助和个人日程试排",
                       f'{clock(path["start"])} 开始取章，预计提前 {cfg["end"]-path["finish"]} 分钟交完',
                       f'{clock(path["stamp"])} 取完章　→　{clock(path["arrive"])} 到站　→　'
                       f'{clock(path["depart"])} 坐车　→　{clock(path["finish"])} 交完材料',2)
                st.caption("整段行程前后各留 10 分钟避开日程。只写入个人日历，不会代你提交申请或预约车辆。")
                if st.button("把三段行程加入我的日程"):
                    fresh=next((e for e in run("catalog") if e["id"]==pid),None)
                    if not fresh or fresh.get("visit")!=cfg or fresh["due"]!=entry["due"]:
                        raise ValueError("制度有变，请刷新后重新试排。")
                    hub.book_route(to_agenda(entry,path),visit_id=pid)
                    st.rerun()
            else:
                if last:
                    st.warning(f'按当前时间赶不上。若能提前 {earliest-last["start"]} 分钟，最晚 {clock(last["start"])} '
                               f'到取章处，乘 {clock(last["depart"])} 的车可在 {clock(last["finish"])} 交完。')
                else:
                    st.warning(f"按当前估计无法排下。{reason}。请核对已录入的日程，或向老师反馈困难。")
        mine=next((r["reason"] for r in run("visit_mine") if r["original"]==pid),None)
        with st.expander("反馈办理困难"+(" · 已反馈「"+mine+"」" if mine else "")):
            st.caption("系统按账号保留本版本最后一次选择。管理员查看原因和人数汇总，不附课表、路线或出行偏好。")
            reason=st.selectbox("哪一步最难办？",REASONS,index=REASONS.index(mine) if mine else 0,key=tag+"reason")
            if st.button("更新反馈" if mine else "提交困难反馈"):
                run("visit_feedback",id=pid,reason=reason)
                st.rerun()
            if mine and st.button("撤回本次反馈"):
                run("visit_feedback",id=pid,reason="")
                st.rerun()
