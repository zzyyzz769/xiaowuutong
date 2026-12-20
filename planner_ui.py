"""日程和政策推演界面。"""
from datetime import datetime, date, time, timedelta
import re
import streamlit as st
from campus_cards import action, bars, chart, flow, ribbon, row, COLORS
from campus_plans import (TRACKS, allocate_resources, audit, busy, collision, compare, itinerary,
                          ical, parse_notice, windows, DAY)
from campus_hub import week

WEEKDAYS=["周一","周二","周三","周四","周五","周六","周日"]


def read_notice(text,key):
    from growth import read_material
    from growth_ui import read_ocr
    f=st.file_uploader("通知截图或文件 · 10 MB 以内",type=["png","jpg","jpeg","pdf","docx","txt"],key=key+"_file")
    if f and st.button("读取文件并替换下方文本",key=key+"_read"):
        try:
            with st.spinner("本机识别中…"):
                content=read_material(f.name,f.getvalue(),read_ocr)
                if content.strip():
                    st.session_state[key]=content[:40000]
                else:
                    st.warning("没有读到文字，请粘贴文本。")
        except Exception:
            st.warning("未能读取文件。可改用清晰截图，或直接粘贴文字。")
    if key not in st.session_state:
        st.session_state[key]=text
    body=st.text_area("粘贴或核对原文",key=key,height=105,max_chars=40000)
    return body,parse_notice(body)


def timeline(events,first):
    series=[]
    for i in range(7):
        day=first+i*DAY
        data=[]
        for a,b,t,p in events:
            if a.date()<=day<=b.date():
                lo=max(a,datetime.combine(day,time.min))
                hi=min(b,datetime.combine(day+DAY,time.min))
                if lo>=hi:
                    continue
                data.append({"value":[(lo-datetime.combine(day,time.min)).seconds/3600,6-i],
                           "name":a.strftime("%H:%M")+"–"+b.strftime("%H:%M")+" "+t+" "+p,
                           "symbolSize":[max(8,min(75,(hi-lo).seconds/180)),18]})
        series.append({"type":"scatter","symbol":"roundRect","data":data,"name":WEEKDAYS[i]})
    chart(series,258,"本周日程，点的横坐标是开始时间，悬停查看详情",
          xAxis={"type":"value","min":0,"max":24,"interval":3,"axisLabel":{"formatter":"{value}时"}},
          yAxis={"type":"category","data":list(reversed(WEEKDAYS))},grid={"top":12,"bottom":28,"left":48,"right":30},
          tooltip={"renderMode":"richText","formatter":"{b}"})


