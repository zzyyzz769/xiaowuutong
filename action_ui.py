"""Action desk components. All consequential writes require a user gesture."""
from datetime import datetime,timedelta
import json
import streamlit as st
from campus_hub import ROOMS
from campus_action import (CATEGORIES,WEEKDAYS,TIMES,month_request,windows_for,
                           schedule,commit,reminders,constraints)
from campus_plans import busy


def month(h,plan,go):
    if not month_request(plan):return
    topic=plan["topic"]
    days,times=windows_for(plan["text"])
    now=datetime.now()
    with st.container(border=True):
        st.markdown("#### "+topic+"　·　未来四周")
        st.caption(("独立练习，不安排搭档。" if constraints(plan["text"])["solo"] else "先给自己留出练习时间。")
                   +"每周 1 小时，预留 10 分钟转场。按课表、报名活动和个人日程避让。")
        a,b,c=st.columns([1.3,1.4,1])
        days=a.multiselect("哪几天有空",WEEKDAYS,default=days)
        times=b.multiselect("可用时段",list(TIMES),default=times)
        room=c.selectbox("练习地点偏好",ROOMS,index=ROOMS.index(plan["room"]))
        occupied=busy(h,now.date(),now.date()+timedelta(days=27))
        slots=schedule(topic,room,days,times,occupied,now)
        existing=[e for e in h.calendar() if e["note"].startswith("四周自主练习")
                  and e["title"].startswith(topic+" · ") and datetime.fromisoformat(e["finish"])>now]
        if existing:
            st.success(f'日程中有 {len(existing)} 次待完成的{topic}练习。')
            for e in existing:st.text(e["start"][:16].replace("T"," ")+"　"+e["title"])
            if st.button("查看或修改练习日程"):go("日程安排")
            return
        n=sum(bool(r["block"]) for r in slots)
        st.progress(n/4,text=f'已排定 {n}/4 周 · 跳过 {sum(r["skipped"] for r in slots)} 个冲突或已过时段')
        for col,r in zip(st.columns(4),slots):
            block=r["block"]
            with col:
                st.caption(f'第 {r["week"]} 周')
                if block:
                    st.markdown(f'**{block[0]:%m/%d %H:%M}**')
                else:st.warning("暂无空档")
                st.write(r["task"])
        st.caption("只写入你的日程，不预约机位、不代办报名。机房开放时间请向管理方核实。")
        if st.button("确认写入四次练习",type="primary",disabled=n<4):
            try:commit(h,slots)
            except ValueError as exc:st.warning(str(exc))
            else:st.rerun()


def desk(h,data,go):
    if h.role!="student":
        reviews=sorted((e for e in data["inbox"] if e["can_review"]),key=lambda e:e["due"] or "9999")
        if reviews:
            e=reviews[0]
            with st.container(border=True):
                st.markdown(f'**优先处理**　{len(reviews)} 份申请待你复核')
                st.text(e["title"]+"　·　"+(e["due"] or "未设置截止日期")+"　·　按申请截止日排序")
                if st.button("打开这份申请",key="staff_first"):
                    st.session_state.focus_application=e["id"]
                    go("申请进度")
        return
    from growth_ui import context
    with h.rag._connect() as c:
        h._verify(c)
        saved=c.execute("SELECT body FROM hub_alerts WHERE user=?",(h.name,)).fetchone()
    state=json.loads(saved[0]) if saved else dict(enabled=[],hidden=[])
    def save():
        with h.tx("student") as c:
            c.execute("INSERT OR REPLACE INTO hub_alerts VALUES(?,?)",(h.name,json.dumps(state)))
        st.rerun()
    with st.expander("我的主动提醒"+(" · 已开启" if state["enabled"] else " · 自选提醒内容")):
        st.caption("只在打开首页时检查本账号的资料与日程，不发外部消息、不代提交。清空选择并保存即可关闭。")
        with st.form("alert_settings"):
            categories=st.multiselect("希望收到哪些提醒",CATEGORIES,default=state["enabled"] if saved else CATEGORIES)
            reset=st.checkbox("重新显示已忽略的提醒")
            if st.form_submit_button("保存提醒偏好"):
                state["enabled"]=categories
                if reset or not categories:state["hidden"]=[]
                save()
    if not state["enabled"]:return
    now=datetime.now()
    run,history,_=context(h.user)
    courses=CATEGORIES[2] in state["enabled"]
    occupied=[]
    if courses and data["events"]:
        end=max(datetime.fromisoformat(e["ends_at"]).date() for e in data["events"])
        occupied=busy(h,now.date(),min(end,now.date()+timedelta(days=60)))
    scoped={**data,"events":[e for e in data["events"] if courses and
                            datetime.fromisoformat(e["ends_at"])<=now+timedelta(days=60)]}
    todo=reminders(scoped,history[0] if history else {},run("updates") if CATEGORIES[1] in state["enabled"] else [],
                   h.calendar() if CATEGORIES[3] in state["enabled"] else [],occupied,now,state["enabled"])
    todo=[r for r in todo if r["token"] not in state["hidden"]]
    if not todo:
        st.caption("已检查本次订阅，暂时没有新提醒。")
        return
    with st.container(border=True):
        st.markdown(f'#### 现在值得关注的 {len(todo)} 件事')
        for r in todo:
            a,b,c=st.columns([5,1.25,1],vertical_alignment="center")
            a.text(r["label"])
            a.caption(r["group"]+"　·　"+r["when"])
            if b.button("去看看",key="see"+r["token"],width="stretch"):
                key={"申请进度":"focus_application","协同申办":"growth_choice","活动报名":"event_focus"}.get(r["page"])
                if key:st.session_state[key]=r["ref"]
                go(r["page"])
            if c.button("忽略",key="hide"+r["token"],width="stretch"):
                state["hidden"]=(state["hidden"]+[r["token"]])[-300:]
                save()
