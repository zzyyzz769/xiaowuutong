"""RuleLens operations shared by the campus pages."""
import base64
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone
from rulelens_engine import BOUNDS, compile_ai, compile_local, diff, evaluate, extract, inspect, simulate, test_cases, validate
ROOT=Path(__file__).parent
DB=ROOT/'rulelens.db'
DEMO='绩点不低于3.5。专业排名在前20%。无挂科记录。需提交成绩单和申请表。审批流程：辅导员→教务处。'
def db():
    c=sqlite3.connect(DB,timeout=10);c.row_factory=sqlite3.Row;return c
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def init():
    with closing(db()) as c, c:
        c.executescript('CREATE TABLE IF NOT EXISTS policies(id INTEGER PRIMARY KEY, title TEXT, body TEXT, created TEXT); CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY, policy_id INTEGER, owner TEXT, profile TEXT, materials TEXT, stage INTEGER DEFAULT 0, status TEXT DEFAULT "pending", created TEXT); CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor TEXT, action TEXT, detail TEXT, created TEXT);')
        c.execute("CREATE TABLE IF NOT EXISTS replacements(old_id INTEGER PRIMARY KEY, new_id INTEGER UNIQUE NOT NULL)")
        c.execute("""CREATE TABLE IF NOT EXISTS growth_history(
                   id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL,
                   body TEXT NOT NULL, created TEXT NOT NULL)""")
        c.execute("CREATE INDEX IF NOT EXISTS growth_user ON growth_history(owner,id)")
        c.execute("CREATE TABLE IF NOT EXISTS deadlines(policy_id INTEGER PRIMARY KEY, due TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS review_notes(application_id INTEGER PRIMARY KEY, body TEXT NOT NULL)")


def student_profile(connection, action, owner, data):
    if action == "growth_history":
        rows = connection.execute(
            "SELECT * FROM growth_history WHERE owner=? ORDER BY id DESC LIMIT 20", (owner,))
        return [dict(json.loads(r["body"]), revision=r["id"], created=r["created"]) for r in rows]
    connection.execute("BEGIN IMMEDIATE")
    current = connection.execute("SELECT max(id) FROM growth_history WHERE owner=?", (owner,)).fetchone()[0]
    if data.get("revision") != current:
        raise ValueError("档案已在其他窗口更新，请刷新后再保存。")
    if action == "growth_delete":
        connection.execute("DELETE FROM growth_history WHERE owner=?", (owner,))
        return
    if not data.get("consent"):
        raise ValueError("请确认授权保存档案并匹配机会。")
    values = {}
    for key, value in data["profile"].items():
        if key not in BOUNDS or value is None:
            continue
        lo, hi = BOUNDS[key]
        if type(value) not in (int, float) or not lo <= value <= hi:
            raise ValueError("请核对档案数值范围。")
        values[key] = value
    body = {"profile": values, "goals": data.get("goals", "")[:300],
            "experience": data.get("experience", "")[:600]}
    connection.execute("INSERT INTO growth_history(owner,body,created) VALUES(?,?,?)",
                       (owner, json.dumps(body, ensure_ascii=False), now()))
    connection.execute("""DELETE FROM growth_history WHERE owner=? AND id NOT IN
        (SELECT id FROM growth_history WHERE owner=? ORDER BY id DESC LIMIT 20)""", (owner, owner))
def audit(c,actor,action,detail=''):
    c.execute('INSERT INTO audit(actor,action,detail,created) VALUES(?,?,?,?)',(actor,action,str(detail)[:300],now()))
def policy(c,id):
    r=c.execute('SELECT * FROM policies WHERE id=?',(int(id),)).fetchone()
    if not r:raise ValueError('应用不存在')
    return json.loads(r['body'])
