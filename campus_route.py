"""Map one goal to connected actions. Status always comes from visible records."""
from datetime import date, datetime, timedelta
import json
import re
from campus_hub import TOPICS, understand, cycles, span, week, match
from campus_plans import busy, collision
from campus_nav import sections, routes

# The identifiers are server-side actions, never browser-provided page names.
ACTIONS = {
    "class":"我想学","seats":"我想学","review":"我想学","learn":"我想学",
    "peer":"技能互助","team":"校园出题","issue":"校园出题","deliver":"我的作品",
    "passon":"项目传承","time":"日程安排","term":"学期推演","activity":"活动报名",
    "match":"机会雷达","apply":"协同申办","result":"申请进度","guide":"办事向导",
    "budget":"版本沙盘","access":"版本沙盘","policy":"制度编译","supply":"校园资源",
    "audit":"通知体检","approve":"申请进度","check":"我的知识库","ask":"教务问答",
    "timetable":"我的课表","skills":"我的成长档案","plan":"学业规划","chat":"消息中心",
}
COPY = {
    "class":("征集与排班","按意向选时间和场地"),
    "seats":("比较排班","用虚拟班级试排两个时段"),
    "review":("审核开班","核实场地与讲师，再通知学生"),
    "learn":("找课或约课","看已有场次，没开班也能登记"),
    "peer":("技能互助","用会的技能换一次练习"),
    "team":("项目与队友","匹配分工，试做一项小任务"),
    "issue":("发布项目","拆出可以验收的任务"),
    "deliver":("我的作品","验收后可授权下一届接手"),
    "passon":("项目交接","查看交接说明并申请接手"),
    "time":("安排时间","结合课表，避开时间冲突"),
    "term":("学期推演","试着调整每周投入的时间"),
    "activity":("查看活动","确认场次和剩余名额"),
    "match":("匹配机会","对照条件、材料和互斥限制"),
    "apply":("准备申请","核对本人信息，确认后再提交"),
    "result":("跟进审批","查看结果和老师的补正意见"),
    "guide":("办理清单","整理材料与办理顺序"),
    "budget":("分配预算","比较三种策略的受益范围"),
    "access":("模拟试办","普通和无障碍路线能否办完"),
    "policy":("核准与发布","核对条款、材料与审批流程"),
    "supply":("资源安排","比较教室、座位和车次"),
    "audit":("检查通知","排查日期与办理冲突"),
    "approve":("审批申请","按当前节点复核材料"),
    "check":("查阅文件","核对最新版制度"),
    "ask":("校务问答","查询原文与办理方法"),
    "timetable":("查看课表","查询上课时间和空教室"),
    "skills":("更新档案","完善成绩和目标"),
    "plan":("学业规划","按年级和目标安排学习"),
    "chat":("我的消息","查看通知和私信"),
}
STUDENT = (
    ("学剪辑，找队友拍短片","我想学视频剪辑，没有电脑，想找队友一起拍校园短片"),
    ("找资助，办申请","我想减轻生活费负担，帮我找资助，准备申请"),
    ("互练口语，约时间","我想找人互练英语口语，约个时间"),
    ("独自学剪辑，排四周","我是大二学生，没有电脑，想学剪辑，周末只有周六有空，不想组队，帮我安排接下来一个月的学习计划"),
)
STAFF = (
    ("把约课变成项目","根据视频剪辑的意向开班，之后发布一个校园短片项目"),
    ("检查通知，安排时间","检查一份通知有没有冲突，安排日程"),
    ("审核学生申请","我想审批申请"),
)
ADMIN = (STAFF[0],("分配资助预算","预算100万元，每人3000元，兼顾学业与困难"),("模拟线下试办","学生说接驳赶不上，想模拟试办"))
EXAMPLES = {"student":STUDENT,"admin":ADMIN,"counselor":STAFF}


