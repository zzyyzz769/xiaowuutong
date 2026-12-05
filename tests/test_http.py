import sys, unittest, tempfile, threading, urllib.request, urllib.error, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
class HTTPTests(unittest.TestCase):
 def test_full_workflow(self):
  with tempfile.TemporaryDirectory() as td:
   old=server.DB;server.DB=Path(td)/'test.db';server.init();s=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
   def call(a,d={},token='',status=200):
    req=urllib.request.Request(f'http://127.0.0.1:{s.server_port}/api/{a}',data=json.dumps(d).encode(),headers={'Content-Type':'application/json','X-Session':token})
    try:r=urllib.request.urlopen(req)
    except urllib.error.HTTPError as e:r=e
    with r:self.assertEqual(r.status,status);return json.load(r)
   try:
    a,b,c=[call('login',{'role':x,'password':'demo-'+x})['token'] for x in ('admin','student','teacher')]
    p=call('compile',{'source':server.DEMO,'title':'奖学金'},a)['policy'];call('compile',{'source':server.DEMO},b,403)
    bad=call('compile',{'source':server.DEMO+'绩点低于3.0。','title':'冲突'},a)['policy'];call('publish',{'policy':bad,'confirm':True},a,400)
    id=call('publish',{'policy':p,'confirm':True},a)['id'];profile={'gpa':3.5,'rank':20,'failed':0};self.assertEqual(call('evaluate',{'id':id,'profile':profile},b)['status'],'pass')
    call('submit',{'id':id,'profile':profile,'materials':[]},b,400)
    app=call('submit',{'id':id,'profile':profile,'materials':p['materials']},b)['id'];call('approve',{'id':app,'accept':True},a,403);call('approve',{'id':app,'accept':True},b,403)
    self.assertEqual(call('approve',{'id':app,'accept':True},c)['status'],'pending');self.assertEqual(call('approve',{'id':app,'accept':True},a)['status'],'approved');self.assertEqual(call('applications',{},b)[0]['status'],'approved');call('audit',{},b,403)
   finally:s.shutdown();s.server_close();t.join();server.DB=old
