"""RuleLens operations shared by the campus pages."""
import base64
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
from datetime import datetime, timezone
from campus_access import REASONS, check_plan, fingerprint
from campus_funding import check_fund, funds, save_fund, guard
from rulelens_engine import BOUNDS, FIELDS, valid_input, compile_ai, compile_local, diff, evaluate, extract, inspect, simulate, test_cases, validate
ROOT=Path(__file__).parent
DB=ROOT/'rulelens.db'
# 同一服务的不同浏览器会话可分别使用日常库与演示库。
session_db: ContextVar[Path | None] = ContextVar("rulelens_session_db", default=None)

@contextmanager
def using_database(path):
    token = session_db.set(path)
    try:
        yield
    finally:
        session_db.reset(token)

DEMO='绩点不低于3.5。专业排名在前20%。无挂科记录。需提交成绩单和申请表。审批流程：辅导员→教务处。'
def db(path=None):
    if path is None:
        path = session_db.get() or DB
    c=sqlite3.connect(path,timeout=10);c.row_factory=sqlite3.Row;return c
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def init(path=None):
    with closing(db(path)) as c, c:
        c.executescript('CREATE TABLE IF NOT EXISTS policies(id INTEGER PRIMARY KEY, title TEXT, body TEXT, created TEXT); CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY, policy_id INTEGER, owner TEXT, profile TEXT, materials TEXT, stage INTEGER DEFAULT 0, status TEXT DEFAULT "pending", created TEXT); CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor TEXT, action TEXT, detail TEXT, created TEXT);')
        c.execute("CREATE TABLE IF NOT EXISTS replacements(old_id INTEGER PRIMARY KEY, new_id INTEGER UNIQUE NOT NULL)")
        c.execute("""CREATE TABLE IF NOT EXISTS growth_history(
                   id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL,
                   body TEXT NOT NULL, created TEXT NOT NULL)""")
        c.execute("CREATE INDEX IF NOT EXISTS growth_user ON growth_history(owner,id)")
        c.execute("CREATE TABLE IF NOT EXISTS deadlines(policy_id INTEGER PRIMARY KEY, due TEXT NOT NULL)")
        c.execute('CREATE TABLE IF NOT EXISTS aid_funds(policy_id INTEGER PRIMARY KEY,budget INTEGER,unit INTEGER,"group" TEXT,priority TEXT)')
        c.execute("CREATE TABLE IF NOT EXISTS visit_plans(policy_id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        c.execute("""CREATE TABLE IF NOT EXISTS visit_feedback(
            policy_id INTEGER NOT NULL, owner TEXT NOT NULL, reason TEXT NOT NULL,
            PRIMARY KEY(policy_id,owner))""")
        c.execute("CREATE TABLE IF NOT EXISTS review_notes(application_id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        c.execute("""CREATE TABLE IF NOT EXISTS decisions(
            application_id INTEGER NOT NULL, stage INTEGER NOT NULL, actor TEXT NOT NULL,
            accepted INTEGER NOT NULL, note TEXT NOT NULL, created TEXT NOT NULL,
            PRIMARY KEY(application_id,stage))""")
        c.execute("CREATE TABLE IF NOT EXISTS corrections(original INTEGER PRIMARY KEY, revised INTEGER UNIQUE NOT NULL)")
        c.execute("CREATE INDEX IF NOT EXISTS by_applicant ON applications(owner,policy_id,id)")
        c.execute("CREATE INDEX IF NOT EXISTS by_status ON applications(status,id)")


def inbox(c, role, owner):
    """Only fetch the short labels needed for selection, never every application body."""
    if role not in ("student", "teacher", "admin"):
        raise PermissionError("无法查看申请")
    scope = "WHERE a.owner=?" if role == "student" else ""
    rows = c.execute(f"""SELECT a.id,a.owner,a.status,a.stage,a.policy_id,p.title,d.due,
        json_extract(p.body, '$.steps[' || a.stage || ']') AS step,
        r.new_id, old.original, new.revised, e.note AS reason,
        NOT EXISTS(SELECT 1 FROM applications b WHERE b.owner=a.owner
            AND b.policy_id=a.policy_id AND b.id>a.id) AS latest
        FROM applications a JOIN policies p ON p.id=a.policy_id
        LEFT JOIN deadlines d ON d.policy_id=a.policy_id
        LEFT JOIN replacements r ON r.old_id=a.policy_id
        LEFT JOIN corrections old ON old.revised=a.id
        LEFT JOIN corrections new ON new.original=a.id
        LEFT JOIN decisions e ON e.application_id=a.id AND e.stage=a.stage-1 AND e.accepted=0
        {scope} ORDER BY a.id DESC""", (owner,) if scope else ())
    today = datetime.now().date().isoformat()
    result = []
    for row in rows:
        item = dict(row)
        step = row["step"] or ""
        expected = "teacher" if "辅导员" in step or "教师" in step else "admin"
        item["can_review"] = row["status"] == "pending" and expected == role
        item["can_correct"] = bool(role == "student" and row["status"] == "rejected" and row["latest"]
            and not row["new_id"] and not row["revised"] and (not row["due"] or row["due"] >= today))
        result.append(item)
    return result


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
        if type(value) not in (int, float) or not valid_input(key,value):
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
            if d.get("ai") and p.get("mode")=="local" and not notice:
                notice="检测到分支或例外，已在本机拆解，未将正文发送给模型。"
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
            from policy_audit import verify_source
            if not verify_source(p,compile_local(p["source"],p["title"])):
                raise ValueError("规则、分支、材料或流程与原文不一致，请重新生成规则。")
            if not d.get('confirm') or inspect(p):raise ValueError('必须人工确认且解决全部检测疑点后才能发布')
            previous = d.get("previous_id")
            if previous is not None:
                policy(c, previous)
                if previous in funds(c):
                    raise ValueError("已发布的资助有独立预算与审批记录，请保留原期并以新名称发布下一期。")
                if c.execute("SELECT 1 FROM replacements WHERE old_id=?", (previous,)).fetchone():
                    raise ValueError("此版本已更新，请重新选择当前版本")
            p['reviewed']=True;cur=c.execute('INSERT INTO policies(title,body,created) VALUES(?,?,?)',(p['title'],json.dumps(p,ensure_ascii=False),now()));result={'id':cur.lastrowid};audit(c,owner,'publish',cur.lastrowid)
            if d.get("deadline"):
                due = datetime.strptime(d["deadline"], "%Y-%m-%d").date()
                if due < datetime.now().date():
                    raise ValueError("截止日期不能早于今天。")
                c.execute("INSERT INTO deadlines VALUES(?,?)", (cur.lastrowid, due.isoformat()))
            if d.get("fund") is not None:
                if not d.get("deadline") or d.get("confirm_fund") is not True or fingerprint(p)!=d.get("fund_source"):
                    raise ValueError("请核对资助金额、原文版本和截止日。")
                if c.execute("SELECT 1 FROM aid_funds f JOIN policies p ON p.id=f.policy_id WHERE p.title=?",(p["title"],)).fetchone():
                    raise ValueError("已有同名资助，请勿重复建立预算。新一期请在标题注明学期。")
                save_fund(c,cur.lastrowid,check_fund(d["fund"]))
                audit(c,owner,"fund_publish",cur.lastrowid)
            if d.get("visit") is not None:
                if not d.get("deadline") or not d.get("confirm_visit"):
                    raise ValueError("请明确截止日期，并单独确认线下安排。")
                if fingerprint(p)!=d.get("visit_source"):
                    raise ValueError("试办后制度已更改，请用最新版本再试办。")
                plan=check_plan(d["visit"])
                c.execute("INSERT INTO visit_plans VALUES(?,?)",(cur.lastrowid,json.dumps(plan,ensure_ascii=False)))
                audit(c,owner,"visit_publish",cur.lastrowid)
            if previous is not None:
                c.execute("INSERT INTO replacements VALUES (?, ?)", (previous, cur.lastrowid))
        elif action=='catalog':
            budgets=funds(c)
            result = [{"id": r["id"], "title": r["title"], "policy": json.loads(r["body"]), "due":r["due"],
                       **({"fund":budgets[r["id"]]} if r["id"] in budgets else {}),
                       **({"visit":json.loads(r["schedule"])} if r["schedule"] else {})}
                      for r in c.execute("""SELECT p.*,d.due,v.body AS schedule FROM policies p LEFT JOIN deadlines d
                      ON p.id=d.policy_id LEFT JOIN visit_plans v ON p.id=v.policy_id
                      WHERE p.id NOT IN (SELECT old_id FROM replacements) ORDER BY p.id DESC""")]
        elif action=="visit_feedback":
            if role!="student" or not owner:
                raise PermissionError("只能更新本人的反馈。")
            key=int(d["id"])
            reason=d.get("reason")
            c.execute("BEGIN IMMEDIATE")
            if reason=="":
                c.execute("DELETE FROM visit_feedback WHERE policy_id=? AND owner=?",(key,owner))
            else:
                if reason not in REASONS:
                    raise ValueError("请选择一种办理困难。")
                valid=c.execute("""SELECT 1 FROM visit_plans v JOIN deadlines d ON d.policy_id=v.policy_id
                    WHERE v.policy_id=? AND v.policy_id NOT IN (SELECT old_id FROM replacements)
                    AND d.due>=?""",(key,datetime.now().date().isoformat())).fetchone()
                if not valid:
                    raise ValueError("安排已变更或过期，请重新选择业务。")
                c.execute("INSERT OR REPLACE INTO visit_feedback VALUES(?,?,?)",(key,owner,reason))
            result=True
        elif action=="visit_counts":
            if role!="admin":
                raise PermissionError("仅管理员可以查看汇总。")
            result=[dict(row) for row in c.execute("""SELECT policy_id,reason,COUNT(*) AS n FROM visit_feedback
                    WHERE policy_id NOT IN (SELECT old_id FROM replacements)
                    GROUP BY policy_id,reason ORDER BY n DESC,policy_id DESC""")]
        elif action=="visit_mine":
            if role!="student" or not owner:
                raise PermissionError("仅本人可以查看反馈处理情况。")
            result=[dict(row) for row in c.execute("""WITH RECURSIVE versions(original,current,reason) AS (
                SELECT policy_id,policy_id,reason FROM visit_feedback WHERE owner=?
                UNION ALL SELECT original,r.new_id,reason FROM versions v JOIN replacements r ON r.old_id=v.current)
                SELECT original,current,reason,p.title FROM versions JOIN policies p ON p.id=current
                WHERE current NOT IN (SELECT old_id FROM replacements) ORDER BY original DESC""",(owner,))]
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
            original = d.get("original")
            if original is not None:
                last = c.execute("""SELECT id,status FROM applications
                    WHERE owner=? AND policy_id=? ORDER BY id DESC LIMIT 1""",
                    (owner, int(d["id"]))).fetchone()
                if not last or last["id"] != original or last["status"] != "rejected":
                    raise ValueError("只能补正本人该事项最近一次退回的申请。")
            p=policy(c,d['id'])
            from growth import material_agent, review_agent
            fields=list(dict.fromkeys(r["field"] for r in p["rules"]))
            profile={k:d["profile"].get(k) for k in fields}
            if any(v is not None and (type(v) not in (int,float) or not valid_input(k,v)) for k,v in profile.items()):
                raise ValueError("请核对申请数值、范围和单位。")
            guard(c,d["id"],owner)
            # Recompute against the current policy. Never trust checkboxes or a cached verdict.
            texts=d.get("proof_texts",{})
            if not isinstance(texts,dict) or any(not isinstance(t,str) or not t.strip() for t in texts.values()):
                raise ValueError("材料无法读取，请重新上传。")
            report=material_agent(p,texts)
            review=review_agent(p,profile,report)
            if review["missing"]:
                raise ValueError("材料尚未齐全，请上传并核对"+"、".join(review["missing"])+"。")
            if review["conflicts"]:
                raise ValueError("材料和表单数值不一致，请核对"+"、".join(review["conflicts"])+"。")
            if not review["ready"]:
                raise ValueError("预审未通过或资料不足。")
            materials=p["materials"]
            summary={"核对材料":materials,"已比较字段":[FIELDS[k] for k in fields if k in report["readings"]]}
            cur=c.execute('INSERT INTO applications(policy_id,owner,profile,materials,created) VALUES(?,?,?,?,?)',(int(d['id']),owner,json.dumps(profile),json.dumps(materials,ensure_ascii=False),now()));result={'id':cur.lastrowid};audit(c,owner,'submit',cur.lastrowid)
            c.execute("INSERT INTO review_notes VALUES(?,?)",
                      (result["id"],json.dumps(summary,ensure_ascii=False)))
            if original is not None:
                c.execute("INSERT INTO corrections VALUES(?,?)", (original, result["id"]))
        elif action == "pending_id":
            if role != "student":
                raise PermissionError("仅学生可查询本人的待审申请")
            row = c.execute("SELECT id FROM applications WHERE owner=? AND policy_id=? AND status='pending'",
                            (owner,int(d["id"]))).fetchone()
            return row["id"] if row else None
        elif action == "inbox":
            result = inbox(c, role, owner)
        elif action == "detail":
            if role not in ("student", "teacher", "admin"):
                raise PermissionError("无法查看申请")
            row = c.execute("""SELECT a.*,p.title,p.body,n.body AS review
                FROM applications a JOIN policies p ON p.id=a.policy_id
                LEFT JOIN review_notes n ON n.application_id=a.id
                WHERE a.id=? AND (? != 'student' OR a.owner=?)""",
                (int(d["id"]),role,owner)).fetchone()
            if not row:
                raise PermissionError("无法查看这份申请。")
            result = dict(row)
            result["history"] = [dict(r) for r in c.execute(
                "SELECT stage,accepted,note,created FROM decisions WHERE application_id=? ORDER BY stage", (row["id"],))]
        elif action=='applications':
            if role not in ("student", "teacher", "admin"):
                raise PermissionError("无法查看申请")
            result=[dict(r) for r in c.execute('SELECT a.*,p.title,p.body,n.body AS review FROM applications a JOIN policies p ON p.id=a.policy_id LEFT JOIN review_notes n ON n.application_id=a.id WHERE (? != "student" OR a.owner=?) ORDER BY a.id DESC',(role,owner))]
        elif action=='approve':
            if role not in ('teacher','admin'):raise PermissionError('无审核权限')
            c.execute("BEGIN IMMEDIATE")
            r=c.execute('SELECT * FROM applications WHERE id=?',(int(d['id']),)).fetchone()
            if not r or r['status']!='pending':raise ValueError('申请不可操作')
            if d.get("stage", r["stage"]) != r["stage"]:
                raise ValueError("审批节点已变化，请刷新。")
            p=policy(c,r['policy_id']); expected='teacher' if '辅导员' in p['steps'][r['stage']] or '教师' in p['steps'][r['stage']] else 'admin'
            if role!=expected:raise PermissionError('当前审批节点不属于此角色')
            note = str(d.get("note") or "").strip()
            if type(d.get("accept")) is not bool:
                raise ValueError("请选择审核结果。")
            if not d["accept"] and not note:
                raise ValueError("请写明退回原因，告诉学生具体要改什么。")
            if len(note) > 300:
                raise ValueError("审批意见请控制在 300 字以内。")
            stage=r['stage']+1; status='rejected' if not d.get('accept') else 'approved' if stage>=len(p['steps']) else 'pending'
            if status=="approved":
                guard(c,r["policy_id"],r["owner"])
            updated=c.execute('UPDATE applications SET stage=?,status=? WHERE id=? AND stage=? AND status="pending"',(stage,status,r['id'],r['stage']))
            if updated.rowcount != 1: raise ValueError('申请已由其他人处理，请刷新')
            c.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?)",
                      (r["id"],r["stage"],owner,int(d["accept"]),note,now()))
            result={'status':status};audit(c,owner,'approve',r['id'])
        elif action=='audit':result=[dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 200')]
        else:raise ValueError('未知操作')
    return result

