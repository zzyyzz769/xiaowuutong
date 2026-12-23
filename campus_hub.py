"""校内协作。复用校务通的账号、事务、活动与站内信。"""
from __future__ import annotations
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import hashlib
import json
import re
import sqlite3
from urllib.parse import urlsplit

from workshop import solve, SLOTS, count

HOURS = ((2, 19), (4, 14), (5, 9))
TOPICS = {"视频剪辑": "剪辑|剪映|短片|拍视频|剪视频|调色|字幕|视频制作",
          "海报设计": "海报|平面设计|插画|排版", "英语口语": "口语|英语角|英语交流",
          "编程入门": "编程|代码|python|程序设计", "数据分析": "数据分析|excel|统计分析",
          "学术写作": "写作|论文|文献", "摄影": "摄影|拍照|相机"}
SKILLS = ["剪辑","字幕","策划","拍摄","设计","口语","写作","编程","数据分析","调研","答辩","测试"]
ROOMS = ["普通教室","电脑机房","手机实操","线上交流"]
SCHEMA = """
CREATE TABLE IF NOT EXISTS hub_journey(user TEXT PRIMARY KEY, spec TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hub_alerts(user TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hub_wish(
 user TEXT, topic TEXT, room TEXT, monday TEXT, mask INTEGER, created TEXT,
 PRIMARY KEY(user,topic,room,monday));
CREATE TABLE IF NOT EXISTS hub_plan(
 id INTEGER PRIMARY KEY, owner TEXT, topic TEXT, room TEXT, monday TEXT, detail TEXT, status TEXT,
 feedback TEXT DEFAULT '', created TEXT);
CREATE TABLE IF NOT EXISTS hub_meeting(
 activity INTEGER PRIMARY KEY, plan INTEGER, slot INTEGER, lecturer TEXT);
CREATE TABLE IF NOT EXISTS hub_peer(
 user TEXT PRIMARY KEY, info TEXT);
CREATE TABLE IF NOT EXISTS hub_object(
 id INTEGER PRIMARY KEY, kind TEXT, owner TEXT, info TEXT, updated TEXT);
CREATE INDEX IF NOT EXISTS hub_by_kind ON hub_object(kind,owner);
CREATE TABLE IF NOT EXISTS hub_agenda(
 id INTEGER PRIMARY KEY, user TEXT,title TEXT,start TEXT,finish TEXT,place TEXT,note TEXT,
 UNIQUE(user,title,start));
"""

def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def need(cond, msg):
    if not cond:
        raise ValueError(msg)


def clean(s, n=100):
    s = str(s or "").strip()
    need(0 < len(s) <= n, f"请填写完整，内容最长 {n} 字。")
    return s


def link(s):
    if s:
        u = urlsplit(s)
        need(u.scheme == "https" and u.hostname and not u.username, "请提供不含账号的 HTTPS 作品链接。")
        return clean(s, 800)
    return ""


def week(a=None):
    a = a or date.today()
    return a - timedelta(days=a.weekday())


def span(monday, i):
    day, hour = HOURS[i]
    t = datetime.combine(monday+timedelta(days=day), datetime.min.time()).replace(hour=hour)
    return t, t+timedelta(minutes=90)


def slots(mask):
    return "、".join(s for i,s in enumerate(SLOTS) if mask & (1<<i))


