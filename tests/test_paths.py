from unittest import TestCase
from policy_paths import EXAMPLE
from rulelens_engine import compile_local, inspect, evaluate
from growth import extract_fields


class BranchTests(TestCase):
    def test_veto(self):
        p=compile_local(EXAMPLE,"测试")
        self.assertFalse(inspect(p))
        for rank in (0,30,30.01,50,50.01,100):
            for hardship in (0,1):
                for prize in (0,1):
                    for penalty in (0,1):
                        data=dict(rank=rank,hardship=hardship,prize=prize,penalty=penalty)
                        ok=not penalty and (rank<=30 or (rank<=50 and hardship) or prize)
                        self.assertEqual(evaluate(p,data)["status"],"pass" if ok else "fail")
        self.assertEqual(evaluate(p,dict(rank=5))["status"],"unknown")
        self.assertEqual(evaluate(p,dict(penalty=1))["status"],"fail")
        self.assertEqual(evaluate(p,dict(rank=5,penalty=0))["status"],"pass")
        self.assertEqual(evaluate(p,dict(hardship=.5,rank=40,penalty=0,prize=0))["status"],"unknown")

    def test_nested(self):
        p=compile_local("（绩点不低于3.2且学分至少30）或专业排名前10%。无处分记录。审批流程：学院。","新规")
        self.assertFalse(inspect(p))
        self.assertEqual(evaluate(p,dict(rank=8,penalty=0))["status"],"pass")
        self.assertEqual(evaluate(p,dict(gpa=3.2,credits=29,rank=11,penalty=0))["status"],"fail")
        self.assertTrue(inspect(compile_local("绩点至少3.5。"+EXAMPLE,"例外范围不明")))
        self.assertTrue(inspect(compile_local("绩点至少3或面试合格。审批流程：学院。","面试")))
        self.assertTrue(inspect(compile_local("专业排名前30%。家庭经济困难学生放宽至前10%。审批流程：学院。","反向放宽")))

    def test_student(self):
        self.assertEqual(extract_fields("我大二，家庭经济困难，无处分记录，专业排名前36%"),
                         dict(grade={2},hardship={1},penalty={0},rank={36}))

