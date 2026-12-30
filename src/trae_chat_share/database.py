"""整库解密、加密、归属改写与只读快照。"""
import contextlib
import json
import os
import shutil
import sqlite3
import tempfile

from . import wal
from .constants import LIST_SYNC_TABLES, UPDATE_TABLES
from .crypto import (
    EMPTY_PAGE,
    HMAC_SZ,
    PAGE_SZ,
    SALT_SZ,
    SQLITE_HDR,
    decrypt_page,
    derive_mac_key,
    encrypt_page,
    page_hmac,
    read_page1,
)


def decrypt_database(src, dst, key):
    """逐页校验 HMAC 后解密，返回 (salt, mac_key, 页数, 未写入页号)。

    全零页表示该页从未写入，按空页原样保留，不参与 HMAC 校验。
    """
    size = os.path.getsize(src)
    if size % PAGE_SZ:
        raise RuntimeError(f"数据库文件长度不是页大小的整数倍: {size}")
    total = size // PAGE_SZ
    page1 = read_page1(src)
    salt = page1[:SALT_SZ]
    mac_key = derive_mac_key(key, salt)
    if page_hmac(mac_key, page1, 1) != page1[PAGE_SZ - HMAC_SZ:]:
        raise RuntimeError("数据库密钥校验失败，请重新获取密钥")
    unwritten = []
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        for pgno in range(1, total + 1):
            page = fin.read(PAGE_SZ)
            if page == EMPTY_PAGE:
                unwritten.append(pgno)
                fout.write(page)
                continue
            digest = page_hmac(mac_key, page, pgno)
            if digest != page[PAGE_SZ - HMAC_SZ:]:
                raise RuntimeError(
                    f"第 {pgno} 页 HMAC 校验失败，数据库可能已损坏"
                )
            fout.write(decrypt_page(key, page, pgno))
    return salt, mac_key, total, unwritten


