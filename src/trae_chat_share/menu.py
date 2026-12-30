"""交互式主菜单。"""
import os
import sys

from . import identity, interactive, operations, process, ui
from .constants import EXPORT_DIR, LARGE_CONTEXT_TOKENS


def _account_table(accounts, current_uid):
    return [
        (
            str(index),
            label,
            str(count),
            "当前登录" if uid == current_uid else "",
        )
        for index, (uid, count, label) in enumerate(accounts, 1)
    ]


def _session_table(rows):
    return [
        (
            str(index),
            name or uid,
            ui.format_time(updated),
            title or "",
        )
        for index, (uid, name, _sid, title, _created, updated)
        in enumerate(rows, 1)
    ]


def _login_label(login):
    return login["name"] or login["uid"] or "未知"


def _print_dashboard(db_path, key_file, login):
    pids = process.trae_pids()
    size = os.path.getsize(db_path) / 1024 / 1024
    state = "运行中" if pids else "未运行"
    ui.print_header(
        "Trae CN 聊天记录共享工具（trae-cn-chat-share）"
    )
    print(f"数据库：{db_path}")
    print(f"大小：{size:.1f} MB    Trae CN：{state}")
    print(f"当前登录账号：{_login_label(login)}")
    print(f"密钥文件：{key_file}")
    print("-" * 56)
    print(" 1  查看账号与会话概览")
    print(" 2  列出全部会话")
    print(" 3  导出全部会话（Markdown）")
    print(" 4  迁移到当前账号并重启 Trae CN")
    print(" 0  退出")
    print("-" * 56)


def _show_overview(db_path, key):
    print("[*] 正在读取数据库...")
    accounts, total, info, current, _name, _contexts = (
        operations.account_overview(db_path, key)
    )
    ui.print_section("账号概览")
    ui.print_table(
        ["账号", "会话数", "说明"],
        _account_table(accounts, current),
        [24, 8, 12],
    )
    print(f"会话总数：{total}")
    if info["wal_frames"]:
        print(f"WAL 合并：{info['wal_frames']} 帧")
    if info["wal_ignored"]:
        print(
            "提示：应用运行期间读取，"
            f"忽略 {info['wal_ignored']} 个 WAL 尾帧"
        )
    if info["unwritten_pages"]:
        page_list = ", ".join(
            str(pgno) for pgno in info["unwritten_pages"][:5]
        )
        print(
            f"提示：{len(info['unwritten_pages'])} 个未写入页"
            f"（全零）已按空页继续：{page_list}"
        )


def _show_sessions(db_path, key):
    print("[*] 正在读取数据库...")
    rows = operations.session_list(db_path, key)
    ui.print_section(f"会话列表（共 {len(rows)} 个）")
    ui.print_table(
        ["序号", "账号", "更新时间", "标题"],
        _session_table(rows),
        [6, 20, 20, 44],
    )


def _export(db_path, key):
    raw = input(f"导出目录（直接回车 = {EXPORT_DIR}）: ").strip()
    out_dir = os.path.abspath(raw) if raw else EXPORT_DIR
    print("[*] 正在导出...")
    count, messages = operations.export_all(db_path, key, out_dir)
    ui.print_section("导出完成")
    print(f"会话：{count} 个")
    print(f"消息：{messages} 条")
    print(f"目录：{out_dir}")
    print(f"索引：{os.path.join(out_dir, 'index.md')}")
    if sys.stdout.isatty():
        try:
            os.startfile(out_dir)
        except OSError:
            pass


def _context_warning(contexts):
    large = [
        item
        for item in contexts
        if item[3] >= LARGE_CONTEXT_TOKENS
    ]
    if not large:
        return
    print()
    print(
        "[!] 以下会话上下文较大，切换后首次继续对话"
        "会重新处理完整上下文："
    )
    for _sid, title, _label, tokens in large[:5]:
        print(f"      {tokens / 10000:.1f} 万 tokens  {title}")
    print(
        "    这会产生明显高于原账号的 token 消耗；"
        "新建会话不受影响。"
    )
    print("    如需保留原文，可先使用选项 3 导出会话。")


def _switch(
    db_path,
    key,
    preset_uid,
    backup,
    wait_exit,
):
    print("[*] 正在读取数据库...")
    accounts, total, _info, current, current_name, contexts = (
        operations.account_overview(db_path, key)
    )
    target_uid = current
    target_label = ""
    if target_uid:
        target_label = next(
            (
                label
                for uid, _count, label in accounts
                if uid == target_uid
            ),
            current_name or target_uid,
        )
    if preset_uid:
        target_uid = preset_uid
        target_label = next(
            (
                label
                for uid, _count, label in accounts
                if uid == preset_uid
            ),
            preset_uid,
        )
    if not target_uid:
        target_uid = interactive.choose_account(accounts, current)
        if not target_uid:
            print("[!] 未选择目标账号")
            ui.pause()
            return 0
        target_label = next(
            (
                label
                for uid, _count, label in accounts
                if uid == target_uid
            ),
            target_uid,
        )
    if len(accounts) == 1 and accounts[0][0] == target_uid:
        print(
            f"当前全部会话已归属账号 {target_label}，无需迁移。"
        )
        ui.pause()
        return 0
    _context_warning(contexts)
    if not interactive.confirm_migration(target_label, total):
        print("已取消。")
        ui.pause()
        return 0
    code = operations.switch_owner(
        db_path,
        key,
        target_uid,
        backup=backup,
        wait_exit=wait_exit,
        auto_close=True,
    )
    if code != 0:
        ui.pause()
        return code
    if target_uid == current:
        print("[+] 正在重新启动 Trae CN...")
        if process.launch_trae():
            print("[+] 已启动 Trae CN。")
        else:
            print("[!] 未找到 Trae CN 可执行文件，请手动启动。")
    else:
        print("请重新登录目标账号后手动启动 Trae CN。")
    return code


def run(
    db_path,
    key_file,
    key,
    preset_uid="",
    backup=False,
    wait_exit=300,
):
    login = identity.login_info()

    while True:
        _print_dashboard(db_path, key_file, login)
        try:
            choice = input("请选择操作（0-4）: ").strip()
        except EOFError:
            print()
            return 0

        if choice in ("0", "q", "Q"):
            return 0
        if choice == "1":
            _show_overview(db_path, key)
            ui.pause()
        elif choice == "2":
            _show_sessions(db_path, key)
            ui.pause()
        elif choice == "3":
            _export(db_path, key)
            ui.pause()
        elif choice == "4":
            return _switch(
                db_path,
                key,
                preset_uid,
                backup,
                wait_exit,
            )
        else:
            print("输入无效，请输入 0-4。")