def agenda(h,text):
    view=st.radio("我的日历",["安排新事项","顺路一起办","一周总览","修改或移除"],horizontal=True,label_visibility="collapsed")
    if view=="顺路一起办":
        return route_ui(h)
    today=date.today()
    items=h.calendar()
    key=None
    if view=="一周总览":
        first=st.date_input("查看哪一天所在的周",today)
        first=week(first)
        events=busy(h,first,first+6*DAY)
        ribbon("本周安排",f"{first:%m/%d} — {first+6*DAY:%m/%d}　共 {len(events)} 项","合并个人事项、课表、已报名活动和已确认的技能互助。图中标记表示开始时间。")
        timeline(events,first)
        for a,b,t,p in events:
            row(a.strftime("%m/%d %H:%M")+"–"+b.strftime("%H:%M"),t+" · "+p)
        st.download_button("导出这一周到日历 · 提前 30 分钟提醒",ical(events),"一周安排.ics","text/calendar",disabled=not events)
        st.caption("提醒由导入文件的日历应用执行。本机网页不会在后台推送。")
        return
    if view=="修改或移除":
        if not items:
            st.info("还没有个人日程。课表和报名请去原页面调整。")
            return
        d=items[st.selectbox("个人安排",range(len(items)),format_func=lambda i:items[i]["start"][:16]+"　"+items[i]["title"])]
        key=d["id"]
        start=datetime.fromisoformat(d["start"])
        end=datetime.fromisoformat(d["finish"])
        location,notes,title=d["place"],d["note"],d["title"]
        if st.button("从个人日程移除",key=f"del{key}"):
            action(h.remove_event,key,msg="已从日程移除")
    else:
        body,matches=read_notice(text,"agenda_raw")
        d=matches[st.selectbox("识别到的时间，请逐项核对",range(len(matches)),
            format_func=lambda i:f"{matches[i]['day']}　{matches[i]['source'][:55]}")] if matches else {}
        clocks=d.get("times",[])
        start=datetime.combine(d.get("day",today+DAY),clocks[0] if clocks else time(9))
        end=datetime.combine(start.date(),clocks[1]) if len(clocks)>1 else start+timedelta(minutes=30)
        title=(body.splitlines()[0][:40] if body.strip() else "")
        location,notes=d.get("place",""),d.get("notes","")
        if matches:
            st.caption("缺少年份按今年，缺少时间按 09:00，单个时刻预留半小时。识别结果需要人工确认。")
        if d.get("deadline"):
            end=start
            start=end-timedelta(minutes=30)
            st.info("检测到截止时间，默认提前半小时办理。请核对准备和路程所需的时间。")
    name=st.text_input("事项或考试名称",title,max_chars=100)
    a,b=st.columns(2)
    place=a.text_input("地点",location,max_chars=120)
    note=b.text_input("需带材料与备注",notes,max_chars=800)
    mode=st.radio("时间安排",["指定时间","帮我找空档"],horizontal=True)
    travel=st.slider("每项安排前后预留通勤（分钟）",0,120,15,5)
    if mode=="帮我找空档":
        a,b,c=st.columns(3)
        first=a.date_input("最早可办",today)
        last=b.date_input("办理截止日",max(first,end.date()))
        cutoff=c.time_input("最晚办完",end.time())
        if not first<=last<=first+90*DAY:
            st.warning("请把查询范围设在 90 天内。")
            return
        a,b,c=st.columns(3)
        opening=a.time_input("窗口开放",time(9))
        closing=b.time_input("窗口关闭",time(17))
        mins=c.number_input("需时（分钟）",5,480,30,5)
        days=st.multiselect("可办日期",WEEKDAYS,WEEKDAYS[:5])
        records=busy(h,first,last,key)
        earliest=max(datetime.combine(first,opening),datetime.now().replace(second=0,microsecond=0)+timedelta(minutes=1))
        candidates=list(windows(earliest,datetime.combine(last,cutoff),opening,closing,mins,records,travel,
                                [WEEKDAYS.index(d)+1 for d in days]))
        if not candidates:
            st.warning("没有能按时办完的空档。试着调整日期、开放时间或改约其他窗口。")
            return
        a,b=st.selectbox("每天最早可行的一段",candidates,format_func=lambda x:x[0].strftime("%m/%d %H:%M")+" – "+x[1].strftime("%H:%M"))
    else:
        x,y,z=st.columns(3)
        day=x.date_input("日期",start.date())
        a=datetime.combine(day,y.time_input("开始",start.time()))
        b=datetime.combine(day,z.time_input("结束",end.time()))
    conflicts=collision(a,b,busy(h,a.date()-DAY,b.date()+DAY,key),travel)
    if a>=b:
        st.warning("结束时间应晚于开始时间。")
    elif conflicts:
        st.warning("和已有安排或通勤时间重叠。可以切换到帮我找空档。")
        for lo,hi,t,p in conflicts:
            row(t,f"{lo:%H:%M} 至 {hi:%H:%M}　{p}")
    else:
        flow([f"{a:%H:%M} 开始",place or "核对地点",f"{b:%H:%M} 结束"],1)
    if st.button("确认保存到我的日程",type="primary",disabled=bool(conflicts or a>=b or not name.strip())):
        action(h.book,name,a,b,place,note,key,msg="已保存。可在一周总览导出，也可以回来重新安排。")


