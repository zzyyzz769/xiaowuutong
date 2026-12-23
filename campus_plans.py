"""日历、路线比较与资源推演。时间使用校区本地时间。"""
import re
import hashlib
from datetime import date, datetime, time, timedelta, timezone
from campus_hub import week, need

DAY = timedelta(days=1)
DATE = r"(?:(20\d\d)[年./-])?(\d{1,2})[月./-](\d{1,2})日?"
CLOCK = r"(上午|下午|晚上)?\s*(\d{1,2})[:：点时](\d{1,2})?"


def parse_notice(text, today=None):
    today=today or date.today()
    rows=[]
    last=None
    for part in re.split(r"[\n；;。]",text[:40000]):
        part=part.strip()
        if not part:
            continue
        dates=list(re.finditer(DATE,part))
        if not dates:
            wd=re.search(r"(下|本)?(?:星期|周)([一二三四五六日天])",part)
            if wd:
                last=week(today)+timedelta(days=("一二三四五六日".index(wd[2].replace("天","日"))+
                                                (7 if wd[1]=="下" else 0)))
            elif last is None or not re.search(CLOCK,part):
                continue
        for i,m in enumerate(dates or [None]):
            if m:
                try:
                    last=date(int(m[1] or today.year),int(m[2]),int(m[3]))
                except ValueError:
                    last=None
                    continue
            cut=part[m.end() if m else 0:dates[i+1].start() if i+1<len(dates) else len(part)]
            clocks=[]
            for t in re.finditer(CLOCK,cut):
                h,mm=int(t[2]),int(t[3] or 0)
                if (t[1] in ("下午","晚上") or (not t[1] and clocks and clocks[0].hour>=12)) and h<12:
                    h+=12
                if h<24 and mm<60:
                    clocks.append(time(h,mm))
            def field(pattern):
                hit=re.search(pattern+r"\s*[:：]?\s*([^，,。；;\n]{1,65})",part) or re.search(pattern+r"\s*[:：]?\s*([^，,。；;\n]{1,65})",text)
                return hit[1].strip() if hit else ""
            rows.append(dict(day=last,times=clocks[:2],place=field(r"(?:地点|地址|位置)"),
                        notes=field(r"(?:需携带|携带|材料|请提交|需提交)"),source=part[:300],
                        deadline=bool(re.search("截止|截至|最晚|之前",part))))
    return rows[:40]


def busy(hub, first, last, skip=None):
    with hub.rag._connect() as conn:
        hub._verify(conn)
        return committed(conn,hub.rag,hub.name,first,last,skip)


def committed(conn,rag,user,first,last,skip=None):
    """The same calendar for preview and transactional checks, including pending writes."""
    records=[]
    def put(a,b,title,place):
        a,b=datetime.fromisoformat(a),datetime.fromisoformat(b)
        if a.tzinfo:
            a,b=a.astimezone().replace(tzinfo=None),b.astimezone().replace(tzinfo=None)
        if a.date()<=last and b.date()>=first:
            records.append((a,b,title,place))
    tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "hub_agenda" in tables:
        for e in conn.execute("SELECT * FROM hub_agenda WHERE user=? AND id!=? AND start<? AND finish>=?",
                              (user,skip or -1,(last+DAY).isoformat(),first.isoformat())):
            put(e["start"],e["finish"],e["title"],e["place"])
    for a in conn.execute("""SELECT a.* FROM activities a JOIN activity_enrollments e
        ON e.activity_id=a.id WHERE e.username=? AND a.status='published'""",(user,)):
        put(a["starts_at"],a["ends_at"],a["title"],a["location"])
    if "hub_object" in tables:
        import json
        for row in conn.execute("SELECT info FROM hub_object WHERE kind='exchange'"):
            x=json.loads(row[0])
            if user in x["people"] and x["status"] in ("已约定","已完成"):
                put(x["start"],(datetime.fromisoformat(x["start"])+timedelta(hours=1)).isoformat(),
                    "技能互助 · "+x["teaches"][x["people"].index(user)],"双方约定")
    setting=conn.execute("SELECT current_week FROM user_settings WHERE username=?",(user,)).fetchone()
    current=int(setting[0]) if setting else 1
    courses=[dict(r) for r in conn.execute("SELECT * FROM schedule_entries WHERE username=?",(user,))]
    d=first
    while d<=last:
        w=current+(week(d)-week()).days//7
        for row in courses:
            if row["weekday"]==d.isoweekday() and rag._schedule_week_matches(row,w):
                records.append((datetime.combine(d,time.fromisoformat(row["start_time"])),
                       datetime.combine(d,time.fromisoformat(row["end_time"])),row["course_name"],row["location"]))
        d+=DAY
    return sorted(records)


