"""页面加解密与 HMAC 测试。"""
import os
import unittest

from trae_chat_share.crypto import (
    HMAC_SZ,
    PAGE_SZ,
    SALT_SZ,
    SQLITE_HDR,
    decrypt_page,
    derive_mac_key,
    encrypt_page,
    page_hmac,
)


class CryptoTest(unittest.TestCase):
    def setUp(self):
        self.key = os.urandom(32)
        self.salt = os.urandom(SALT_SZ)
        self.mac_key = derive_mac_key(self.key, self.salt)
        content_size = PAGE_SZ - SALT_SZ - 80
        self.page1 = (
            SQLITE_HDR
            + os.urandom(content_size)
            + b"\x00" * 80
        )
        self.page2 = os.urandom(
            PAGE_SZ - 80
        ) + b"\x00" * 80

    def test_page1_roundtrip(self):
        encrypted = encrypt_page(
            self.key,
            self.mac_key,
            self.salt,
            self.page1,
            1,
        )
        self.assertEqual(len(encrypted), PAGE_SZ)
        self.assertEqual(encrypted[:SALT_SZ], self.salt)
        self.assertEqual(
            page_hmac(self.mac_key, encrypted, 1),
            encrypted[PAGE_SZ - HMAC_SZ:],
        )
        self.assertEqual(
            decrypt_page(self.key, encrypted, 1),
            self.page1,
        )

    def test_page2_roundtrip(self):
        encrypted = encrypt_page(
            self.key,
            self.mac_key,
            self.salt,
            self.page2,
            2,
        )
        self.assertEqual(
            page_hmac(self.mac_key, encrypted, 2),
            encrypted[PAGE_SZ - HMAC_SZ:],
        )
        self.assertEqual(
            decrypt_page(self.key, encrypted, 2),
            self.page2,
        )

    def test_tamper_detected(self):
        encrypted = bytearray(
            encrypt_page(
                self.key,
                self.mac_key,
                self.salt,
                self.page2,
                2,
            )
        )
        encrypted[0] ^= 0x01
        data = bytes(encrypted)
        self.assertNotEqual(
            page_hmac(self.mac_key, data, 2),
            data[PAGE_SZ - HMAC_SZ:],
        )


if __name__ == "__main__":
    unittest.main()