def route_ui(h):
    st.caption("按办事先后顺序填写每站开放窗口和从上一站过来的时间。默认值仅作示例，实际开放日和路程请向窗口确认。")
    first=date.today()+DAY
    a,b=st.columns(2)
    start=datetime.combine(a.date_input("出发日期",first),a.time_input("出发时间",time(8,30)))
    due=datetime.combine(b.date_input("全部办结日期",first+6*DAY),b.time_input("办结时限",time(17)))
    if not start<due<=start+90*DAY:
        st.warning("请将截止时间设在出发后 90 天内。")
        return
    days=st.multiselect("窗口开放日",WEEKDAYS,WEEKDAYS[:5],key="road_days")
    n=st.slider("去几个地方",2,6,3)
    steps=[]
    for i in range(n):
        with st.expander(f"第 {i+1} 站",expanded=i==0):
            a,b=st.columns(2)
            title=a.text_input("办理事项",["开具证明","盖章","交材料","","",""][i],key=f"road_t{i}",max_chars=100)
            place=b.text_input("办理地点",["东区服务台","中心区学院楼","西区办事大厅","","",""][i],key=f"road_p{i}",max_chars=100)
            opens=a.time_input("开放",time(9),key=f"road_o{i}")
            closes=b.time_input("关闭",time(17),key=f"road_c{i}")
            transfer=a.number_input("前往此站的分钟数",0,180,15,key=f"road_m{i}")
            minutes=b.number_input("办理分钟数",5,480,25,key=f"road_l{i}")
            closed=st.checkbox("该站临时停办",key=f"road_f{i}")
            steps.append(dict(title=title,place=place,opens=opens,closes=closes,minutes=minutes,transfer=transfer,closed=closed))
    if any(not s["title"].strip() or not s["place"].strip() for s in steps):
        st.caption("请补全每个窗口的事项和地址。")
        return
    records=busy(h,start.date()-DAY,due.date()+DAY)
    path,issue=itinerary(steps,start,due,records,[WEEKDAYS.index(d)+1 for d in days],10)
    if issue:
        st.warning(issue)
        return
    ribbon("连续办理",f"最早 {path[-1][1]:%m 月 %d 日 %H:%M} 办完","已避开本机课表、个人事项与已确认活动。按固定顺序计算，已有安排前后留 10 分钟。")
    flow([s["title"] for s in steps])
    for a,b,title,place in path:
        row(f"{a:%m/%d %H:%M} – {b:%H:%M}",title+" · "+place)
    if st.button("确认将整条路线加入日程",type="primary"):
        action(h.book_route,path,msg="全部步骤已加入。若窗口临时停办，请移除旧安排后重新计算。")


def semester(h,go):
    from rulelens_service import init,dispatch
    init()
    today=date.today()
    start=week()
    events=busy(h,start,start+6*DAY)
    occupied=sum((b-a).total_seconds()/3600 for a,b,_,_ in events)
    st.caption(f"本周已记录 {len(events)} 项安排，合计约 {occupied:.1f} 小时，重叠事项分别统计。剩余可投入时间请自行预估。")
    catalog=dispatch("catalog",{},h.role,h.name)
    dates={r["title"]+" #"+str(r["id"]):date.fromisoformat(r["due"]) for r in catalog if r.get("due")}
    saved=next(iter(h.objects("term")),{"free":14,"plans":[]})
    before={d["track"]:d for d in saved["plans"]}
    tracks=st.multiselect("选择最多三条路径",list(TRACKS),list(before) or ["转专业","竞赛","实习"],max_selections=3)
    if not tracks:
        return
    free=st.slider("扣除课表、休息等安排后，每周还有多少小时？",0,60,saved["free"])
    configs=[]
    results=[]
    hours=[]
    goals=[]
    for col,t in zip(st.columns(len(tracks)),tracks):
        with col:
            st.markdown("#### "+t)
            prev=before.get(t,{})
            hours.append(st.slider("每周小时 · "+t,0,40,prev.get("hours",5),key=t+"h"))
            with st.expander(TRACKS[t][0]+" · 修改假设"):
                goal=st.number_input("目标小时",1,2000,prev.get("goal",50),key=t+"g")
                goals.append(goal)
                done=st.number_input("已完成小时",0,2000,prev.get("done",0),key=t+"d")
                selected=st.selectbox("参考已发布业务的截止日",["自己填写",*dates],key=t+"s")
                original=date.fromisoformat(prev["due"]) if prev else today+70*DAY
                due=st.date_input("目标日期",dates.get(selected,original),key=t+"date"+selected)
                ready=st.checkbox("我已核对先修条件",value=prev.get("ready",False),key=t+"pre")
            configs.append(dict(track=t,goal=goal,hours=hours[-1],done=done,due=due.isoformat(),ready=ready))
            r=compare(t,hours[-1],goal,done,due,free,ready,today)
            results.append(r)
            st.caption(f"{due}　·　预计还能投入 {r['possible']} 小时")
            ratio=min(1.0,(done+r["possible"])/goal)
            st.progress(ratio,text=f"预计完成 {ratio:.0%} · 计划缺口 {r['gap']} 小时")
            for issue in r["issues"]:
                st.caption("⚑ "+issue)
    diff=free-sum(hours)
    ribbon("本周分配",f"合计 {sum(hours)} 小时，"+(f"超出 {-diff} 小时" if diff<0 else f"还剩 {diff} 小时"),
           "每条路径先按单独执行估算。若并行超支，请调整上面的滑块后再比较。目标工时均为自设，不代表录取概率。",1 if diff<0 else 0)
    bars(tracks,[("目标工时",goals),("还可投入",[r["possible"] for r in results]),("还差",[r["gap"] for r in results])],"预计可用工时与缺口")
    for t,r in zip(tracks,results):
        row(t,r["todo"])
    if st.button("保存这组假设",type="primary"):
        action(h.save_term,free,configs,msg="已保存，回来时会按剩余天数重新推演。")
    index=st.selectbox("接下来优先做什么？",range(len(results)),format_func=lambda i:tracks[i]+" · "+results[i]["todo"])
    if st.button("把下一步排进日程"):
        st.session_state.hub_input=("日程安排",results[index]["todo"])
        go("日程安排")


