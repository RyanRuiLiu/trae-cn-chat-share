"""WAL 校验与合并测试。"""
import os
import struct
import tempfile
import unittest

from trae_chat_share import wal
from trae_chat_share.crypto import (
    PAGE_SZ,
    SALT_SZ,
    SQLITE_HDR,
    derive_mac_key,
    encrypt_page,
)


def _plain_page1():
    body = os.urandom(PAGE_SZ - SALT_SZ - 80)
    return SQLITE_HDR + body + b"\x00" * 80


def _plain_page():
    return os.urandom(PAGE_SZ - 80) + b"\x00" * 80


class WalTest(unittest.TestCase):
    def setUp(self):
        self.key = os.urandom(32)
        self.salt = os.urandom(SALT_SZ)
        self.mac_key = derive_mac_key(self.key, self.salt)
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "database.db")
        self.wal_path = self.db_path + "-wal"
        with open(self.db_path, "wb") as f:
            for pgno, page in enumerate(
                (_plain_page1(), _plain_page()), 1
            ):
                f.write(
                    encrypt_page(
                        self.key,
                        self.mac_key,
                        self.salt,
                        page,
                        pgno,
                    )
                )
        self.new_page2 = _plain_page()

    def tearDown(self):
        self.tmp.cleanup()

    def _write_wal(self, frames, salt1=1, salt2=2):
        header = struct.pack(
            ">IIIIIIII",
            0x377F0682,
            3007000,
            PAGE_SZ,
            0,
            salt1,
            salt2,
            0,
            0,
        )
        with open(self.wal_path, "wb") as f:
            f.write(header)
            for pgno, db_size, page in frames:
                f.write(
                    struct.pack(
                        ">IIIIII",
                        pgno,
                        db_size,
                        salt1,
                        salt2,
                        0,
                        0,
                    )
                )
                f.write(page)

    def _encrypted_page2(self):
        return encrypt_page(
            self.key,
            self.mac_key,
            self.salt,
            self.new_page2,
            2,
        )

    def test_merge_committed_frame(self):
        self._write_wal([(2, 2, self._encrypted_page2())])
        frames, last, ignored = wal.verify_wal(
            self.salt, self.mac_key, self.wal_path
        )
        self.assertEqual(last, 0)
        self.assertEqual(ignored, 0)
        applied, size_pages = wal.merge_wal(
            self.db_path, frames, last, self.key
        )
        self.assertEqual(applied, 1)
        self.assertEqual(size_pages, 2)
        with open(self.db_path, "rb") as f:
            f.seek(PAGE_SZ)
            merged = f.read(PAGE_SZ)
        self.assertEqual(merged, self.new_page2)

    def test_invalid_frame_is_ignored(self):
        good = self._encrypted_page2()
        bad = bytearray(good)
        bad[0] ^= 0x01
        self._write_wal(
            [(2, 2, good), (2, 0, bytes(bad))]
        )
        frames, last, ignored = wal.verify_wal(
            self.salt, self.mac_key, self.wal_path
        )
        self.assertEqual(last, 0)
        self.assertEqual(ignored, 1)
        self.assertEqual(len(frames), 1)

    def test_uncommitted_frames_are_skipped(self):
        self._write_wal([(2, 0, self._encrypted_page2())])
        frames, last, ignored = wal.verify_wal(
            self.salt, self.mac_key, self.wal_path
        )
        self.assertEqual(frames, [])
        self.assertEqual(last, -1)
        self.assertEqual(ignored, 1)

    def test_foreign_page1_is_rejected(self):
        other_salt = os.urandom(SALT_SZ)
        page = encrypt_page(
            self.key,
            self.mac_key,
            other_salt,
            _plain_page1(),
            1,
        )
        self._write_wal([(1, 0, page)])
        frames, last, ignored = wal.verify_wal(
            self.salt, self.mac_key, self.wal_path
        )
        self.assertEqual(frames, [])
        self.assertEqual(last, -1)
        self.assertEqual(ignored, 1)


if __name__ == "__main__":
    unittest.main()
