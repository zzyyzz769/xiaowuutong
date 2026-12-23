"""Private weekly plans and role-specific, actionable alerts."""
from datetime import datetime,timedelta
from hashlib import sha256
import re

from campus_plans import collision
from campus_language import constraints
from campus_hub import ROOMS,need
from growth import discover,STATUS

WEEKDAYS=["周"+d for d in "一二三四五六日"]
TIMES={"上午":(9,10),"下午":(14,16),"晚上":(19,20)}
TASKS={
    "视频剪辑":["选 6 个镜头，整理 20 秒分镜","完成粗剪，用镜头衔接讲清一件事","校对字幕，调整音量和色调","导出 60 秒成片，记录三处改动"],
    "海报设计":["明确受众，画两张构图","定主色和字阶，排一版初稿","测试远距离可读性并修改","导出屏幕版和打印版"],
    "英语口语":["录制一分钟自我介绍","听写并复述两段校园对话","模拟三分钟问答","重录同一话题，对照停顿和发音"],
    "学术写作":["确定问题，写检索词","比较三篇文献的证据","用自己的话完成一段论证","复核引用和局限，完成摘要"],
    "数据分析":["定义问题，选公开样本","核对缺失值，保留清洗记录","画图并核查异常点","写出结论和不能推断的部分"],
    "摄影":["选题，练习对焦和曝光","完成同一场景的三种构图","筛选和调色，保留原片","整理六张组照并写图注"],
    "编程入门":["搭好运行环境，完成输入输出","用判断和循环完成小工具","拆成函数并补边界测试","演示运行结果，整理使用说明"]}
CATEGORIES=["补正与截止","政策变化","课程空位","出发提醒"]


def month_request(plan):
    return plan["topic"] in TASKS and bool(re.search("一个月|一月内|四周|4周|学习计划|每周",plan["text"]))


def windows_for(raw):
    t=raw.replace("星期","周").replace("礼拜","周").replace("周天","周日")
    forbid=re.findall(r"周([一二三四五六日])(?:没空|不行|有课|不方便)",t)
    days=[day for day in WEEKDAYS if day in t and day[1] not in forbid]
    if not days:
        days=[d for d in WEEKDAYS[5:] if d[1] not in forbid]
    times=[k for k in TIMES if k in t] or list(TIMES)
    return days,times


def schedule(topic,room,days,periods,records,now=None):
    now=now or datetime.now()
    need(topic in TASKS and room in ROOMS,"请选择技能和练习地点。")
    slots=[]
    for i,task in enumerate(TASKS[topic]):
        chosen=None
        skipped=0
        for offset in range(i*7,i*7+7):
            d=now+timedelta(days=offset)
            if WEEKDAYS[d.weekday()] not in days:continue
            for hour in sorted(h for period in periods for h in TIMES[period]):
                a=d.replace(hour=hour,minute=0,second=0,microsecond=0)
                b=a+timedelta(minutes=60)
                if a<=now or collision(a,b,records,10):
                    skipped+=1
                    continue
                chosen=(a,b,f"{topic} · {task}",room)
                break
            if chosen:break
        slots.append(dict(week=i+1,task=task,block=chosen,skipped=skipped))
    return slots


def commit(h,slots):
    from campus_plans import committed
    blocks=[r["block"] for r in slots]
    need(len(blocks)==4 and all(blocks),"有未排定的一周，请先调整可用时间。")
    with h.tx("student") as c:
        now=datetime.now()
        for a,b,title,place in blocks:
            need(a>now and b-a==timedelta(hours=1),"时间已变化，请刷新后重排。")
            need(not collision(a,b,committed(c,h.rag,h.name,a.date(),b.date()),10),
                 "有新安排冲突，四周计划未写入。请重排。")
            c.execute("INSERT INTO hub_agenda(user,title,start,finish,place,note) VALUES(?,?,?,?,?,?)",
                      (h.name,title,a.isoformat(),b.isoformat(),place,"四周自主练习 · 仅个人日程，未预订场地"))


def reminders(data,profile,updates,calendar,occupied,now,enabled):
    todo=[]
    def add(group,when,label,page,ref,stamp):
        if group not in enabled:return
        token=sha256(str((group,page,ref,stamp)).encode()).hexdigest()[:24]
        todo.append(dict(group=group,when=when,label=label,page=page,ref=ref,token=token))
    today=now.date().isoformat()
    active=set()
    for r in data["inbox"]:
        if not r["latest"]:continue
        if r["status"] in ("pending","approved") or r["can_correct"]:active.add(r["policy_id"])
        if r["can_correct"]:
            add(CATEGORIES[0],r["due"] or "无截止日","补正材料 · "+r["title"],"申请进度",r["id"],r["due"])
    for e in discover(data["catalog"],profile):
        f=e.get("fund")
        if e["status"]!="pass" or e["id"] in active or (e["due"] and e["due"]<today):continue
        if f and f["used"]>=f["budget"]//f["unit"]:continue
        add(CATEGORIES[0],e["due"] or "无截止日","档案初筛符合 · "+e["title"],"协同申办",e["id"],e["due"])
    for u in updates:
        add(CATEGORIES[1],today,f'{u["title"]} 已修订 · 按上次申请 {STATUS[u["old"]]} → {STATUS[u["new"]]}',
            "协同申办",u["version"],u["application"])
    for e in data["events"]:
        if e["enrolled"] or e["enrolled_count"]>=e["capacity"]:continue
        a,b=(datetime.fromisoformat(e[k]) for k in ("starts_at","ends_at"))
        if a<=now or collision(a,b,occupied,10):continue
        if any(w["topic"] in e["title"] for w in data["wishes"]):
            add(CATEGORIES[2],a.strftime("%Y-%m-%d %H:%M"),"约过的课有空位 · "+e["title"],"活动报名",e["id"],e["starts_at"])
    for e in calendar:
        if not e["note"].startswith("线下办理 · 制度 #"):continue
        a=datetime.fromisoformat(e["start"])
        if now<=a<=now+timedelta(hours=24):
            add(CATEGORIES[3],a.strftime("%Y-%m-%d %H:%M"),e["title"]+" · "+e["place"],"日程安排",e["id"],e["start"])
    return sorted(todo,key=lambda r:r["when"])