def require_free(conn,rag,user,start,end,skip=None,*,private=False):
    records=committed(conn,rag,user,start.date(),end.date(),skip)
    hits=collision(start,end,records,0)
    if hits:
        if private:
            raise ValueError("有成员的日程发生冲突，请重新协调时段。")
        a,b,title,_=hits[0]
        raise ValueError(f"与「{title}」{a:%m月%d日 %H:%M}–{b:%H:%M} 冲突，请另选时间。")


def collision(start,end,records,travel):
    delta=timedelta(minutes=travel)
    return [r for r in records if r[0] < end+delta and r[1]+delta > start]


def windows(start,deadline,opens,closes,minutes,records,travel,days):
    need(minutes>0 and travel>=0,"耗时须为正，通勤时间不能为负。")
    d=start.date()
    while d<=deadline.date() and d<=start.date()+timedelta(days=90):
        if d.isoweekday() in days:
            a=max(start,datetime.combine(d,opens))
            stop=min(deadline,datetime.combine(d,closes))
            delta=timedelta(minutes=minutes)
            while a+delta<=stop:
                blocked=collision(a,a+delta,records,travel)
                if not blocked:
                    yield a,a+delta
                    break
                a=max(r[1] for r in blocked)+timedelta(minutes=travel)
        d+=DAY


def itinerary(steps,start,deadline,records,days,buffer):
    """Earliest finish for a fixed order. Later starts cannot free an earlier slot."""
    road=[]
    for step in steps:
        if step["closed"]:
            return [],step["title"]+" 暂停受理，请换窗口或重新开放。"
        earliest=start+timedelta(minutes=step["transfer"])
        reserve=[(a,b+timedelta(minutes=step["transfer"]),name,place) for a,b,name,place in records]
        slot=next(windows(earliest,deadline,step["opens"],step["closes"],step["minutes"],
                          reserve,buffer,days),None)
        if not slot:
            return [],step["title"]+" 在剩余时间里办不完，请调整窗口、出发时间或截止日期。"
        start=slot[1]
        road.append((*slot,step["title"],step["place"]))
    return road,""


def ical(records):
    def escape(s):
        return str(s).replace("\\","\\\\").replace("\r","").replace("\n","\\n").replace(";","\\;").replace(",","\\,")
    def fold(line):
        current=""
        for char in line:
            if len((current+char).encode())>74:
                yield current
                current=" "
            current+=char
        yield current
    lines=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//CampusMind//Local Campus//ZH"]
    for a,b,t,p in records:
        uid=hashlib.sha256(str((a,b,t,p)).encode()).hexdigest()
        lines.extend(["BEGIN:VEVENT","UID:"+uid+"@campus.local",
            "DTSTAMP:"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            "DTSTART:"+a.strftime("%Y%m%dT%H%M%S"),"DTEND:"+b.strftime("%Y%m%dT%H%M%S"),
            "SUMMARY:"+escape(t),"LOCATION:"+escape(p),"BEGIN:VALARM","TRIGGER:-PT30M",
            "ACTION:DISPLAY","DESCRIPTION:"+escape(t),"END:VALARM","END:VEVENT"])
    lines.append("END:VCALENDAR")
    return ("\r\n".join(x for l in lines for x in fold(l))+"\r\n").encode()


