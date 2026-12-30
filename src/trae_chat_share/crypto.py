"""SQLCipher 4 页面加密格式。

页 1 布局为 盐值(16) + 密文 + IV(16) + HMAC(64)，
其余页为 密文 + IV + HMAC。HMAC 覆盖密文与 IV。
"""
import hashlib
import hmac
import os
import struct

from Crypto.Cipher import AES

PAGE_SZ = 4096
SALT_SZ = 16
IV_SZ = 16
HMAC_SZ = 64
RESERVE_SZ = 80
SQLITE_HDR = b"SQLite format 3\x00"
EMPTY_PAGE = b"\x00" * PAGE_SZ


def read_page1(db_path):
    """读取加密数据库的第一页。"""
    with open(db_path, "rb") as f:
        return f.read(PAGE_SZ)


def derive_mac_key(enc_key, salt):
    mac_salt = bytes(b ^ 0x3A for b in salt)
    return hashlib.pbkdf2_hmac(
        "sha512", enc_key, mac_salt, 2, dklen=32
    )


def page_hmac(mac_key, page, pgno):
    if pgno == 1:
        data = page[SALT_SZ:PAGE_SZ - HMAC_SZ]
    else:
        data = page[:PAGE_SZ - HMAC_SZ]
    digest = hmac.new(mac_key, data, hashlib.sha512)
    digest.update(struct.pack("<I", pgno))
    return digest.digest()


def decrypt_page(key, page, pgno):
    iv_offset = PAGE_SZ - RESERVE_SZ
    iv = page[iv_offset:iv_offset + IV_SZ]
    cipher = AES.new(key, AES.MODE_CBC, iv)
    reserve = b"\x00" * RESERVE_SZ
    if pgno == 1:
        body = page[SALT_SZ:PAGE_SZ - RESERVE_SZ]
        return SQLITE_HDR + cipher.decrypt(body) + reserve
    return cipher.decrypt(page[:PAGE_SZ - RESERVE_SZ]) + reserve


def encrypt_page(key, mac_key, salt, plain, pgno):
    iv = os.urandom(IV_SZ)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    if pgno == 1:
        body = cipher.encrypt(
            plain[SALT_SZ:PAGE_SZ - RESERVE_SZ]
        ) + iv
        prefix = salt
    else:
        body = cipher.encrypt(plain[:PAGE_SZ - RESERVE_SZ]) + iv
        prefix = b""
    digest = hmac.new(mac_key, body, hashlib.sha512)
    digest.update(struct.pack("<I", pgno))
    return prefix + body + digest.digest()
