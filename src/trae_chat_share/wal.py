"""WAL 校验与合并。"""
import struct

from .crypto import HMAC_SZ, PAGE_SZ, SALT_SZ, decrypt_page, page_hmac

WAL_MAGIC = (0x377F0682, 0x377F0683)
WAL_VERSION = 3007000
FRAME_HEADER_SZ = 24


def verify_wal(db_salt, mac_key, wal_path):
    """校验 WAL 帧，返回 (帧列表, 最后提交下标, 被忽略帧数)。"""
    with open(wal_path, "rb") as f:
        data = f.read()
    if len(data) < 32:
        return [], -1, 0
    frame_size = FRAME_HEADER_SZ + PAGE_SZ
    total_frames = (len(data) - 32) // frame_size
    header = struct.unpack(">IIIIIIII", data[:32])
    magic, version, page_size, _ckpt, salt1, salt2, _c1, _c2 = header
    if (
        magic not in WAL_MAGIC
        or version != WAL_VERSION
        or page_size != PAGE_SZ
    ):
        raise RuntimeError("WAL 文件头无效，无法安全合并")
    frames = []
    ignored = 0
    offset = 32
    while offset + frame_size <= len(data):
        frame = struct.unpack(
            ">IIIIII", data[offset:offset + FRAME_HEADER_SZ]
        )
        pgno, db_size, frame_salt1, frame_salt2, _fc1, _fc2 = frame
        page_start = offset + FRAME_HEADER_SZ
        page = data[page_start:page_start + PAGE_SZ]
        if (
            frame_salt1 != salt1
            or frame_salt2 != salt2
            or pgno == 0
        ):
            ignored = total_frames - len(frames)
            break
        if page_hmac(mac_key, page, pgno) != page[PAGE_SZ - HMAC_SZ:]:
            ignored = total_frames - len(frames)
            break
        if pgno == 1 and page[:SALT_SZ] != db_salt:
            return [], -1, total_frames
        frames.append((pgno, db_size, page))
        offset += frame_size
    if total_frames > len(frames) and not ignored:
        ignored = total_frames - len(frames)
    last_commit = -1
    for index, (_pgno, db_size, _page) in enumerate(frames):
        if db_size:
            last_commit = index
    if last_commit < 0:
        return [], -1, len(frames)
    return frames, last_commit, ignored


def merge_wal(plain_path, frames, last_commit, key):
    """把 WAL 中已提交的帧写入解密后的数据库。"""
    if last_commit < 0:
        return 0, 0
    with open(plain_path, "r+b") as f:
        for pgno, _db_size, page in frames[:last_commit + 1]:
            f.seek((pgno - 1) * PAGE_SZ)
            f.write(decrypt_page(key, page, pgno))
        size_pages = frames[last_commit][1]
        f.truncate(size_pages * PAGE_SZ)
    return last_commit + 1, size_pages
