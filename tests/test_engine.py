import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rulelens_engine import *
S='绩点不低于3.5。专业排名在前20%。无挂科记录。需提交成绩单和申请表。审批流程：辅导员→教务处。'
class EngineTests(unittest.TestCase):
 def setUp(self):self.p=validate(compile_local(S,'奖学金'))
 def test_boundary(self):self.assertEqual(evaluate(self.p,{'gpa':3.5,'rank':20,'failed':0})['status'],'pass')
 def test_fail(self):self.assertEqual(evaluate(self.p,{'gpa':3.49,'rank':20,'failed':0})['status'],'fail')
 def test_missing(self):self.assertEqual(evaluate(self.p,{'gpa':3.5,'failed':0})['status'],'unknown')
 def test_conflict(self):self.assertTrue(any(x['type']=='规则不可满足' for x in inspect(compile_local(S+'绩点低于3.0。','冲突'))))
 def test_clean(self):self.assertEqual(inspect(self.p),[])
 def test_exception(self):self.assertTrue(compile_local(S+'特殊情况除外。','例外')['unresolved'])
 def test_evidence(self):
  self.p['rules'][0]['evidence']='编造';self.assertRaises(ValueError,validate,self.p)
 def test_sim(self):
  b=compile_local(S.replace('20%','30%'),'新版');r=simulate(self.p,b,500);self.assertGreaterEqual(r['new'],r['old']);self.assertEqual(r['lost'],0);self.assertEqual(r['new']-r['old'],r['gained'])
 def test_tests(self):self.assertTrue(any(x['result']=='unknown' for x in test_cases(self.p)))
 def test_diff(self):self.assertEqual(len(diff(self.p,compile_local(S.replace('20%','30%'),'新版'))['added']),1)
 def test_extract(self):self.assertEqual(extract('a.txt','测试'.encode()),'测试')
if __name__=='__main__':unittest.main()
