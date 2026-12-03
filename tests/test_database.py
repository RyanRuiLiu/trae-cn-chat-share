"""账号查询与归属统计测试。"""
import sqlite3
import unittest

from trae_chat_share import database


class AccountRowsTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript(
            """
            CREATE TABLE project (
                project_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL
            );
            CREATE TABLE chat_session (
                session_id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                deleted_at INTEGER DEFAULT 0
            );
            """
        )

    def tearDown(self):
        self.conn.close()

    def test_counts(self):
        self.conn.execute(
            "INSERT INTO project VALUES ('p1', 'user-a')"
        )
        self.conn.execute(
            "INSERT INTO project VALUES ('p2', 'user-a')"
        )
        self.conn.executemany(
            "INSERT INTO chat_session VALUES (?, ?, 0)",
            [("s1", "p1"), ("s2", "p1"), ("s3", "p2")],
        )
        rows = database.account_rows(self.conn)
        self.assertEqual(rows, [("user-a", 3)])

    def test_deleted_sessions_are_excluded(self):
        self.conn.execute(
            "INSERT INTO project VALUES ('p1', 'user-a')"
        )
        self.conn.executemany(
            "INSERT INTO chat_session VALUES (?, ?, ?)",
            [("s1", "p1", 0), ("s2", "p1", 1)],
        )
        rows = database.account_rows(self.conn)
        self.assertEqual(rows, [("user-a", 1)])

class VerifyOwnershipTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript(
            """
            CREATE TABLE project (
                project_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                deleted_at INTEGER
            );
            CREATE TABLE chat_session (
                session_id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                deleted_at INTEGER DEFAULT 0
            );
            CREATE TABLE local_artifact (
                id INTEGER PRIMARY KEY,
                user_id TEXT NOT NULL
            );
            CREATE TABLE scheduled_tasks (
                id INTEGER PRIMARY KEY,
                user_id TEXT NOT NULL
            );
            """
        )
        self.conn.execute(
            "INSERT INTO project VALUES ('p1', 'user-a', NULL)"
        )
        self.conn.execute(
            "INSERT INTO chat_session VALUES ('s1', 'p1', 0)"
        )
        self.conn.execute(
            "INSERT INTO local_artifact VALUES (1, 'user-a')"
        )
        self.conn.execute(
            "INSERT INTO scheduled_tasks VALUES (1, 'user-a')"
        )

    def tearDown(self):
        self.conn.close()

    def test_all_owned(self):
        checks, orphans = database.verify_ownership(
            self.conn, "user-a"
        )
        self.assertEqual(orphans, 0)
        self.assertEqual(checks["project"], (1, 1))
        self.assertEqual(checks["chat_session"], (1, 1))
        self.assertEqual(checks["local_artifact"], (1, 1))
        self.assertEqual(checks["scheduled_tasks"], (1, 1))

    def test_mismatch_raises(self):
        with self.assertRaises(RuntimeError):
            database.verify_ownership(self.conn, "user-b")

    def test_orphan_sessions_reported(self):
        self.conn.execute(
            "INSERT INTO chat_session VALUES ('s2', 'missing', 0)"
        )
        checks, orphans = database.verify_ownership(
            self.conn, "user-a"
        )
        self.assertEqual(orphans, 1)
        self.assertEqual(checks["chat_session"], (1, 1))


if __name__ == "__main__":
    unittest.main()