def build(text,role):
    """Return separate matches instead of choosing the first hit in a sentence."""
    text=text.strip()[:500]
    from campus_language import constraints
    prefs=constraints(text)
    hint=understand(text)
    student,admin=role=="student",role=="admin"
    found=[]
    def has(pattern):
        return re.search(pattern,prefs["positive"],re.I)
    def add(*keys):
        found.extend(keys)
    if not student:
        if has("预算|资助方案|多少钱.*覆盖|万元") and admin:
            add("budget","policy","approve")
        if has("试办|无障碍|按时办完|赶不上|接驳|压力测试|排队变长|提前关窗") and admin:
            add("access","policy","approve")
        if has("资源|车次|增开|教室分配|座位") and admin:
            add("supply")
        if has("发布制度|制度发布|编译|新制度|上传制度") and admin:
            add("policy","approve")
        if has("审批|审核申请|学生申请|待批"):
            add("approve")
        if has("排班试验|排班实验|试排"):
            add("seats")
        elif has("意向|开课|开一堂|开班|培训|讲师|排班|筹办|约课"):
            add("class","review")
        if has("发布.*项目|出题|委托|招募|组队"):
            add("issue","team")
        elif has("项目|验收|交付"):
            add("team")
        if has("检查.*通知|通知体检|核对.*通知"):
            add("audit")
    else:
        # Keep pure policy questions in Q&A. Offer multiple actions for a goal.
        if has("申请进度|申请结果|查审批|查进度|查结果|申请状态|退回|补正"):
            add("result")
        elif has("帮我找资助|减轻|生活费|交不起|负担|家庭困难|经济困难|找补贴|找资助|找助学金|勤工助学") or (
            has("奖学金|助学金|补助|资助") and has("我想|帮我|我要|我能|能不能|申请一下|准备申请")):
            add("match","apply","result")
        elif has("帮我办|帮我申请|我要申请|我想申请"):
            add("apply","result")
        if has("想学|学会|约课|开班|能教我|零基础|从零|我想拍|入门|工作坊|培训|不会剪|没有电脑|学剪辑"):
            add("learn")
        if has("互练|互教|交换技能|互换|陪练|互助|我能教|愿意教|搭子|练口语"):
            add("peer")
        if has("接手|传承|上一届"):
            add("passon")
        if has("组队|队友|找项目|申请入队|参加项目|接项目|招募|搭档|参加比赛|拍.*短片|做.*作品|参加竞赛"):
            add("issue" if has("发起组队|组建|招募") else "team","deliver")
        elif has("作品集|我的作品"):
            add("deliver")
    if has("学期推演|学期规划|时间分配|实习还是|转专业和"):
        add("term","time")
    if has("活动报名|报名活动|参加活动"):
        add("activity")
    if has("约个时间|安排时间|排时间|约时间|日程|顺路|提醒我|记一下|日历|找空档|改约"):
        if "deliver" in found:
            found.insert(found.index("deliver"),"time")
        else:add("time")
    if not found:
        p=hint["route"]
        key=next((k for k,v in ACTIONS.items() if v==p and k not in ("class","seats","review","issue")),"ask")
        if has("消息|私信"):key="chat"
        elif has("学业规划"):key="plan"
        elif has("办理清单"):key="guide"
        elif has("课表|空教室"):key="timetable"
        elif has("查制度文件"):key="check"
        elif not student and key in ("peer","deliver"):key="team"
        if not student and key=="learn":key="class"
        add(key)
    if student:
        if prefs["solo"]:
            found=[k for k in found if k not in ("issue","team","peer","deliver")]
        if prefs["no_course"]:
            found=[k for k in found if k!="learn"]
        if prefs["no_apply"]:
            found=[k for k in found if k!="apply" and (k!="result" or "match" not in found)]
    topic=hint["topic"] if set(found)&{"learn","class","review","team","issue","peer"} else ""
    allowed=routes(sections(role),role)
    steps=list(dict.fromkeys(k for k in found if ACTIONS[k] in allowed)) or ["ask"]
    return dict(steps=steps,topic=topic,room=hint["room"],text=text)


def pin(h,plan):
    """Only save allowed action codes and a general course category. Never save user text."""
    with h.tx() as c:
        if plan is None:
            c.execute("DELETE FROM hub_journey WHERE user=?",(h.name,))
            return
        safe=build(plan["text"],h.role)
        safe.pop("text")
        c.execute("INSERT OR REPLACE INTO hub_journey VALUES(?,?)",(h.name,json.dumps(safe)))


def pinned(h):
    with h.rag._connect() as c:
        row=c.execute("SELECT spec FROM hub_journey WHERE user=?",(h.name,)).fetchone()
    if row:
        plan=json.loads(row[0])
        allowed=routes(sections(h.role),h.role)
        if all(ACTIONS.get(k) in allowed for k in plan["steps"]):
            topic=plan["topic"] if plan["topic"] in TOPICS else ""
            return dict(plan,text="",topic=topic)


def snapshot(h):
    """Use the existing role scoped read paths, with no cross-user accounting."""
    import rulelens_service as service
    service.init()
    student=h.role=="student"
    account="teacher" if h.role=="counselor" else h.role
    inbox=service.dispatch("inbox",{},account,h.name)
    return dict(wishes=h.wishes(),events=h.events(),projects=h.objects("project"),
                peers={u:p for u,p in h.peers().items() if p["visible"] or u==h.name} if student else {},
                exchange=h.objects("exchange") if student else [],plans=[] if student else h.plans(),
                inbox=inbox,catalog=service.dispatch("catalog",{},account,h.name))