def understand(text):
    from campus_language import constraints
    prefs=constraints(text)
    text=prefs["positive"]
    topic = next((k for k,v in TOPICS.items() if re.search(v,text,re.I)), "")
    room = ("电脑机房" if re.search("机房|电脑|PC",text,re.I) else "手机实操" if "手机" in text
            else "线上交流" if "线上" in text else "普通教室")
    route = "教务问答"
    for p, pattern in [
        ("技能互助","我能教|我会教|我可以教|愿意教|互换|陪练|互助"),
        ("日程安排","通知|安排日程|顺路|冲突|提醒我|记一下|加到日历"),
        ("学期推演","实习还是|比较|学期规划|转专业和|怎么分配|怎么选|时间分配"),
        ("项目传承","接手|传承|上一届"), ("我的作品","作品集|能力护照|我的作品"),
        ("校园出题","找队友|缺队友|组队|找项目|参加项目|接项目|招募|找搭档|参加比赛"),
        ("我想学","想学|能教我|零基础|我想拍|入门|没有电脑|工作坊|培训|不会剪"),
        ("我的课表","我的课表|下节课"),("活动报名","参加活动|活动报名"),
        ("协同申办","帮我办|帮我申请|我要申请")]:
        if re.search(pattern,text):
            route = p
            break
    if room=="电脑机房" and prefs["own"]:
        room="普通教室"
    if (prefs["no_course"] and route=="我想学") or (prefs["solo"] and route in ("校园出题","技能互助")):
        route="教务问答"
    return {"topic":topic,"room":room,"route":route,
            "beginner":bool(re.search("没学过|从零|不会|新手|零基础",text))}


def match(project, people):
    """Score coverage of missing skills subject to a common slot, never a skill rating."""
    taken = set().union(*(m["skills"] for m in project["team"].values()))
    mask = project["mask"]
    for m in project["team"].values():
        mask &= m["mask"]
    missing = set(project["skills"])-taken
    choices = []
    for user, peer in people.items():
        shared = mask & peer["mask"]
        if shared and user not in project["team"]:
            adds = sorted(missing.intersection(peer["skills"]))
            choices.append((user, adds, shared))
    return sorted(choices,key=lambda x:(-len(x[1]),-x[2].bit_count(),x[0]))


def cycles(peers, user):
    """Anchor each directed 2/3-cycle at the viewer, report a shared weekly slot."""
    if user not in peers:
        return []
    root = peers[user]
    if not root["want"] or not root["teach"]:
        return []
    pairs = []
    for b, info in peers.items():
        if b == user or info["want"] != root["teach"] or not info["teach"]:
            continue
        mask = info["mask"] & root["mask"]
        if not mask:
            continue
        if info["teach"] == root["want"]:
            pairs.append(([user,b],mask))
        for c, third in peers.items():
            if (c not in (user,b) and third["want"] == info["teach"]
                and third["teach"] == root["want"] and mask & third["mask"]):
                pairs.append(([user,b,c],mask & third["mask"]))
    return pairs


def one(c, sql, args):
    row = c.execute(sql,args).fetchone()
    need(row is not None,"记录已更新，请刷新后再试。")
    return dict(row)


