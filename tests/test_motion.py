import unittest
from unittest.mock import patch
import campus_motion as motion
from campus_nav import sections, routes, search_rows, resolve


class MotionTests(unittest.TestCase):
    def test_track_escapes_and_counts(self):
        markup = motion.track_html(["提交", "<b>审核</b>", "复核"], 1, busy=True)
        self.assertIn('aria-valuenow="1"', markup)
        self.assertIn('&lt;b&gt;审核&lt;/b&gt;', markup)
        self.assertNotIn('<b>审核</b>', markup)
        self.assertEqual(markup.count('class="active"'), 1)
        self.assertNotIn("running", motion.track_html(["提交"],1,busy=True))
        self.assertEqual(motion.track_html([], 0), "")

    def test_returned_not_completed(self):
        for status, stage, completed, denied in [
                ("rejected", 1, 1, True), ("rejected", 2, 2, True),
                ("pending", 1, 2, False), ("approved", 2, 3, False)]:
            with self.subTest(status=status,stage=stage), patch.object(motion,"track") as track:
                motion.approval_track({"stage":stage,"status":status},["辅导员","学院"])
                self.assertEqual(track.call_args.args[1],completed)
                self.assertEqual(track.call_args.kwargs["stopped"],denied)

    def test_dock_only_includes_allowed_pages(self):
        with patch.object(motion, "_DOCK") as dock:
            motion.dock(sections("student"),"工作台","student",True)
            data = dock.call_args.kwargs["data"]
            self.assertEqual(data["links"],["行动台","问答与申请","约课与组队","学习与日程"])
            self.assertTrue(data["quiet"])
            self.assertNotIn("政策实验室",str(data))
            self.assertNotIn("系统管理",str(data))
            self.assertNotIn("内容审核",str(data))

    def test_role_routes_and_aliases(self):
        for role in ("admin","student","counselor"):
            groups = sections(role)
            pages = routes(groups,role)
            self.assertEqual("版本沙盘" in pages,role=="admin")
            self.assertEqual("我的成长档案" in pages,role=="student")
            self.assertEqual("文档管理" in pages, role=="admin")
            self.assertIn("业务目录",pages)
            self.assertIn("申请进度",pages)
            rows = search_rows(groups,role)
            self.assertEqual(len(rows),len({row[0] for row in rows}))
            self.assertEqual(resolve("校园服务","活动报名",role),"活动报名")
        self.assertEqual(resolve("政策实验室","","admin"),"版本沙盘")
        self.assertEqual(resolve("智行办事","申请进度","student"),"申请进度")