def project_match(plan,data,name,today=None):
    topic=plan["topic"]
    today=today or date.today()
    profile=data["peers"].get(name)
    ranked=[]
    for p in data["projects"]:
        if topic and not re.search(TOPICS[topic]," ".join([p["title"],p["goal"],*p["skills"]]),re.I):
            continue
        active=name in p["team"] or name in p["invites"] or name in p["applications"] or name==p["owner"]
        if not active and (not p["open"] or p["due"]<today.isoformat() or not p["mask"]):
            continue
        overlap=match(p,{name:profile}) if profile else []
        skills,mask=overlap[0][1:] if overlap else ([],0)
        if name in p["team"]:
            mask=p["mask"]
            for person in p["team"].values():mask &= person["mask"]
            skills=p["team"][name].get("skills",[])
        rank=(not active,not bool(mask),-len(skills),p["due"],-p["id"])
        ranked.append((rank,dict(project=p,skills=skills,mask=mask)))
    return min(ranked,key=lambda x:x[0])[1] if ranked else None


def practice_slots(h,pick,now=None):
    """Suggest a personal rehearsal. Never create a group booking or infer attendance."""
    now=now or datetime.now()
    first=week(now.date())
    due=date.fromisoformat(pick["project"]["due"])
    if due<now.date() or not pick["mask"]:return []
    occupied=busy(h,now.date(),min(due,first+timedelta(days=20)))
    times=[]
    for w in range(3):
        for i in range(3):
            start,_=span(first+timedelta(weeks=w),i)
            end=start+timedelta(minutes=30)
            if (start>now and start.date()<=due and pick["mask"]&(1<<i)
                    and not collision(start,end,occupied,10)):
                times.append((start,end))
    return times[:3]


def cards(plan,data,name,role):
    """Give live context, not fake 'completed' flags for opening a page."""
    topic=plan["topic"]
    def relates(t):
        return not topic or topic in t or re.search(TOPICS[topic],t,re.I)
    wishes=[w for w in data["wishes"] if relates(w["topic"]) and
            (plan["room"]=="普通教室" or w["room"]==plan["room"])]
    events=[e for e in data["events"] if relates(e["title"])]
    projects=[p for p in data["projects"] if relates(" ".join([p["title"],p["goal"],*p["skills"]]))]
    student=role=="student"
    pending=[e for e in data["inbox"] if e.get("can_review")]
    mine=[e for e in data["inbox"] if e.get("latest")]
    available=[e for e in data["catalog"] if not e.get("due") or e["due"]>=date.today().isoformat()]
    active=[p for p in projects if p["open"] and p["due"]>=date.today().isoformat()]
    out=[]
    for key in plan["steps"]:
        title,desc=COPY[key]
        tag=""
        if key=="learn":
            if any(e["enrolled"] for e in events):
                tag,desc="已报名","查看场次、地点与上课时间"
            elif events:
                tag,desc=f"{len(events)} 个场次","选择时间，确认报名"
            elif wishes:
                tag,desc="已登记",wishes[0]["topic"]+" · 等待开班"
            elif topic:desc=topic+" · 登记空闲时间"
        if key=="class" and wishes:
            tag=f'{wishes[0]["n"]} 人有意向'
            desc=wishes[0]["topic"]+" · "+wishes[0]["room"]
        if key=="review":
            plans=[p for p in data["plans"] if relates(p["topic"])]
            if plans:tag=plans[0]["status"]
            if role!="admin":title,desc="跟进开班","查看管理员反馈与发布结果"
        if key=="team":
            own=[p for p in projects if name==p["owner"] or name in p["invites"] or name in p["applications"] or name in p["team"]]
            if not student:title,desc="跟进验收","查看组员分工与作品"
            tag=f"{len(active)} 项招募" if active else ""
            if own:
                p=own[0]
                tag=("我发起的" if name==p["owner"] else "已入队" if name in p["team"] else
                     "申请中" if name in p["applications"] else "收到邀请")
                desc=p["title"]
            elif active:desc=active[0]["title"]
            selected=project_match(plan,data,name)
            if selected:desc=selected["project"]["title"]
        if key=="issue" and student:title,desc="发起组队","邀请队友，分配任务"
        if key=="peer":
            confirm=sum(e["status"]=="待确认" and name not in e["agreed"] for e in data["exchange"])
            pairs=cycles({k:v for k,v in data["peers"].items() if v["visible"]},name)
            if pairs:tag=f"{len(pairs)} 种搭配"
            if confirm:tag=f"{confirm} 个邀请"
        if key=="deliver":
            work=[p["work"][name][-1] for p in projects if p["work"].get(name)]
            if work:tag=work[0]["status"]
        if key=="match" and available:tag=f"{len(available)} 项开放"
        if key=="result" and mine:
            tag=f'{len(mine)} 份申请'
            desc=f'最近 · {mine[0]["title"]}'
        if key=="approve":tag=f"{len(pending)} 份待审" if pending else "暂无待审"
        out.append(dict(key=key,title=title,desc=desc,tag=tag))
    return out
