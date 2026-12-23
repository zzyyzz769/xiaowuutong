"""三端演示与本机登录的隔离。仅使用临时目录。"""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from campus_demo import seed
import rulelens_service as service


class DemoLogin(unittest.TestCase):
    def test_three_fixed_accounts(self):
        with tempfile.TemporaryDirectory(prefix="CampusDemo_", ignore_cleanup_errors=True) as folder:
            rag = seed(folder)
            passwords = {"student": "Student@123", "counselor": "Counselor@123", "admin": "Admin@123"}
            self.assertEqual(rag.initial_accounts(), passwords)
            admin = rag.authenticate("admin", passwords["admin"])
            assert admin
            for name, password in passwords.items():
                with self.subTest(name=name):
                    actor = rag.authenticate(name, password)
                    assert actor
                    self.assertEqual(actor["role"], name)
                    self.assertFalse(actor["must_change_password"])
                    with self.assertRaisesRegex(ValueError, "固定密码"):
                        rag.change_password(actor, password, "Changed-123")
                    with self.assertRaises((ValueError, PermissionError)):
                        rag.save_account(admin, name, revision=0, active=False)
            self.assertRaises(PermissionError, rag.restore_full_backup, admin, b"")
            self.assertEqual(rag.initial_accounts(), passwords)
            self.assertRaises(ValueError, seed, folder)

    def test_parallel_policy_databases(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rendezvous = Barrier(2, timeout=15)
            def check(name):
                path = root / name
                with service.using_database(path):
                    service.init()
                    service.dispatch("compile", {"title": name, "source": service.DEMO}, "admin", name)
                    rendezvous.wait()
                    with service.using_database(root / "nested"):
                        self.assertEqual(service.session_db.get(), root / "nested")
                    self.assertEqual(service.session_db.get(), path)
                    db = service.db()
                    try:
                        actors = [r["actor"] for r in db.execute("SELECT actor FROM audit")]
                    finally:
                        db.close()
                self.assertIsNone(service.session_db.get())
                return actors
            with ThreadPoolExecutor(2) as pool:
                result = list(pool.map(check, ["first", "second"]))
            self.assertEqual(result, [["first"], ["second"]])

