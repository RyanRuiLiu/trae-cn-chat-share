"""账号查询与归属统计测试。"""
import json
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


class ListSyncTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript(
            """
            CREATE TABLE list_projection_payload (
                kind TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY(kind, entity_id, user_id)
            );
            CREATE TABLE list_change_log (
                sequence INTEGER PRIMARY KEY,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                user_id TEXT NOT NULL
            );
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
        project = {
            "entity_type": "project",
            "project": {"project_id": "p1", "user_id": "user-a"},
        }
        session = {
            "entity_type": "session",
            "session": {"session_id": "s1"},
            "projects": [{"project_id": "p1", "user_id": "user-a"}],
        }
        self.conn.executemany(
            "INSERT INTO list_projection_payload VALUES (?, ?, ?, ?)",
            [
                ("project", "p1", "user-a", json.dumps(project)),
                ("session", "s1", "user-a", json.dumps(session)),
                (
                    "project",
                    "p2",
                    "user-b",
                    json.dumps(
                        {"project": {"user_id": "user-b"}}
                    ),
                ),
            ],
        )
        self.conn.executemany(
            "INSERT INTO list_change_log VALUES (?, ?, ?, ?)",
            [
                (1, "project", "p1", "user-a"),
                (2, "project", "p2", "user-b"),
            ],
        )

    def tearDown(self):
        self.conn.close()

    def test_rewrite_updates_payload_and_column(self):
        changed = database.rewrite_list_sync(
            self.conn, "user-z", {"user-a"}
        )
        self.assertEqual(changed["list_projection_payload"], 2)
        rows = self.conn.execute(
            "SELECT kind, user_id, payload "
            "FROM list_projection_payload ORDER BY kind"
        ).fetchall()
        owners = {
            (kind, entity_id): uid
            for kind, entity_id, uid, _payload in self.conn.execute(
                "SELECT kind, entity_id, user_id, payload "
                "FROM list_projection_payload"
            ).fetchall()
        }
        self.assertEqual(owners[("project", "p1")], "user-z")
        self.assertEqual(owners[("session", "s1")], "user-z")
        for _kind, _uid, payload in rows:
            self.assertNotIn("user-a", payload)
        other = self.conn.execute(
            "SELECT user_id FROM list_projection_payload "
            "WHERE entity_id='p2'"
        ).fetchone()[0]
        self.assertEqual(other, "user-b")

    def test_rewrite_updates_change_log(self):
        changed = database.rewrite_list_sync(
            self.conn, "user-z", {"user-a"}
        )
        self.assertEqual(changed["list_change_log"], 1)
        owners = dict(
            self.conn.execute(
                "SELECT entity_id, user_id FROM list_change_log"
            ).fetchall()
        )
        self.assertEqual(owners["p1"], "user-z")
        self.assertEqual(owners["p2"], "user-b")

    def test_pk_collision_replaces_target_row(self):
        self.conn.execute(
            "INSERT INTO list_projection_payload VALUES (?, ?, ?, ?)",
            (
                "project",
                "p1",
                "user-z",
                json.dumps({"project": {"user_id": "user-z"}}),
            ),
        )
        database.rewrite_list_sync(self.conn, "user-z", {"user-a"})
        rows = self.conn.execute(
            "SELECT user_id FROM list_projection_payload "
            "WHERE kind='project' AND entity_id='p1'"
        ).fetchall()
        self.assertEqual(rows, [("user-z",)])

    def test_verify_detects_stale_payload(self):
        with self.assertRaises(RuntimeError):
            database.verify_ownership(
                self.conn, "user-z", {"user-a"}
            )


if __name__ == "__main__":
    unittest.main()