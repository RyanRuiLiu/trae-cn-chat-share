"""命令行入口。"""
import argparse
import os

from . import identity, keys, menu, operations, process, ui
from .constants import DEFAULT_DB, DEFAULT_KEY_FILE, EXPORT_DIR


def _resolve_key(db_path, key_file):
    if os.path.exists(key_file):
        try:
            key = keys.load_key(key_file)
            if keys.key_matches_db(key, db_path):
                return key
        except Exception:
            pass
    if process.trae_pids():
        return keys.capture_key(db_path, key_file)
    return None


def _locate(db_path, key_file, key):
    login = identity.login_info()
    print(f"数据库路径：{db_path}")
    size = os.path.getsize(db_path) / 1024 / 1024
    print(f"数据库大小：{size:.1f} MB")
    for suffix, label in (("-wal", "WAL"), ("-shm", "SHM")):
        path = db_path + suffix
        if os.path.exists(path):
            print(f"{label}：{path}（{os.path.getsize(path)} 字节）")
        else:
            print(f"{label}：不存在")
    state = "可用" if key else "不可用"
    print(f"密钥文件：{key_file}（{state}）")
    if login["uid"]:
        name = login["name"] or login["uid"]
        print(f"当前登录：{name}（{login['uid']}）")
    else:
        print("当前登录：未知")
    pids = process.trae_pids()
    if pids:
        pid_text = ", ".join(str(pid) for pid in pids)
        print(f"Trae CN：运行中，PID {pid_text}")
    else:
        print("Trae CN：未运行")
    print(f"导出目录：{EXPORT_DIR}")
    if not key:
        print("账号概览：密钥不可用，已跳过")
        return 0
    accounts, total, info, current, _name, _contexts = (
        operations.account_overview(db_path, key)
    )
    ui.print_section("账号概览")
    table_rows = [
        (label, count, "当前登录" if uid == current else "")
        for uid, count, label in accounts
    ]
    ui.print_table(
        ["账号", "会话数", "说明"], table_rows, [24, 8, 12]
    )
    print(f"会话总数：{total}")
    if info["wal_frames"]:
        print(f"WAL 合并：{info['wal_frames']} 帧")
    if info["wal_ignored"]:
        print(f"忽略的 WAL 帧：{info['wal_ignored']}")
    if info["unwritten_pages"]:
        print(
            f"未写入页：{len(info['unwritten_pages'])} 个（全零）"
        )
    return 0


def _list_sessions(db_path, key):
    rows = operations.session_list(db_path, key)
    print("账号名\t账号UID\t会话ID\t更新时间\t标题")
    for uid, name, session_id, title, _created, updated in rows:
        updated_text = ui.format_time(updated)
        print(
            f"{name or uid}\t{uid}\t{session_id}\t"
            f"{updated_text}\t{title or ''}"
        )
    return 0


def _export_sessions(db_path, key, out_dir):
    count, messages = operations.export_all(db_path, key, out_dir)
    print(
        f"已导出 {count} 个会话、{messages} 条消息：{out_dir}"
    )
    print(f"索引文件：{os.path.join(out_dir, 'index.md')}")
    return 0


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="trae-cn-chat-share",
        description="Trae CN 聊天记录跨账号共享工具",
    )
    parser.add_argument(
        "--db", default=DEFAULT_DB, help="加密数据库路径"
    )
    parser.add_argument(
        "-k",
        "--key-file",
        default=DEFAULT_KEY_FILE,
        help="密钥文件路径",
    )
    parser.add_argument(
        "--uid", help="目标账号 uid（默认取当前登录令牌）"
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="打开交互式主菜单",
    )
    parser.add_argument(
        "--backup", action="store_true", help="改写前备份数据库文件"
    )
    parser.add_argument(
        "--wait-exit",
        type=int,
        default=300,
        help="等待 Trae CN 退出的秒数",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--dry-run", action="store_true", help="仅输出当前归属分布"
    )
    modes.add_argument(
        "--locate",
        action="store_true",
        help="输出数据库位置与账号概览",
    )
    modes.add_argument(
        "--list",
        action="store_true",
        help="列出全部会话（制表符分隔）",
    )
    modes.add_argument(
        "--export",
        nargs="?",
        const=EXPORT_DIR,
        metavar="DIR",
        help="导出全部会话为 Markdown",
    )
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    db_path = os.path.abspath(args.db)
    if not os.path.exists(db_path):
        print(f"[!] 数据库不存在: {db_path}")
        return 1

    key = _resolve_key(db_path, args.key_file)
    if args.locate:
        return _locate(db_path, args.key_file, key)
    if key is None:
        print(
            "[!] 无法获取数据库密钥。请先启动 Trae CN 后重新运行，"
            "或使用 -k 指定密钥文件"
        )
        return 1

    if args.dry_run:
        report, info = operations.ownership(db_path, key)
        print(f"[+] 数据库：{db_path}")
        print(
            f"[+] 快照：{info['pages']} 页，"
            f"WAL 合并 {info['wal_frames']} 帧"
        )
        print("[+] 当前归属分布:")
        for table, rows in report.items():
            detail = (
                ", ".join(
                    f"{uid}: {count}" for uid, count in rows
                )
                or "无数据"
            )
            print(f"  {table}: {detail}")
        return 0
    if args.list:
        return _list_sessions(db_path, key)
    if args.export is not None:
        return _export_sessions(
            db_path, key, os.path.abspath(args.export)
        )

    if args.interactive:
        return menu.run(
            db_path,
            args.key_file,
            key,
            preset_uid=(args.uid or "").strip(),
            backup=args.backup,
            wait_exit=args.wait_exit,
        )

    login = identity.login_info()
    target_uid = (args.uid or "").strip() or login["uid"]
    if not target_uid:
        print(
            "[!] 无法识别当前登录账号，请使用 --uid 指定"
        )
        return 1
    return operations.switch_owner(
        db_path,
        key,
        target_uid,
        backup=args.backup,
        wait_exit=args.wait_exit,
    )
