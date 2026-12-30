"""账号查询、归属统计与解密测试。"""
import json
import os
import sqlite3
import tempfile
import unittest

from trae_chat_share import database
from trae_chat_share.crypto import (
    PAGE_SZ,
    SALT_SZ,
    SQLITE_HDR,
    derive_mac_key,
    encrypt_page,
)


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


class DecryptDatabaseTest(unittest.TestCase):
    def setUp(self):
        self.key = os.urandom(32)
        self.salt = os.urandom(SALT_SZ)
        self.mac_key = derive_mac_key(self.key, self.salt)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = os.path.join(self.tmp.name, "src.db")
        self.dst = os.path.join(self.tmp.name, "dst.db")
        self.page1 = SQLITE_HDR + bytes(PAGE_SZ - SALT_SZ)
        self.page2 = os.urandom(PAGE_SZ - 80) + bytes(80)

    def _encrypt(self, plain, pgno):
        return encrypt_page(
            self.key, self.mac_key, self.salt, plain, pgno
        )

    def _write(self, pages):
        with open(self.src, "wb") as f:
            f.write(b"".join(pages))

    def test_unwritten_page_is_kept(self):
        empty = bytes(PAGE_SZ)
        pages = [
            self._encrypt(self.page1, 1),
            self._encrypt(self.page2, 2),
            empty,
        ]
        self._write(pages)
        salt, _mac_key, total, unwritten = (
            database.decrypt_database(self.src, self.dst, self.key)
        )
        self.assertEqual(salt, self.salt)
        self.assertEqual(total, 3)
        self.assertEqual(unwritten, [3])
        with open(self.dst, "rb") as f:
            data = f.read()
        self.assertEqual(data[:PAGE_SZ], self.page1)
        self.assertEqual(data[PAGE_SZ:PAGE_SZ * 2], self.page2)
        self.assertEqual(data[PAGE_SZ * 2:], empty)

    def test_corrupted_page_raises(self):
        page2 = bytearray(self._encrypt(self.page2, 2))
        page2[0] ^= 0xFF
        self._write([self._encrypt(self.page1, 1), bytes(page2)])
        with self.assertRaises(RuntimeError):
            database.decrypt_database(self.src, self.dst, self.key)


if __name__ == "__main__":
    unittest.main()