def audit_ui(text):
    sample="下周一09:00开始受理。下周二17:00截止。下周三10:00开具证明。"
    body,dates=read_notice(text or sample,"audit_raw")
    st.caption("日期根据常见格式提取，缺项用示例值。请核对开放日、窗口和通勤假设，结果仅供人工复查。")
    def milestone(column,label,pattern,offset,hour):
        selected=next((d for d in dates if re.search(pattern,d["source"])),{})
        day=column.date_input(label,selected.get("day",week()+offset*DAY))
        clocks=selected.get("times",[])
        clock=column.time_input(label+"时间",clocks[0] if clocks else time(hour))
        return datetime.combine(day,clock)
    a,b,c=st.columns(3)
    start=milestone(a,"受理开始","开始|受理|开放申请",7,9)
    proof=milestone(b,"证明可取","证明|开具|出证",9,10)
    due=milestone(c,"办结截止","截止|截至|最晚",8,17)
    a,b,c=st.columns(3)
    opens=a.time_input("窗口开放",time(9))
    closes=b.time_input("窗口关闭",time(17))
    minutes=c.number_input("办事分钟",5,480,30)
    days=st.multiselect("服务日",WEEKDAYS,WEEKDAYS[:5])
    a,b=st.columns(2)
    travel=a.slider("跨校区分钟",0,180,45,5)
    review=b.slider("后续审批自然小时",0,168,8)
    cap=a.number_input("可受理份数",0,500000,100)
    demand=b.number_input("预计申请数",0,500000,100)
    dependency=st.text_area("前置材料，每行写「甲 需要 乙」",value="\n".join(l for l in body.splitlines() if re.search("依赖|需要|→",l)),
                            placeholder="证明 需要 盖章\n盖章 需要 证明")
    if due-start>90*DAY:
        st.warning("请将推演窗口缩短到 90 天以内。")
        return
    findings,appointment,finish=audit(start,due,proof,opens,closes,[WEEKDAYS.index(d)+1 for d in days],minutes,travel,review,cap,demand,dependency)
    ribbon("通知可执行性检查",f"发现 {len(findings)} 项需要复查" if findings else "当前假设下可以按时办完",
           "时间线按最早可办的单人路径推演。容量单独检查，未推算排队和临时停办。",1 if findings else 0)
    points=[(start,"受理"),(proof,"取证"),(due,"截止")]
    if appointment:
        points.extend([(appointment[0],"到窗口"),(finish,"办结")])
    flow([t.strftime("%m/%d %H:%M")+" "+name for t,name in sorted(points)],sum(t<=due for t,name in points))
    for issue in findings:
        st.warning(issue)
    st.download_button("导出核查记录",("\ufeff"+body+"\n\n"+"\n".join(str(t)+" "+n for t,n in sorted(points))+
                        "\n"+("\n".join(findings) or "当前假设下未发现冲突")).encode(),"通知核查.txt")