def encrypt_database(plain_src, dst, key, salt):
    mac_key = derive_mac_key(key, salt)
    size = os.path.getsize(plain_src)
    if size % PAGE_SZ:
        raise RuntimeError(f"待加密数据库长度异常: {size}")
    with open(plain_src, "rb") as fin, open(dst, "wb") as fout:
        for pgno in range(1, size // PAGE_SZ + 1):
            plain = fin.read(PAGE_SZ)
            if len(plain) != PAGE_SZ:
                raise RuntimeError(f"读取第 {pgno} 页失败")
            if pgno == 1 and plain[:SALT_SZ] != SQLITE_HDR:
                raise RuntimeError("解密数据库第 1 页头部无效")
            fout.write(encrypt_page(key, mac_key, salt, plain, pgno))
        fout.flush()
        os.fsync(fout.fileno())
    if os.path.getsize(dst) != size:
        raise RuntimeError("加密结果长度与原数据库不一致")


def verify_encrypted(path, key, salt):
    size = os.path.getsize(path)
    if size % PAGE_SZ:
        raise RuntimeError(f"加密文件长度异常: {size}")
    mac_key = derive_mac_key(key, salt)
    with open(path, "rb") as f:
        for pgno in range(1, size // PAGE_SZ + 1):
            page = f.read(PAGE_SZ)
            if pgno == 1 and page[:SALT_SZ] != salt:
                raise RuntimeError("加密文件盐值与数据库不一致")
            digest = page_hmac(mac_key, page, pgno)
            if digest != page[PAGE_SZ - HMAC_SZ:]:
                raise RuntimeError(
                    f"加密文件第 {pgno} 页 HMAC 校验失败"
                )


def check_database(conn):
    rows = conn.execute("PRAGMA integrity_check").fetchall()
    if rows != [("ok",)]:
        raise RuntimeError(f"数据库完整性检查失败: {rows[:3]}")
    page_size = conn.execute("PRAGMA page_size").fetchone()[0]
    if page_size != PAGE_SZ:
        raise RuntimeError(f"页大小不匹配: {page_size}")


def table_exists(conn, name):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def ownership_report(conn):
    report = {}
    for table in UPDATE_TABLES + LIST_SYNC_TABLES:
        if not table_exists(conn, table):
            continue
        rows = conn.execute(
            f'SELECT user_id, COUNT(*) FROM "{table}" '
            "GROUP BY user_id ORDER BY COUNT(*) DESC"
        ).fetchall()
        report[table] = rows
    return report


def check_conflicts(conn):
    """检查统一归属后是否违反唯一索引。"""
    conflicts = []
    duplicate_projects = conn.execute(
        "SELECT biz_project_id, COUNT(*) FROM project "
        "GROUP BY biz_project_id HAVING COUNT(*) > 1"
    ).fetchall()
    if duplicate_projects:
        conflicts.append(
            "project 唯一索引冲突 (biz_project_id): "
            f"{duplicate_projects[:3]}"
        )
    duplicate_artifacts = conn.execute(
        "SELECT source_project_id, entry_key, COUNT(*) "
        "FROM local_artifact "
        "GROUP BY source_project_id, entry_key "
        "HAVING COUNT(*) > 1"
    ).fetchall()
    if duplicate_artifacts:
        conflicts.append(
            "local_artifact 唯一索引冲突 "
            "(source_project_id, entry_key): "
            f"{duplicate_artifacts[:3]}"
        )
    if conflicts:
        raise RuntimeError(
            "改写归属会违反唯一索引，已中止：\n" + "\n".join(conflicts)
        )


def _replace_uid_values(node, uids, target_uid):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "user_id" and isinstance(value, str):
                if value in uids:
                    node[key] = target_uid
            else:
                _replace_uid_values(value, uids, target_uid)
    elif isinstance(node, list):
        for item in node:
            _replace_uid_values(item, uids, target_uid)


def _collect_uid_values(node, uids, found):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "user_id" and isinstance(value, str):
                if value in uids:
                    found.append(value)
            else:
                _collect_uid_values(value, uids, found)
    elif isinstance(node, list):
        for item in node:
            _collect_uid_values(item, uids, found)


def rewrite_projection_payload(payload, uids, target_uid):
    """替换列表投影 JSON 中指向迁移账号的 user_id。"""
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, TypeError):
        return payload
    _replace_uid_values(data, uids, target_uid)
    return json.dumps(data, ensure_ascii=False)


def rewrite_list_sync(conn, target_uid, migrated_uids):
    """改写 Trae CN 3.4.46 列表同步缓存中的账号归属。"""
    changed = {}
    uids = {str(uid) for uid in migrated_uids if uid != target_uid}
    if not uids:
        return changed
    placeholders = ",".join("?" * len(uids))
    params = tuple(uids)
    if table_exists(conn, "list_projection_payload"):
        rows = conn.execute(
            "SELECT kind, entity_id, user_id, payload "
            "FROM list_projection_payload "
            f"WHERE user_id IN ({placeholders})",
            params,
        ).fetchall()
        for kind, entity_id, uid, payload in rows:
            new_payload = rewrite_projection_payload(
                payload, uids, target_uid
            )
            conn.execute(
                "DELETE FROM list_projection_payload "
                "WHERE kind=? AND entity_id=? AND user_id=?",
                (kind, entity_id, uid),
            )
            conn.execute(
                "INSERT OR REPLACE INTO list_projection_payload "
                "(kind, entity_id, user_id, payload) "
                "VALUES (?, ?, ?, ?)",
                (kind, entity_id, target_uid, new_payload),
            )
        changed["list_projection_payload"] = len(rows)
    if table_exists(conn, "list_change_log"):
        cursor = conn.execute(
            "UPDATE list_change_log SET user_id=? "
            f"WHERE user_id IN ({placeholders})",
            (target_uid, *params),
        )
        changed["list_change_log"] = cursor.rowcount
    return changed


def rewrite_ownership(conn, target_uid):
    check_database(conn)
    before = ownership_report(conn)
    check_conflicts(conn)
    migrated = {
        str(uid)
        for (uid,) in conn.execute(
            "SELECT DISTINCT user_id FROM project"
        ).fetchall()
        if uid is not None and str(uid) != target_uid
    }
    changed = {}
    with conn:
        for table in UPDATE_TABLES:
            cursor = conn.execute(
                f'UPDATE "{table}" SET user_id = ? '
                "WHERE user_id IS NOT ?",
                (target_uid, target_uid),
            )
            changed[table] = cursor.rowcount
        changed.update(
            rewrite_list_sync(conn, target_uid, migrated)
        )
    conn.execute("PRAGMA journal_mode=DELETE")
    check_database(conn)
    after = ownership_report(conn)
    return before, after, changed, migrated


def account_rows(conn):
    """返回原始账号会话数，按会话数降序排列。"""
    return conn.execute(
        "SELECT p.user_id, COUNT(DISTINCT s.session_id) "
        "FROM project p "
        "LEFT JOIN chat_session s "
        "ON s.project_id = p.project_id "
        "AND COALESCE(s.deleted_at, 0) = 0 "
        "GROUP BY p.user_id "
        "ORDER BY COUNT(DISTINCT s.session_id) DESC, p.user_id"
    ).fetchall()


def uid_aliases(conn):
    """返回新 UID 到旧 UID 的映射。"""
    try:
        rows = conn.execute(
            "SELECT old_user_id, new_user_id FROM uid_fusion_mapping"
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    aliases = {}
    for old_uid, new_uid in rows:
        if old_uid and new_uid and old_uid != new_uid:
            aliases[str(new_uid)] = str(old_uid)
    return aliases


def session_context_tokens(conn):
    """返回 (会话 ID, 标题, 账号, 最大上下文 tokens) 列表。"""
    try:
        rows = conn.execute(
            "SELECT s.session_id, s.session_title, p.user_id, "
            "MAX(CAST(h.token_usage AS INTEGER)) "
            "FROM server_history_info h "
            "JOIN chat_session s "
            "ON s.session_id = h.conversation_id "
            "JOIN project p ON p.project_id = s.project_id "
            "WHERE h.source = 'llm_default' "
            "AND h.token_usage IS NOT NULL "
            "AND COALESCE(s.deleted_at, 0) = 0 "
            "GROUP BY s.session_id "
            "ORDER BY 4 DESC"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    return [
        (str(session_id), title or "", str(uid or ""), int(tokens or 0))
        for session_id, title, uid, tokens in rows
    ]


def verify_ownership(conn, target_uid, migrated_uids=()):
    """校验全部可见会话、产物、任务与同步缓存是否归属目标账号。"""
    projects_total = conn.execute(
        "SELECT COUNT(*) FROM project"
    ).fetchone()[0]
    projects_owned = conn.execute(
        "SELECT COUNT(*) FROM project WHERE user_id = ?",
        (target_uid,),
    ).fetchone()[0]

    session_filter = (
        "FROM chat_session s JOIN project p "
        "ON p.project_id = s.project_id "
        "WHERE COALESCE(s.deleted_at, 0) = 0 "
        "AND p.deleted_at IS NULL"
    )
    sessions_total = conn.execute(
        f"SELECT COUNT(*) {session_filter}"
    ).fetchone()[0]
    sessions_owned = conn.execute(
        f"SELECT COUNT(*) {session_filter} AND p.user_id = ?",
        (target_uid,),
    ).fetchone()[0]

    artifacts_total = conn.execute(
        "SELECT COUNT(*) FROM local_artifact"
    ).fetchone()[0]
    artifacts_owned = conn.execute(
        "SELECT COUNT(*) FROM local_artifact WHERE user_id = ?",
        (target_uid,),
    ).fetchone()[0]

    tasks_total = conn.execute(
        "SELECT COUNT(*) FROM scheduled_tasks"
    ).fetchone()[0]
    tasks_owned = conn.execute(
        "SELECT COUNT(*) FROM scheduled_tasks WHERE user_id = ?",
        (target_uid,),
    ).fetchone()[0]

    orphan_sessions = conn.execute(
        "SELECT COUNT(*) FROM chat_session s "
        "LEFT JOIN project p ON p.project_id = s.project_id "
        "WHERE COALESCE(s.deleted_at, 0) = 0 "
        "AND p.project_id IS NULL"
    ).fetchone()[0]

    checks = {
        "project": (projects_owned, projects_total),
        "chat_session": (sessions_owned, sessions_total),
        "local_artifact": (artifacts_owned, artifacts_total),
        "scheduled_tasks": (tasks_owned, tasks_total),
    }

    uids = {
        str(uid) for uid in migrated_uids if str(uid) != target_uid
    }
    if uids:
        placeholders = ",".join("?" * len(uids))
        params = tuple(uids)
        if table_exists(conn, "list_projection_payload"):
            payload_total = conn.execute(
                "SELECT COUNT(*) FROM list_projection_payload"
            ).fetchone()[0]
            payload_stale = conn.execute(
                "SELECT COUNT(*) FROM list_projection_payload "
                f"WHERE user_id IN ({placeholders})",
                params,
            ).fetchone()[0]
            checks["list_projection_payload"] = (
                payload_total - payload_stale,
                payload_total,
            )
            if payload_stale:
                raise RuntimeError(
                    "list_projection_payload 归属校验失败: "
                    f"残留 {payload_stale} 行"
                )
            stale_json = 0
            rows = conn.execute(
                "SELECT payload FROM list_projection_payload "
                "WHERE user_id = ?",
                (target_uid,),
            ).fetchall()
            for (payload,) in rows:
                try:
                    data = json.loads(payload)
                except (json.JSONDecodeError, TypeError):
                    continue
                found = []
                _collect_uid_values(data, uids, found)
                if found:
                    stale_json += 1
            if stale_json:
                raise RuntimeError(
                    "list_projection_payload 内容校验失败: "
                    f"{stale_json} 行仍引用旧账号"
                )
        if table_exists(conn, "list_change_log"):
            log_total = conn.execute(
                "SELECT COUNT(*) FROM list_change_log"
            ).fetchone()[0]
            log_stale = conn.execute(
                "SELECT COUNT(*) FROM list_change_log "
                f"WHERE user_id IN ({placeholders})",
                params,
            ).fetchone()[0]
            checks["list_change_log"] = (
                log_total - log_stale,
                log_total,
            )
            if log_stale:
                raise RuntimeError(
                    "list_change_log 归属校验失败: "
                    f"残留 {log_stale} 行"
                )
    for name, (owned, total) in checks.items():
        if owned != total:
            raise RuntimeError(
                f"{name} 归属校验失败: {owned}/{total}"
            )
    return checks, orphan_sessions


def session_rows(conn, uid=None):
    sql = (
        "SELECT p.user_id, s.session_id, s.session_title, "
        "s.created_at, s.updated_at "
        "FROM chat_session s "
        "JOIN project p ON p.project_id = s.project_id "
        "WHERE COALESCE(s.deleted_at, 0) = 0"
    )
    params = []
    if uid:
        sql += " AND p.user_id = ?"
        params.append(uid)
    sql += " ORDER BY s.updated_at DESC, s.session_id"
    return conn.execute(sql, params).fetchall()


@contextlib.contextmanager
def snapshot_database(db_path, key, include_wal=True):
    """解密主库并在临时目录中合并 WAL，供只读查询或改写使用。"""
    with tempfile.TemporaryDirectory(
        prefix="trae_chat_share_"
    ) as tmp:
        plain = os.path.join(tmp, "snapshot.db")
        salt, mac_key, pages, unwritten = decrypt_database(
            db_path, plain, key
        )
        wal_frames = 0
        wal_ignored = 0
        wal_path = db_path + "-wal"
        has_wal = (
            include_wal
            and os.path.exists(wal_path)
            and os.path.getsize(wal_path) >= 32
        )
        if has_wal:
            frames, last_commit, wal_ignored = wal.verify_wal(
                salt, mac_key, wal_path
            )
            if last_commit >= 0:
                wal_frames, _size_pages = wal.merge_wal(
                    plain, frames, last_commit, key
                )
        yield plain, {
            "salt": salt,
            "pages": pages,
            "unwritten_pages": unwritten,
            "wal_frames": wal_frames,
            "wal_ignored": wal_ignored,
        }


def backup_database(db_path, prefix):
    """复制数据库及其旁路文件，返回备份路径列表。"""
    saved = []
    for suffix in ("", "-wal", "-shm"):
        src = db_path + suffix
        if not os.path.exists(src):
            continue
        dst = f"{prefix}{os.path.basename(db_path)}{suffix}"
        with open(src, "rb") as fin, open(dst, "wb") as fout:
            shutil.copyfileobj(fin, fout, 1024 * 1024)
        if os.path.getsize(dst) != os.path.getsize(src):
            raise RuntimeError(f"备份文件长度不一致: {dst}")
        saved.append(dst)
    return saved
