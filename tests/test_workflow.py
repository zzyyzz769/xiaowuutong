import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import rulelens_service as service


class WorkflowTests(unittest.TestCase):
    def test_publish_apply_and_approve_using_campus_accounts(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(service, "DB", Path(directory) / "rules.db"):
                service.init()
                call = service.dispatch
                with self.assertRaises(PermissionError):
                    call("compile", {"source": service.DEMO}, "student", "alice")
                bad = call("compile", {"source": service.DEMO + "\u7ee9\u70b9\u4f4e\u4e8e3.0\u3002"},
                           "admin", "manager")["policy"]
                with self.assertRaises(ValueError):
                    call("publish", {"policy": bad, "confirm": True}, "admin", "manager")
                policy = call("compile", {"source": service.DEMO}, "admin", "manager")["policy"]
                policy_id = call("publish", {"policy": policy, "confirm": True}, "admin", "manager")["id"]
                profile = {"gpa": 3.7, "rank": 15, "failed": 0}
                data = {"id": policy_id, "profile": profile, "proof_texts":{"a":"成绩单\n绩点3.7","b":"申请表\n校内模拟"}}
                self.assertEqual(call("evaluate", data, "student", "alice")["status"], "pass")
                app = {"id": call("submit", data, "student", "alice")["id"], "accept": True}
                self.assertEqual(call("applications", {}, "student", "bob"), [])
                with self.assertRaises(PermissionError):
                    call("approve", app, "admin", "manager")
                self.assertEqual(call("approve", app, "teacher", "advisor")["status"], "pending")
                self.assertEqual(call("approve", app, "admin", "manager")["status"], "approved")
                self.assertEqual(call("applications", {}, "student", "alice")[0]["status"], "approved")
                self.assertEqual(call("audit", {}, "admin", "manager")[0]["actor"], "manager")
                revised = call("compile", {"source": service.DEMO.replace("3.5", "3.9")}, "admin", "manager")["policy"]
                updated = call("publish", {"policy": revised, "confirm": True, "previous_id": policy_id},
                               "admin", "manager")["id"]
                self.assertEqual([row["id"] for row in call("catalog", {}, "student", "alice")], [updated])
                self.assertEqual(call("updates", {}, "student", "alice")[0]["new"], "fail")
                self.assertEqual(call("updates", {}, "student", "bob"), [])
                self.assertEqual(call("applications", {}, "student", "alice")[0]["status"], "approved")
                with self.assertRaises(ValueError):
                    call("submit", data, "student", "alice")