def resources(h):
    scenarios={"晚间自习室":("间",40,180,[90,180,105,160,95,150,60,40,100]),
               "校园巴士":("班",35,260,[100,40,90,40,120,40,90,25,115]),
               "选修课程":("班",45,500,[100,45,60,65,130,90,100,20,30]),
               "社团活动":("场",25,200,[20,60,80,90,90,60,80,30,90])}
    mode=st.radio("资源类型",list(scenarios),horizontal=True)
    unit,seats,price,default=scenarios[mode]
    regions=["东区","中心区","西区"]
    periods=["18 时","20 时","22 时"] if mode=="晚间自习室" else ["早间","午间","傍晚"]
    st.caption("全部为可修改的虚构人次与成本。每份资源只服务一个地点的一个时段，同一学生跨时段算多次。")
    with st.expander("调整各地需求 · 人次"):
        needs=[]
        for i,t in enumerate(periods):
            for j,col in enumerate(st.columns(3)):
                needs.append(col.number_input(t+" · "+regions[j],0,10000,default[i*3+j],key=f"{mode}{i}{j}"))
    a,b,c=st.columns(3)
    seats=a.number_input("每"+unit+"容量",1,500,seats,key=mode+"capacity")
    price=b.number_input("每"+unit+"成本（元）",10,20000,price,key=mode+"price")
    budget=c.number_input("总预算（元）",0,100000,price*10,100,key=mode+"budget")
    policy=st.selectbox("分配偏好",["覆盖更多人次"]+[s+"优先" for s in regions])
    idx=regions.index(policy[:2]) if policy!="覆盖更多人次" and policy[:2] in regions else (1 if policy.startswith("中心区") else None)
    result,left,cost=allocate_resources(needs,seats,price,budget,idx)
    _,base,_=allocate_resources(needs,seats,price,budget)
    ribbon("资源试算",f"覆盖 {sum(needs)-sum(left)} / {sum(needs)} 人次，剩余 {budget-cost} 元",
           f"共安排 {sum(result)} {unit}，未满足 {sum(left)} 人次。同预算按总覆盖优先，未满足 {sum(base)} 人次。")
    focus=st.select_slider("拖动查看各时段",periods)
    offset=periods.index(focus)*3
    nodes=[]
    for i,region in enumerate(regions):
        j=offset+i
        nodes.append({"name":f"{region}\n{result[j]} {unit} · 缺 {left[j]}","value":needs[j],
          "x":[12,50,88][i],"y":[52,40,51][i],"symbolSize":min(115,78+needs[j]//6),
          "itemStyle":{"color":COLORS[1 if left[j] else 0],"shadowBlur":10,"shadowColor":"#0002"}})
    chart([{"type":"graph","layout":"none","top":70,"bottom":70,"left":"17%","right":"17%",
            "data":nodes,"draggable":True,"roam":True,"links":[{"source":0,"target":1},{"source":1,"target":2}],
            "label":{"show":True,"color":"#fff","lineHeight":18},"lineStyle":{"color":"#60897e","width":5,"curveness":.15}}],
            230,"校区示意图，橙色表示有缺口，连线为示意")
    st.caption("示意图可拖动和缩放。橙色表示缺口，绿色表示已覆盖。每次先分给新增覆盖人数最多的单元，指定区域优先时先补足该区。")
    bars(periods,[("需求",[sum(needs[i:i+3]) for i in (0,3,6)]),("缺口",[sum(left[i:i+3]) for i in (0,3,6)])],"分时段需求与缺口")
    st.dataframe([{"时段":periods[i//3],"区域":regions[i%3],"需求":v,"安排":result[i],"缺口":left[i],"成本":price*result[i]}
                  for i,v in enumerate(needs)],hide_index=True)

