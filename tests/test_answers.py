import unittest

from campus_answers import focus_evidence, summarize, valid_summary


class AnswerTests(unittest.TestCase):
    def test_cross_page_condition_has_its_own_citation(self):
        question = "怎么申请优秀学生"
        continuation = "（七）学习成绩与德育成绩均达到前32%。"
        text = continuation + "第五条优秀学生干部评选条件：学习成绩达到前50%，德育成绩达到前40%。"
        source = {"id": 2, "content": text, "continued_conditions": continuation}
        self.assertNotIn("50%", focus_evidence(question, text, continuation))
        answer = summarize(question, [source])
        self.assertIn("32%", answer)
        self.assertIn("[资料2]", answer)
        self.assertNotIn("50%", answer)

    def test_copied_or_unsupported_claims_are_rejected(self):
        sources = [{"id": 1, "content": "学生本人应在考试开始之前向所在学院提交缓考申请。"}]
        for bad in ("先交申请表和成绩单。[资料1]", "需在3天内完成申请。[资料1]",
                    "请先在考试前办妥申请。[资料9]", sources[0]["content"] + "[资料1]"):
            self.assertFalse(valid_summary(bad, sources))
        self.assertTrue(valid_summary("开考前，请向你的学院申请缓考。[资料1]", sources))

    def test_no_old_or_waived_requirements(self):
        sources = [{"id": 1, "content": "需提交成绩单。", "is_current": False},
                   {"id": 2, "content": "无需提交个人事迹报告。应提交学籍证明。"}]
        answer = summarize("申报需要什么材料", sources)
        self.assertIn("学籍证明", answer)
        self.assertNotIn("成绩单", answer)
        self.assertNotIn("个人事迹报告", answer)

    def test_deadline_followup_does_not_repeat_the_process(self):
        sources = [{"id": 1, "content": "优秀学生评选条件：学校每学年组织评选一次。"}]
        answer = summarize("怎么申请优秀学生；追问：最晚几号？", sources)
        self.assertIn("具体日期", answer)
        self.assertNotIn("准备材料", answer)
