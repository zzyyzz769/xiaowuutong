"""用户库回归测试，只使用临时目录。"""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from campus_hub import Hub
from rag_core import CampusRAG


class Accounts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.rag = CampusRAG.__new__(CampusRAG)
        self.rag.system_db = base / "campus_system.db"
        self.rag.data_dir, self.rag.db_dir = base / "data", base / "chroma_db"
        self.rag._vectorstores, self.rag._chunk_cache, self.rag._bm25_cache = {}, {}, {}
        self.rag._init_system_db()
        self.admin = self.login("admin", "Admin@123")
        self.temp_password = "Test-Only-2026"

    def login(self, name, password):
        actor = self.rag.authenticate(name, password)
        if actor is None:
            raise AssertionError("测试账号未能登录")
        return actor

    def add(self, username="example", number="002401", role="student"):
        self.rag.save_account(self.admin, username, role=role, password=self.temp_password,
                              campus_id=number, display_name="样例学生", college="虚构学院")

    def test_legacy_upgrade(self):
        old = self.rag.system_db.with_name("legacy.db")
        self.rag.system_db = old
        salt, digest, it = self.rag._hash_password("After-change")
        with self.rag._connect() as c:
            c.execute("""CREATE TABLE users(username TEXT PRIMARY KEY, role TEXT NOT NULL,
                       salt TEXT, password_hash TEXT, iterations INTEGER, created_at TEXT)""")
            c.execute("INSERT INTO users VALUES ('admin','admin',?,?,?,'2025-10-01')", (salt,digest,it))
        self.rag._init_system_db()
        self.rag._init_system_db()
        self.assertIsNone(self.rag.authenticate("admin","Admin@123"))
        admin = self.login("admin","After-change")
        self.assertNotIn("admin", self.rag.initial_accounts())
        self.assertEqual(len(self.rag.account_list(admin)), 3)

    def test_two_login_names_one_identity(self):
        self.add()
        user = self.login("002401", self.temp_password)
        self.assertEqual(user["username"], "example")
        self.assertTrue(user["must_change_password"])
        other_tab = dict(user)
        self.rag.change_password(user, self.temp_password, "Changed-123")
        self.rag.check_session(user)
        self.assertRaises(PermissionError, self.rag.check_session, other_tab)
        self.rag._init_system_db()
        updated = self.login("example","Changed-123")
        self.assertFalse(updated["must_change_password"])
        self.assertEqual(updated, self.rag.authenticate("002401","Changed-123"))
        for q in ("example","002401","样例","虚构学院"):
            row, = self.rag.account_list(self.admin, q)
            self.assertEqual(row["campus_id"], "002401")
            self.assertTrue(row["last_login"])
            self.assertFalse({"password_hash", "salt", "iterations"} & row.keys())
        with self.rag._connect() as c:
            log = str([tuple(x) for x in c.execute("SELECT * FROM audit_logs")])
            for secret in ("002401", "样例学生", "虚构学院", self.temp_password, "Changed-123"):
                self.assertNotIn(secret, log)

    def test_permissions(self):
        self.add("tutor","T-018","counselor")
        tutor = self.login("t-018", self.temp_password)
        self.assertEqual(tutor["role"],"counselor")
        for actor in (tutor, {"username":"student","role":"student"}, {"username":"student","role":"admin"}):
            self.assertRaises(PermissionError, self.rag.account_list, actor)
            self.assertRaises(PermissionError, self.rag.save_account, actor, "tutor", revision=0)
        self.assertRaises(ValueError, self.add, "chief", "100", "admin")
        self.assertRaises(PermissionError, self.rag.save_account, self.admin,"admin",revision=0,active=False)
        self.assertRaises(PermissionError, self.rag.save_account, self.admin,"tutor",revision=0,role="admin")
        self.assertNotIn("T-018",str(self.rag.list_user_directory(self.admin)))

    def test_concurrent_identifiers_and_alias_collision(self):
        def attempt(u):
            try:
                self.add(u,"Xu0001")
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(attempt, ("one","two"))), 1)
        for username, number in (("xu0001","001"),("three","ADMIN"),("four","XU0001"),("five","Five")):
            with self.assertRaises(ValueError):
                self.add(username,number)

    def test_suspend_reactivate_and_backup(self):
        self.add()
        user = self.login("example", self.temp_password)
        hub = Hub(self.rag,user)
        self.rag.save_account(self.admin,"example",revision=0,campus_id="002402",active=False)
        self.assertRaises(PermissionError, self.rag.check_session,user)
        self.assertRaises(PermissionError, Hub,self.rag,user)
        with self.assertRaises(PermissionError),hub.tx("student"):
            self.fail("不应允许停用账号操作")
        self.assertRaises(ValueError,self.rag.save_account,self.admin,"example",revision=0)
        self.assertIsNone(self.rag.authenticate("002402", self.temp_password))
        self.assertNotIn("example",[u["username"] for u in self.rag.list_user_directory(self.admin)])
        self.rag.save_account(self.admin,"example",revision=1,campus_id="002402")
        self.assertRaises(PermissionError,self.rag.check_session,user)
        self.assertIsNone(self.rag.authenticate("002401", self.temp_password))
        self.assertTrue(self.rag.authenticate("002402", self.temp_password))
        saved = self.rag.create_full_backup(self.admin)
        self.rag.save_account(self.admin,"example",revision=2,campus_id="002403")
        self.rag.restore_full_backup(self.admin,saved)
        self.assertEqual(self.rag.account_list(self.admin,"example")[0]["campus_id"],"002402")

    def test_lock_shared_by_id_and_name(self):
        self.add()
        for name in ("example","002401","002401","example","example"):
            self.assertIsNone(self.rag.authenticate(name,"incorrect"))
        with self.assertRaisesRegex(ValueError, "锁定"):
            self.rag.authenticate("002401", self.temp_password)

