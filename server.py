"""Local RuleLens web server. Demo identities only; not for public deployment."""
import json, sqlite3, secrets, os, hashlib, hmac, base64, traceback
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from datetime import datetime, timezone
from engine import *
ROOT=Path(__file__).parent
DB=ROOT/'rulelens.db'
DEMO='绩点不低于3.5。专业排名在前20%。无挂科记录。需提交成绩单和申请表。审批流程：辅导员→教务处。'
SESSIONS={}
def db():
    c=sqlite3.connect(DB,timeout=10);c.row_factory=sqlite3.Row;return c
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def init():
    with db() as c:
        c.executescript('CREATE TABLE IF NOT EXISTS policies(id INTEGER PRIMARY KEY, title TEXT, body TEXT, created TEXT); CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY, policy_id INTEGER, owner TEXT, profile TEXT, materials TEXT, stage INTEGER DEFAULT 0, status TEXT DEFAULT "pending", created TEXT); CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor TEXT, action TEXT, detail TEXT, created TEXT);')
def audit(c,actor,action,detail=''):
    c.execute('INSERT INTO audit(actor,action,detail,created) VALUES(?,?,?,?)',(actor,action,str(detail)[:300],now()))
def policy(c,id):
    r=c.execute('SELECT * FROM policies WHERE id=?',(int(id),)).fetchone()
    if not r:raise ValueError('应用不存在')
    return json.loads(r['body'])
def login(role,password):
    if role not in ('admin','teacher','student'):raise PermissionError('角色无效')
    expected=os.getenv('RULELENS_'+role.upper()+'_PASSWORD','demo-'+role)
    if not hmac.compare_digest(password,expected):raise PermissionError('密码错误')
    token=secrets.token_urlsafe(32);SESSIONS[token]=role;return token
class Handler(BaseHTTPRequestHandler):
    def reply(self,data,status=200):
        raw=json.dumps(data,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        if urlparse(self.path).path in ('/','/index.html'):
            raw=(ROOT/'static/index.html').read_bytes();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        else:self.reply({'error':'未找到'},404)
    def do_POST(self):
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size>15*1024*1024:raise ValueError('请求过大')
            d=json.loads(self.rfile.read(size) or b'{}'); action=urlparse(self.path).path.removeprefix('/api/')
            if action=='login':return self.reply({'token':login(d['role'],d['password']),'role':d['role']})
            role=SESSIONS.get(self.headers.get('X-Session',''))
            if not role:raise PermissionError('请登录')
            if action=='logout':SESSIONS.pop(self.headers.get('X-Session',''),None);return self.reply({'ok':True})
            if action in ('compile','extract','inspect','test','simulate','publish','diff','audit','repair','regression') and role!='admin':raise PermissionError('需要管理员权限')
            with db() as c:
                if action=='compile':
                    source=d['source'].strip();title=d.get('title','')
                    if not source or len(source)>50000:raise ValueError('制度正文须为1—50000字符')
                    p=compile_ai(source,title,{'base':os.getenv('RULELENS_BASE_URL','http://localhost:11434/v1'),'model':os.getenv('RULELENS_MODEL','qwen2.5:7b')}) if d.get('ai') else compile_local(source,title)
                    result={'policy':p,'issues':inspect(p)};audit(c,role,'compile',p['mode'])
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
                    p=validate(d['policy']);
                    if not d.get('confirm') or inspect(p):raise ValueError('必须人工确认且解决全部检测疑点后才能发布')
                    p['reviewed']=True;cur=c.execute('INSERT INTO policies(title,body,created) VALUES(?,?,?)',(p['title'],json.dumps(p,ensure_ascii=False),now()));result={'id':cur.lastrowid};audit(c,role,'publish',cur.lastrowid)
                elif action=='catalog':result=[{'id':r['id'],'title':r['title'],'policy':json.loads(r['body'])} for r in c.execute('SELECT * FROM policies ORDER BY id DESC')]
                elif action=='evaluate':result=evaluate(policy(c,d['id']),d['profile'])
                elif action=='submit':
                    if role!='student':raise PermissionError('仅学生可提交')
                    p=policy(c,d['id']); profile=d['profile']; materials=d.get('materials',[])
                    if evaluate(p,profile)['status']!='pass':raise ValueError('预审未通过或资料不足')
                    if not all(m in materials for m in p['materials']):raise ValueError('材料尚未齐全')
                    cur=c.execute('INSERT INTO applications(policy_id,owner,profile,materials,created) VALUES(?,?,?,?,?)',(int(d['id']),role,json.dumps(profile),json.dumps(materials,ensure_ascii=False),now()));result={'id':cur.lastrowid};audit(c,role,'submit',cur.lastrowid)
                elif action=='applications':
                    result=[dict(r) for r in c.execute('SELECT a.*,p.title,p.body FROM applications a JOIN policies p ON p.id=a.policy_id WHERE (? != "student" OR a.owner=?) ORDER BY a.id DESC',(role,role))]
                elif action=='approve':
                    if role not in ('teacher','admin'):raise PermissionError('无审核权限')
                    r=c.execute('SELECT * FROM applications WHERE id=?',(int(d['id']),)).fetchone()
                    if not r or r['status']!='pending':raise ValueError('申请不可操作')
                    p=policy(c,r['policy_id']); expected='teacher' if '辅导员' in p['steps'][r['stage']] or '教师' in p['steps'][r['stage']] else 'admin'
                    if role!=expected:raise PermissionError('当前审批节点不属于此角色')
                    stage=r['stage']+1; status='rejected' if not d.get('accept') else 'approved' if stage>=len(p['steps']) else 'pending'
                    c.execute('UPDATE applications SET stage=?,status=? WHERE id=? AND stage=? AND status="pending"',(stage,status,r['id'],r['stage']));result={'status':status};audit(c,role,'approve',r['id'])
                elif action=='audit':result=[dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 200')]
                else:raise ValueError('未知操作')
            self.reply(result)
        except PermissionError as e:self.reply({'error':str(e)},403)
        except Exception as e:self.reply({'error':str(e)[:300]},400)
if __name__=='__main__':
    init();port=int(os.getenv('RULELENS_PORT','8765'));print(f'RuleLens: http://127.0.0.1:{port}');ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