def policy_updates(connection, owner):
    rows = connection.execute(
        """SELECT a.*, p.title, p.body FROM applications a
           JOIN policies p ON p.id=a.policy_id
           WHERE a.owner=? AND EXISTS (SELECT 1 FROM replacements WHERE old_id=a.policy_id)""",
        (owner,),
    )
    updates = []
    for row in rows:
        latest = connection.execute(
            """WITH RECURSIVE versions(id) AS (
                SELECT ? UNION ALL SELECT r.new_id FROM replacements r JOIN versions v ON r.old_id=v.id
            ) SELECT max(id) FROM versions""", (row["policy_id"],)
        ).fetchone()[0]
        profile = json.loads(row["profile"])
        current = policy(connection, latest)
        updates.append({"application": row["id"], "title": current["title"],
                        "old": evaluate(json.loads(row["body"]), profile)["status"],
                        "new": evaluate(current, profile)["status"], "version": latest})
    return updates


def dispatch(action, d, role, owner):
    if action in ('compile','extract','inspect','test','simulate','publish','diff','audit','repair','regression') and role!='admin':raise PermissionError('需要管理员权限')
    with closing(db()) as c, c:
        if action in {"growth_history", "growth_save", "growth_delete"}:
            if role != "student":
                raise PermissionError("成长档案仅向学生本人开放")
            return student_profile(c, action, owner, d)
        if action=='compile':
            source=d['source'].strip();title=d.get('title','')
            if not source or len(source)>50000:raise ValueError('制度正文须为1—50000字符')
            notice = ""
            if d.get("ai"):
                try:
                    p = compile_ai(source, title, d.get("model_config") or {
                        "base": os.getenv("RULELENS_BASE_URL", "http://localhost:11434/v1"),
                        "model": os.getenv("RULELENS_MODEL", os.getenv("CAMPUS_LLM_MODEL", "qwen2.5:7b")),
                    })
                except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
                    p = compile_local(source, title)
                    code = getattr(exc, "code", None)
                    if code in (401, 403):
                        reason = "服务拒绝了凭据，请检查密钥和模型权限"
                    elif code == 404:
                        reason = "服务未找到接口或模型，请检查地址和模型名称"
                    elif isinstance(exc, OSError):
                        reason = "模型连接中断，请检查服务状态后重试"
                    else:
                        reason = "模型输出未通过规则或原文校验，请核对待解释条款"
                    notice = f"当前展示本地规则草案。{reason}。"
            else:
                p = compile_local(source, title)
            result = {"policy": p, "issues": inspect(p), "notice": notice}
            audit(c,owner,"compile",p["mode"])
        elif action=='extract':result={'source':extract(d['filename'],base64.b64decode(d['data'],validate=True))}
        elif action=='inspect':result=inspect(validate(d['policy']))
        elif action=='test':result=test_cases(validate(d['policy']))
        elif action=='simulate':result=simulate(validate(d['old']),validate(d['new']),d.get('n',1000))
        elif action=='diff':result=diff(validate(d['old']),validate(d['new']))
        elif action=='repair':
            p=validate(d['policy']); issues=inspect(p); result=[{'issue':i['type'],'evidence':i['evidence'],'suggestion':'请责任部门明确适用范围、阈值及优先级，修改正文后重新编译。' if i['type']=='规则不可满足' else '请明确审批顺序与负责部门，并补充原文依据。' if '流程' in i['type'] else '请将该条款拆成明确条件，说明例外及适用对象；不得自行猜测。','detail':i['detail']} for i in issues]
        elif action=='regression':
            a,b=validate(d['old']),validate(d['new']); result=[{**x,'new':evaluate(b,x['profile'])['status']} for x in test_cases(a)]
        elif action=='publish':
            c.execute("BEGIN IMMEDIATE")
            p=validate(d['policy']);
            if not d.get('confirm') or inspect(p):raise ValueError('必须人工确认且解决全部检测疑点后才能发布')
            previous = d.get("previous_id")
            if previous is not None:
                policy(c, previous)
                if c.execute("SELECT 1 FROM replacements WHERE old_id=?", (previous,)).fetchone():
                    raise ValueError("此版本已更新，请重新选择当前版本")
            p['reviewed']=True;cur=c.execute('INSERT INTO policies(title,body,created) VALUES(?,?,?)',(p['title'],json.dumps(p,ensure_ascii=False),now()));result={'id':cur.lastrowid};audit(c,owner,'publish',cur.lastrowid)
            if d.get("deadline"):
                due = datetime.strptime(d["deadline"], "%Y-%m-%d").date()
                if due < datetime.now().date():
                    raise ValueError("截止日期不能早于今天。")
                c.execute("INSERT INTO deadlines VALUES(?,?)", (cur.lastrowid, due.isoformat()))
            if previous is not None:
                c.execute("INSERT INTO replacements VALUES (?, ?)", (previous, cur.lastrowid))
        elif action=='catalog':
            result = [{"id": r["id"], "title": r["title"], "policy": json.loads(r["body"]), "due":r["due"]}
                      for r in c.execute("""SELECT p.*,d.due FROM policies p LEFT JOIN deadlines d
                      ON p.id=d.policy_id WHERE p.id NOT IN (SELECT old_id FROM replacements) ORDER BY p.id DESC""")]
        elif action == "updates":
            if role != "student":
                raise PermissionError("仅学生可查看自己的政策更新")
            result = policy_updates(c, owner)
        elif action=='evaluate':result=evaluate(policy(c,d['id']),d['profile'])
        elif action=='submit':
            if role!='student':raise PermissionError('仅学生可提交')
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM replacements WHERE old_id=?", (int(d["id"]),)).fetchone():
                raise ValueError("制度已更新，请重新选取当前业务后预审")
            due = c.execute("SELECT due FROM deadlines WHERE policy_id=?", (int(d["id"]),)).fetchone()
            if due and due[0] < datetime.now().date().isoformat():
                raise ValueError("该版本已截止，请查看最新通知。")
            if c.execute("SELECT 1 FROM applications WHERE policy_id=? AND owner=? AND status='pending'",
                         (int(d["id"]), owner)).fetchone():
                raise ValueError("你已有同一业务的待审批申请，请查看申请进度。")
            p=policy(c,d['id']); profile=d['profile']; materials=d.get('materials',[])
            if evaluate(p,profile)['status']!='pass':raise ValueError('预审未通过或资料不足')
            if not all(m in materials for m in p['materials']):raise ValueError('材料尚未齐全')
            cur=c.execute('INSERT INTO applications(policy_id,owner,profile,materials,created) VALUES(?,?,?,?,?)',(int(d['id']),owner,json.dumps(profile),json.dumps(materials,ensure_ascii=False),now()));result={'id':cur.lastrowid};audit(c,owner,'submit',cur.lastrowid)
            if d.get("review"):
                c.execute("INSERT INTO review_notes VALUES(?,?)",
                          (result["id"], json.dumps(d["review"], ensure_ascii=False)))
        elif action=='applications':
            result=[dict(r) for r in c.execute('SELECT a.*,p.title,p.body,n.body AS review FROM applications a JOIN policies p ON p.id=a.policy_id LEFT JOIN review_notes n ON n.application_id=a.id WHERE (? != "student" OR a.owner=?) ORDER BY a.id DESC',(role,owner))]
        elif action=='approve':
            if role not in ('teacher','admin'):raise PermissionError('无审核权限')
            r=c.execute('SELECT * FROM applications WHERE id=?',(int(d['id']),)).fetchone()
            if not r or r['status']!='pending':raise ValueError('申请不可操作')
            p=policy(c,r['policy_id']); expected='teacher' if '辅导员' in p['steps'][r['stage']] or '教师' in p['steps'][r['stage']] else 'admin'
            if role!=expected:raise PermissionError('当前审批节点不属于此角色')
            stage=r['stage']+1; status='rejected' if not d.get('accept') else 'approved' if stage>=len(p['steps']) else 'pending'
            updated=c.execute('UPDATE applications SET stage=?,status=? WHERE id=? AND stage=? AND status="pending"',(stage,status,r['id'],r['stage']))
            if updated.rowcount != 1: raise ValueError('申请已由其他人处理，请刷新')
            result={'status':status};audit(c,owner,'approve',r['id'])
        elif action=='audit':result=[dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 200')]
        else:raise ValueError('未知操作')
    return result