class Hub:
    def __init__(self, rag, user):
        self.rag, self.user = rag, user
        self.name, self.role = user["username"], rag._role(user)
        with rag._connect() as c:
            c.executescript(SCHEMA)
            self._verify(c)

    def _verify(self,c):
        if self.name != self.user["username"] or self.role != self.user["role"]:
            raise PermissionError("账号或身份已变更，请重新登录。")
        self.rag._check_account(c, self.user)

    @contextmanager
    def tx(self, *roles):
        if roles and self.role not in roles:
            raise PermissionError("此身份不能执行该操作。")
        with self.rag._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            self._verify(c)
            yield c

    def notify(self,c,users,title,body,page):
        c.executemany("INSERT INTO notifications(username,kind,title,content,link,created_at) VALUES(?,?,?,?,?,?)",
                      [(u,"校园协作",title[:120],body[:900],page,self.rag._now()) for u in set(users)])

    def add_student(self, username, password):
        self.rag.save_account(self.user, username, role="student", password=password)

    def wish(self,topic,room,monday,mask,consent):
        need(consent and 0 < mask <= 7,"请先确认自愿登记并选择能参加的时段。")
        need(monday.weekday()==0 and week() < monday <= week()+timedelta(weeks=8),"请选择未来八周之一。")
        need(room in ROOMS and len(clean(topic,32))>1,"请检查主题与设备。")
        with self.tx("student") as c:
            c.execute("INSERT OR REPLACE INTO hub_wish VALUES(?,?,?,?,?,?)",
                      (self.name,topic.strip(),room,monday.isoformat(),mask,self.rag._now()))

    def withdraw(self,topic,room,monday):
        with self.tx("student") as c:
            c.execute("DELETE FROM hub_wish WHERE user=? AND topic=? AND room=? AND monday=?",
                      (self.name,topic,room,monday))

    def wishes(self):
        with self.rag._connect() as c:
            if self.role=="student":
                return [dict(x) for x in c.execute("SELECT * FROM hub_wish WHERE user=? AND monday>=? ORDER BY monday",
                        (self.name,week().isoformat()))]
            return [dict(x) for x in c.execute("SELECT topic,room,monday,COUNT(*) AS n FROM hub_wish WHERE monday>? GROUP BY topic,room,monday ORDER BY monday,n DESC",
                                                (week().isoformat(),))]

    def events(self,topic=""):
        with self.rag._connect() as c:
            workshop_ids={r[0] for r in c.execute("SELECT activity FROM hub_meeting")}
        return [e for e in reversed(self.rag.get_activities(self.user))
                if (topic in e["title"] if topic else e["id"] in workshop_ids)
                and e["status"]=="published" and datetime.fromisoformat(e["starts_at"])>datetime.now()]

    @staticmethod
    def _cohort(c, selection):
        people = {}
        for topic in selection["topics"]:
            for u,m in c.execute("SELECT user,mask FROM hub_wish WHERE topic=? AND room=? AND monday=? ORDER BY user",
                                 (topic,selection["room"],selection["monday"])):
                people[u] = people.get(u,0) | m
        return people

    def sample(self,selection):
        with self.tx("admin","counselor") as c:
            return list(self._cohort(c,selection).values())

    def propose(self, selection, cap, minimum, allowed, required, lecturer, place, note, confirmed, preview):
        need(confirmed and 1 <= minimum <= cap <= 500 and 0 < allowed <= 7 and not required & ~allowed,
             "请核对开班人数、讲师、场地和时段。")
        monday = date.fromisoformat(selection["monday"])
        need(monday > week() and selection["topics"],"本期征集已结束。")
        with self.tx("admin","counselor") as c:
            people = self._cohort(c,selection)
            masks = list(people.values())
            need(sorted(masks)==sorted(preview),"意向已变化，请重新查看试算。")
            base, best = solve(masks,cap,True,minimum,allowed,required)
            need(best,"当前无法成班。")
            d = dict(selection,cap=cap,minimum=minimum,allowed=allowed,required=required,
                     lecturer=clean(lecturer,40),place=clean(place),note=clean(note,500),
                     seats=[[i,len(g)] for i,g in best], coverage=count(best), baseline=count(base), n=len(masks),
                     fingerprint=hashlib.sha256(dump(people).encode()).hexdigest())
            topic = clean(" / ".join(selection["topics"]),78)
            key = c.execute("INSERT INTO hub_plan(owner,topic,room,monday,detail,status,created) VALUES(?,?,?,?,?,'待审核',?)",
                (self.name,topic,d["room"],d["monday"],dump(d),self.rag._now())).lastrowid
            self.notify(c,[r[0] for r in c.execute("SELECT username FROM users WHERE role='admin'")],
                        "新开班方案待审核",topic,"我想学")
            return key

    def plans(self):
        with self.tx("admin","counselor") as c:
            return [{**dict(r),"detail":json.loads(r["detail"])} for r in c.execute(
                "SELECT * FROM hub_plan WHERE owner=? OR ?='admin' ORDER BY id DESC",(self.name,self.role))]

    def decide(self,key,approve,feedback):
        with self.tx("admin") as c:
            r = one(c,"SELECT * FROM hub_plan WHERE id=? AND status='待审核'",(key,))
            d = json.loads(r["detail"])
            if approve:
                people = self._cohort(c,d)
                need(hashlib.sha256(dump(people).encode()).hexdigest()==d["fingerprint"],
                     "征集结果已变化，请退回并重新排班。")
                for slot,n in d["seats"]:
                    start,end = span(date.fromisoformat(r["monday"]),slot)
                    need(start>datetime.now(),"场次已过期，请退回。")
                    clash = c.execute("""SELECT 1 FROM activities a LEFT JOIN hub_meeting h ON a.id=h.activity
                         WHERE a.status='published' AND datetime(a.starts_at)<datetime(?) AND datetime(a.ends_at)>datetime(?)
                         AND (a.location=? OR h.lecturer=? OR (h.slot=? AND h.plan IN
                         (SELECT id FROM hub_plan WHERE room=? AND topic=? AND monday=?)))""",
                         (end.isoformat(),start.isoformat(),d["place"],d["lecturer"],slot,r["room"],r["topic"],r["monday"])).fetchone()
                    need(not clash,"场地、讲师或同一主题已占用。请退回重新选择。")
                    title = r["topic"]+" · "+SLOTS[slot]
                    aid = c.execute("""INSERT INTO activities(title,description,location,starts_at,ends_at,capacity,created_by,created_at)
                            VALUES(?,?,?,?,?,?,?,?)""",
                        (title, f'{r["room"]} · {d["lecturer"]}。{d["note"]}。同一方案限报一场，意向不占座。',
                        d["place"],start.isoformat(),end.isoformat(),d["cap"],self.name,self.rag._now())).lastrowid
                    c.execute("INSERT INTO hub_meeting VALUES(?,?,?,?)",(aid,key,slot,d["lecturer"]))
                opened = sum(1<<s for s,n in d["seats"])
                for u,m in people.items():
                    msg = ("可选 "+slots(m & opened)+"，请自行确认报名，名额以报名结果为准。" if m & opened
                           else "这次没有符合你时间的场次，可以登记下一周。")
                    self.notify(c,[u],r["topic"]+" 已开班",msg,"我想学")
            status = "已发布" if approve else "已退回"
            c.execute("UPDATE hub_plan SET status=?, feedback=? WHERE id=?",(status,clean(feedback,300),key))
            self.notify(c,[r["owner"]],"开班方案"+status,feedback,"我想学")

    def calendar(self):
        with self.rag._connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM hub_agenda WHERE user=? ORDER BY start",(self.name,))]

    def book(self,title,start,finish,place,note,key=None):
        need(start<finish and start.date()==finish.date(),"请填写同一天的有效起止时间。")
        with self.tx() as c:
            args = (clean(title),start.isoformat(),finish.isoformat(),place[:120],note[:800],self.name)
            from campus_plans import require_free
            require_free(c,self.rag,self.name,start,finish,key)
            if key is not None:
                need(c.execute("UPDATE hub_agenda SET title=?,start=?,finish=?,place=?,note=? WHERE user=? AND id=?",
                               (*args,key)).rowcount,"日程已变更。")
            else:
                c.execute("INSERT INTO hub_agenda(title,start,finish,place,note,user) VALUES(?,?,?,?,?,?)",args)

    def remove_event(self,key):
        with self.tx() as c:
            c.execute("DELETE FROM hub_agenda WHERE id=? AND user=?",(key,self.name))

    def book_route(self,blocks,*,visit_id=None):
        need(2<=len(blocks)<=6,"请核对办理步骤。")
        with self.tx() as c:
            note="多站办事"
            if visit_id is not None:
                note=f"线下办理 · 制度 #{int(visit_id)}"
                need(not c.execute("SELECT 1 FROM hub_agenda WHERE user=? AND note=?",
                     (self.name,note)).fetchone(),"这份安排已有日程，请先到日程安排核对。")
            previous=None
            for a,b,title,place in blocks:
                need(a<b and (not previous or a>=previous),"步骤的时间顺序发生冲突。")
                from campus_plans import require_free
                require_free(c,self.rag,self.name,a,b)
                c.execute("INSERT INTO hub_agenda(user,title,start,finish,place,note) VALUES(?,?,?,?,?,?)",
                         (self.name,clean(title),a.isoformat(),b.isoformat(),clean(place),note))
                previous=b

    def profile(self, skills, mask, teach="", want="", visible=False):
        need(set(skills)<=set(SKILLS) and 0<mask<=7,"请选择技能和能参加的时段。")
        need((not teach and not want) or (teach in skills and want in SKILLS and teach!=want),
             "互助时请选一项能教的技能和另一项想学的技能。")
        with self.tx("student") as c:
            c.execute("INSERT OR REPLACE INTO hub_peer VALUES(?,?)",
                      (self.name,dump(dict(skills=skills,mask=mask,teach=teach,want=want,visible=bool(visible)))))

    def peers(self,c=None):
        if c is None:
            with self.rag._connect() as db:
                return self.peers(db)
        result = {}
        for u,raw in c.execute("SELECT * FROM hub_peer"):
            info = json.loads(raw)
            if u==self.name or info["visible"]:
                result[u]=info
        return result

    def _insert(self,c,kind,info):
        return c.execute("INSERT INTO hub_object(kind,owner,info,updated) VALUES(?,?,?,?)",
                         (kind,self.name,dump(info),self.rag._now())).lastrowid

    @staticmethod
    def _fetch(c,key,kind):
        row = one(c,"SELECT * FROM hub_object WHERE id=? AND kind=?",(key,kind))
        return row["owner"],json.loads(row["info"])

    def _save(self,c,key,info):
        c.execute("UPDATE hub_object SET info=?,updated=? WHERE id=?",(dump(info),self.rag._now(),key))

    def objects(self,kind):
        """Do not send private submissions, applicants, exchange logs or drafts to bystanders."""
        result = []
        with self.rag._connect() as c:
            for r in c.execute("SELECT * FROM hub_object WHERE kind=? ORDER BY id DESC",(kind,)):
                d = json.loads(r["info"])
                if kind=="project":
                    if self.name!=r["owner"]:
                        for k in ("applications","team","invites","work"):
                            if k=="team" and self.name in d["team"]:
                                continue
                            d[k]={self.name:d[k][self.name]} if self.name in d[k] else {}
                elif kind=="exchange":
                    if self.name not in d["people"]:
                        continue
                elif kind=="legacy":
                    if self.name!=r["owner"]:
                        d["requests"] = {u:s for u,s in d["requests"].items() if u==self.name}
                elif self.name!=r["owner"]:
                    continue
                result.append(dict(d,id=r["id"],owner=r["owner"],updated=r["updated"]))
        return result

    def create_project(self,title,goal,skills,mask,due,limit,tasks,trial,contact,contest=False):
        need(date.fromisoformat(due)>=date.today() and 1<=limit<=60 and 0<mask<=7,"请核对日期、时段和人数。")
        need(skills and set(skills)<=set(SKILLS) and tasks,"请选择需要的技能并列出验收项。")
        with self.tx(*(("student",) if contest else ("admin","counselor"))) as c:
            kind = "同学组队" if contest else "校园委托"
            obj = dict(title=clean(title,60),goal=clean(goal,800),skills=skills,mask=mask,due=due,limit=limit,
                       tasks=[clean(t,150) for t in tasks][:12],trial=clean(trial,300),contact=clean(contact),
                       kind=kind,applications={},invites={},team={},work={},open=True)
            if contest:
                me = self.peers(c).get(self.name)
                need(me and me["mask"]&mask and limit>=2,"先保存个人技能和共同空闲时段，队伍至少两人。")
                obj["team"][self.name] = dict(skills=me["skills"],mask=me["mask"],duty="组织协调")
            return self._insert(c,"project",obj)

    def invite(self,key,other):
        with self.tx() as c:
            owner,d = self._fetch(c,key,"project")
            need(owner==self.name and d["open"] and d["due"]>=date.today().isoformat() and len(d["team"])<d["limit"],"当前无法邀请。")
            choices = match(d,self.peers(c))
            need(other!=owner and other in [u for u,_,_ in choices] and other not in d["invites"] and other not in d["applications"],
                 "该同学已收到邀请、已申请或不再匹配。")
            d["invites"][other] = True
            self._save(c,key,d)
            self.notify(c,[other],"收到项目邀请",d["title"]+" · 查看验收条件后再决定是否报名。","校园出题")

    def apply(self,key,duty,sample,skills,mask):
        need(0<mask<=7 and set(skills)<=set(SKILLS),"请核对技能和空闲时间。")
        with self.tx("student") as c:
            owner,d = self._fetch(c,key,"project")
            need(owner!=self.name and d["open"] and d["due"]>=date.today().isoformat() and len(d["team"])<d["limit"],"招募已结束或不能申请自己的项目。")
            need(self.name not in d["team"] and mask & d["mask"],"请检查是否已加入或没有共同时间。")
            d["applications"][self.name] = dict(duty=clean(duty,150),sample=sample.strip()[:800],skills=skills,mask=mask)
            d["invites"].pop(self.name,None)
            self._save(c,key,d)
            self.notify(c,[owner],"有同学申请加入",d["title"],"校园出题")

    def retract(self,key):
        with self.tx("student") as c:
            owner,d=self._fetch(c,key,"project")
            d["invites"].pop(self.name,None)
            d["applications"].pop(self.name,None)
            self._save(c,key,d)

    def admit(self,key,who,yes):
        with self.tx() as c:
            owner,d = self._fetch(c,key,"project")
            need(owner==self.name and who in d["applications"],"申请已变更或无权处理。")
            candidate = d["applications"].pop(who)
            if yes:
                mask = candidate["mask"] & d["mask"]
                for member in d["team"].values():
                    mask &= member["mask"]
                need(mask and len(d["team"])<d["limit"] and d["open"] and d["due"]>=date.today().isoformat(),
                     "全员没有共同时间、招募已结束或已满员。")
                candidate.pop("sample")
                d["team"][who] = candidate
            self._save(c,key,d)
            self.notify(c,[who],"已加入项目" if yes else "本次未入组",d["title"],"校园出题")

    def recruiting(self,key,value):
        with self.tx() as c:
            owner,d=self._fetch(c,key,"project")
            need(owner==self.name,"仅发起人可调整招募。")
            d["open"]=bool(value)
            self._save(c,key,d)

    def submit(self,key,contribution,url,body,checked):
        with self.tx("student") as c:
            owner,d = self._fetch(c,key,"project")
            need(self.name in d["team"] and set(checked)==set(d["tasks"]),"请先加入并逐条自检。")
            need(body.strip() or url,"请填写交付内容或作品链接。")
            versions=d["work"].setdefault(self.name,[])
            need(not versions or versions[-1]["status"]=="请修改","当前版本已送审或通过。")
            status = "待验收" if d["kind"]=="校园委托" else "本人提交"
            versions.append(dict(version=len(versions)+1,contribution=clean(contribution,500),body=body[:2500],
                            url=link(url),submitted=self.rag._now(),status=status,feedback=""))
            self._save(c,key,d)
            if status=="待验收":
                self.notify(c,[owner],"作品等待验收",d["title"],"校园出题")

    def review(self,key,who,version,yes,feedback,adopted=False,authorized=False):
        with self.tx("admin","counselor") as c:
            owner,d = self._fetch(c,key,"project")
            need(self.name==owner and who in d["work"],"仅委托方可验收。")
            v = d["work"][who][-1]
            need(v["version"]==version and v["status"]=="待验收","这个版本已经处理。")
            v.update(status="已验收" if yes else "请修改",feedback=clean(feedback,600),
                     adopted=bool(yes and adopted),authorized=bool(yes and authorized),
                     reviewed=self.rag._now(),reviewer=self.name)
            self._save(c,key,d)
            self.notify(c,[who],v["status"]+" · "+d["title"],v["feedback"],"我的作品" if yes else "校园出题")

    def record(self,title,skills,body,url):
        need(set(skills)<=set(SKILLS),"请重新选择技能。")
        with self.tx("student") as c:
            self._insert(c,"record",dict(title=clean(title),skills=skills,contribution=clean(body,700),
                                         url=link(url),submitted=self.rag._now(),status="本人填写"))

    def save_term(self,free,plans):
        need(0<=free<=60 and 1<=len(plans)<=3,"请检查可用时间和所选方向。")
        with self.tx() as c:
            c.execute("DELETE FROM hub_object WHERE kind='term' AND owner=?",(self.name,))
            self._insert(c,"term",dict(free=free,plans=plans))

    def portfolio(self):
        items = self.objects("record")
        for d in self.objects("project"):
            for v in d["work"].get(self.name,[]):
                items.append(dict(v,title=d["title"],project=d["id"],duty=d["team"][self.name]["duty"],
                                  skills=d["team"][self.name]["skills"]))
        return sorted(items,key=lambda r:r["submitted"],reverse=True)

    def handover(self,key,setup,todo,url,consent):
        with self.tx("student") as c:
            owner,d = self._fetch(c,key,"project")
            versions = d["work"].get(self.name)
            need(consent and versions and versions[-1].get("authorized") and versions[-1]["status"]=="已验收",
                 "需要本人确认和委托方授权的已验收作品。")
            need(not any(json.loads(r[0])["project"]==key for r in c.execute(
                "SELECT info FROM hub_object WHERE kind='legacy' AND owner=?",(self.name,))),"已经发布过此作品。")
            return self._insert(c,"legacy",dict(project=key,title=d["title"],setup=clean(setup,800),todo=clean(todo,600),
                            url=link(url),requests={},successor="",progress="",closed=False))

    def successor(self,key,action,detail=""):
        with self.tx("student") as c:
            owner,d=self._fetch(c,key,"legacy")
            recipient=owner
            if action=="申请":
                need(not d["successor"] and owner!=self.name,"暂不能接手。")
                d["requests"][self.name]=clean(detail,400)
            elif action=="同意":
                need(owner==self.name and detail in d["requests"] and not d["successor"],"不能确认此申请。")
                d["successor"]=recipient=detail
            elif action=="更新":
                need(self.name==d["successor"] and not d["closed"],"仅接手人可填进度。")
                d["progress"]=clean(detail,500)
            else:
                need(action=="完成" and self.name==owner and d["progress"] and not d["closed"],"请等待接手人提交进度。")
                d["closed"]=True
                recipient=d["successor"]
            self._save(c,key,d)
            self.notify(c,[recipient],"项目传承 · "+action,d["title"],"项目传承")

    def exchange(self,people,slot,monday):
        with self.tx("student") as c:
            peers={u:v for u,v in self.peers(c).items() if v["visible"]}
            need(0<=slot<3 and monday==week(monday) and span(monday,slot)[0]>datetime.now(),"请选择未来时段。")
            need(any(p==people and mask & (1<<slot) for p,mask in cycles(peers,self.name)),"技能或时间已变更，请重新匹配。")
            from campus_plans import require_free
            instant=span(monday,slot)[0]
            require_free(c,self.rag,self.name,instant,instant+timedelta(hours=1))
            start=instant.isoformat()
            for row in c.execute("SELECT info FROM hub_object WHERE kind='exchange'"):
                d=json.loads(row[0])
                need(d["start"]!=start or d["status"]=="已取消" or not set(people).intersection(d["people"]),
                     "这个时段有成员已收到其他互助约定，请另选时间。")
            key=self._insert(c,"exchange",dict(people=people,start=start,status="待确认",agreed=[self.name],
                             teaches=[peers[u]["teach"] for u in people],done=[]))
            self.notify(c,people[1:],"收到技能互助邀请",start,"技能互助")
            return key

    def confirm(self,key,action):
        with self.tx("student") as c:
            owner,d=self._fetch(c,key,"exchange")
            need(self.name in d["people"] and d["status"] not in ("已完成","已取消"),"本次约定不可更改。")
            start=datetime.fromisoformat(d["start"])
            if action=="取消":
                d["status"]="已取消"
            elif action=="确认":
                need(self.name not in d["agreed"] and start>datetime.now(),"已经确认或时间已过。")
                d["agreed"].append(self.name)
                if set(d["agreed"])==set(d["people"]):
                    from campus_plans import require_free
                    for who in d["people"]:
                        require_free(c,self.rag,who,start,start+timedelta(hours=1),private=who!=self.name)
                    d["status"]="已约定"
            elif action=="完成":
                need(d["status"]=="已约定" and self.name not in d["done"] and start+timedelta(hours=1)<=datetime.now(),
                     "请在约定结束后确认。")
                d["done"].append(self.name)
                if set(d["done"])==set(d["people"]):
                    d["status"]="已完成"
            else:
                raise ValueError("无效操作。")
            self._save(c,key,d)
            self.notify(c,d["people"],"技能互助 · "+d["status"],d["start"],"技能互助")

