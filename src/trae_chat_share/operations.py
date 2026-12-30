"""高层操作：概览、会话、导出与归属切换。"""
import os
import sqlite3
from datetime import datetime

from . import database, export, identity, process
from .constants import DEFAULT_DB, PROJECT_ROOT


def account_overview(db_path, key):
    """返回账号列表、会话总数、快照信息、当前账号与大上下文会话。"""
    login = identity.login_info()
    names = identity.account_names()
    with database.snapshot_database(db_path, key) as (plain, info):
        conn = sqlite3.connect(f"file:{plain}?mode=ro", uri=True)
        try:
            raw_rows = database.account_rows(conn)
            aliases = database.uid_aliases(conn)
            contexts = database.session_context_tokens(conn)
            total = conn.execute(
                "SELECT COUNT(*) FROM chat_session "
                "WHERE COALESCE(deleted_at, 0) = 0"
            ).fetchone()[0]
        finally:
            conn.close()

    merged = {}
    for uid, count in raw_rows:
        canonical = identity.canonical_uid(uid, aliases)
        merged[canonical] = merged.get(canonical, 0) + count
    current = ""
    if login["uid"]:
        current = identity.canonical_uid(login["uid"], aliases)
        if current not in merged:
            merged[current] = 0

    duplicate_names = {}
    for uid in merged:
        name = names.get(uid, "")
        duplicate_names[name] = duplicate_names.get(name, 0) + 1
    accounts = []
    for uid, count in merged.items():
        name = names.get(uid, "")
        label = identity.account_label(
            uid, name, duplicate_names.get(name, 0) > 1
        )
        accounts.append((uid, count, label))
    accounts.sort(
        key=lambda item: (item[0] != current, -item[1], item[0])
    )

    labeled_contexts = []
    for session_id, title, uid, tokens in contexts:
        canonical = identity.canonical_uid(uid, aliases)
        name = names.get(canonical, "")
        labeled_contexts.append(
            (session_id, title, name or canonical, tokens)
        )
    return (
        accounts,
        total,
        info,
        current,
        login["name"],
        labeled_contexts,
    )


def session_list(db_path, key):
    names = identity.account_names()
    with database.snapshot_database(db_path, key) as (plain, _info):
        conn = sqlite3.connect(f"file:{plain}?mode=ro", uri=True)
        try:
            raw_rows = database.session_rows(conn)
            aliases = database.uid_aliases(conn)
        finally:
            conn.close()
    rows = []
    for uid, session_id, title, created, updated in raw_rows:
        canonical = identity.canonical_uid(uid, aliases)
        rows.append(
            (
                canonical,
                names.get(canonical, ""),
                session_id,
                title,
                created,
                updated,
            )
        )
    return rows


def ownership(db_path, key):
    with database.snapshot_database(db_path, key) as (plain, info):
        conn = sqlite3.connect(f"file:{plain}?mode=ro", uri=True)
        try:
            report = database.ownership_report(conn)
        finally:
            conn.close()
    return report, info


def export_all(db_path, key, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    with database.snapshot_database(db_path, key) as (plain, _info):
        return export.export_sessions(plain, out_dir)


def _print_report(title, report):
    print(title)
    for table, rows in report.items():
        detail = (
            ", ".join(f"{uid}: {count}" for uid, count in rows)
            or "无数据"
        )
        print(f"  {table}: {detail}")


def _remove_sidecars(db_path):
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = db_path + suffix
        if not os.path.exists(sidecar):
            continue
        try:
            os.remove(sidecar)
        except OSError as exc:
            print(f"[!] 无法删除 {sidecar}: {exc}")


def switch_owner(
    db_path,
    key,
    target_uid,
    backup=False,
    wait_exit=300,
    auto_close=False,
):
    """关闭应用、可选备份、改写归属并写回。返回 0 表示成功。"""
    same_as_default = os.path.normcase(
        os.path.abspath(db_path)
    ) == os.path.normcase(os.path.abspath(DEFAULT_DB))
    if same_as_default and process.trae_pids():
        closed = False
        if auto_close:
            print("[*] 正在自动关闭 Trae CN...")
            closed = process.close_trae(60)
        if not closed:
            print(
                "[!] 请手动关闭 Trae CN，"
                "工具会在退出后继续。"
            )
            print(
                f"    最长等待 {wait_exit} 秒；"
                "请在独立窗口运行本工具。"
            )
            try:
                process.wait_for_exit(wait_exit)
            except TimeoutError as exc:
                print(f"[!] {exc}")
                return 1
        print("[+] Trae CN 已退出")

    if backup:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        prefix = os.path.join(PROJECT_ROOT, f"backup_{stamp}_")
        saved = database.backup_database(db_path, prefix)
        print("[+] 已备份原始文件：")
        for path in saved:
            print(f"    {path}")

    with database.snapshot_database(db_path, key) as (plain, info):
        print(f"[+] 数据库：{db_path}")
        print(f"[+] 目标账号：{target_uid}")
        summary = f"[+] 主库解密完成：{info['pages']} 页"
        if info["wal_frames"]:
            summary += f"，WAL 合并 {info['wal_frames']} 帧"
        print(summary)
        if info["wal_ignored"]:
            print(
                f"[!] WAL 有 {info['wal_ignored']} 帧无法校验，"
                "已按 SQLite 规则忽略"
            )
        if info["unwritten_pages"]:
            print(
                f"[!] 数据库含 {len(info['unwritten_pages'])} 个"
                "未写入页（全零），已按空页继续"
            )

        conn = sqlite3.connect(plain)
        try:
            before, after, changed, migrated = (
                database.rewrite_ownership(conn, target_uid)
            )
        finally:
            conn.close()
        _print_report("[+] 改写前归属:", before)
        _print_report("[+] 改写后归属:", after)
        for table, count in changed.items():
            print(f"    {table}: 更新 {count} 行")

        encrypted = db_path + ".share_new"
        try:
            database.encrypt_database(
                plain, encrypted, key, info["salt"]
            )
            print("[+] 重新加密完成，开始校验...")
            database.verify_encrypted(encrypted, key, info["salt"])
            check_plain = os.path.join(
                os.path.dirname(plain), "check.db"
            )
            database.decrypt_database(encrypted, check_plain, key)
            uri = f"file:{check_plain}?mode=ro"
            check_conn = sqlite3.connect(uri, uri=True)
            try:
                database.check_database(check_conn)
                checks, orphans = database.verify_ownership(
                    check_conn, target_uid, migrated
                )
            finally:
                check_conn.close()
            parts = [
                f"{name} {owned}/{total}"
                for name, (owned, total) in checks.items()
            ]
            print("[+] 归属校验通过：" + "，".join(parts))
            if orphans:
                print(
                    f"[!] 存在 {orphans} 个孤立会话（无项目），"
                    "未纳入可见列表"
                )
            os.replace(encrypted, db_path)
        finally:
            if os.path.exists(encrypted):
                os.remove(encrypted)
        _remove_sidecars(db_path)

    print(
        "[+] 写入完成。重新启动 Trae CN 后，"
        "目标账号可以看到全部本地聊天记录。"
    )
    print(
        "[*] 切换回另一账号时，登录该账号后退出应用"
        "并再次运行本工具。"
    )
    return 0