def circular(text):
    graph={}
    for part in re.split("[，。；,;\\n]",text):
        match=re.fullmatch(r"\s*(.{1,26}?)\s*(?:依赖|需要|须先取得|->|→)\s*(.{1,26}?)\s*",part)
        if match:
            graph.setdefault(match[1].strip(),[]).append(match[2].strip())
    stack=[]
    seen=set()
    def visit(k):
        if k in stack:
            return stack[stack.index(k):]+[k]
        if k in seen or len(stack)>100:
            return []
        stack.append(k)
        for x in graph.get(k,[]):
            found=visit(x)
            if found:
                return found
        stack.pop()
        seen.add(k)
        return []
    for node in graph:
        path=visit(node)
        if path:
            return path
    return []


def audit(start,deadline,proof,opens,closes,days,minutes,transfer,review,capacity,demand,dependency):
    earliest=max(start,proof)+timedelta(minutes=transfer)
    findings=[]
    if deadline<=start:
        findings.append("入口开放时提交就已截止，请调整先后顺序。")
    if proof>=deadline:
        findings.append("证明开具时已截止，需提前出证或延长受理期。")
    if earliest>=deadline and proof<deadline:
        findings.append("拿到证明再赶到窗口已来不及，请缩短通勤或增设线上渠道。")
    route=next(windows(earliest,deadline,opens,closes,minutes,[],0,days),None)
    finish=None
    if not route:
        findings.append("开放时段里找不到足够的连续办理时间，请增加窗口时段。")
    else:
        finish=route[1]+timedelta(hours=review)
        if finish>deadline:
            findings.append("按必须在截止前完成审批推演，最早办结仍会超时。可把提交与审批截止日分开。")
    path=circular(dependency)
    if path:
        findings.append("存在循环前置条件，请允许替代证明或移除一项依赖。"+" → ".join(path))
    if demand>capacity:
        findings.append(f"预计还缺 {demand-capacity} 个名额，请安排增补或候补。")
    return findings,route,finish


TRACKS={"转专业":("先修课程","完成先修课并核对转入要求","整理成绩证明，向目标院系确认申请窗口"),
        "科研":("文献与实验","找一篇能复现的论文","完成最小实验并约导师讨论"),
        "竞赛":("开发与答辩","邀请互补队友，验证一个核心问题","完成作品复现和答辩演练"),
        "实习":("作品与面试","准备一份有证据的项目经历","完成简历修改和一次模拟面试")}


def compare(track,hours,goal,completed,due,free,ready,today=None):
    today=today or date.today()
    days=(due-today).days
    weekly=min(hours,free)
    possible=int(max(0,days)*weekly/7)
    gap=max(0,goal-completed-possible)
    issues=[]
    if days<0:
        issues.append("已错过日期，请核对下一批")
    if not ready:
        issues.append("先修条件尚未确认")
    if hours>free:
        issues.append(f"本周分配超出 {hours-free} 小时")
    if gap:
        issues.append(f"截止前约差 {gap} 小时")
    return dict(track=track,days=days,weekly=weekly,gap=gap,possible=possible,issues=issues,
                todo=TRACKS[track][1 if not ready or completed<goal/2 else 2])


def allocate_resources(needs,capacity,cost,budget,priority=None):
    """Each purchased unit serves one site and one time period at identical cost."""
    need(capacity>0 and cost>0 and budget>=0,"请检查资源单价与容量。")
    allocations=[0]*len(needs)
    remaining=needs.copy()
    for _ in range(int(budget//cost)):
        ranked=sorted(range(len(needs)),key=lambda i:(priority is not None and i%3==priority and remaining[i]>0,
                      min(capacity,remaining[i]),remaining[i],-i),reverse=True)
        if not ranked or remaining[ranked[0]]<=0:
            break
        i=ranked[0]
        allocations[i]+=1
        remaining[i]=max(0,remaining[i]-capacity)
    return allocations,remaining,sum(allocations)*cost

