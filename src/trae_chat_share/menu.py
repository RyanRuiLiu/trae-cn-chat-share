"""交互式主菜单。"""
import os
import sys

from . import interactive, operations, process, ui
from .constants import EXPORT_DIR


def _account_table(rows, current_uid):
    return [
        (uid, count, "当前登录" if uid == current_uid else "")
        for uid, count in rows
    ]


def _session_table(rows):
    return [
        (str(index), uid, ui.format_time(updated), title or "")
        for index, (uid, _sid, title, _created, updated)
        in enumerate(rows, 1)
    ]


def _print_dashboard(db_path, key_file, current_uid):
    pids = process.trae_pids()
    size = os.path.getsize(db_path) / 1024 / 1024
    state = "运行中" if pids else "未运行"
    ui.print_header(
        "Trae CN 聊天记录共享工具（trae-cn-chat-share）"
    )
    print(f"数据库：{db_path}")
    print(f"大小：{size:.1f} MB    Trae CN：{state}")
    print(f"当前登录账号：{current_uid or '未知'}")
    print(f"密钥文件：{key_file}")
    print("-" * 56)
    print(" 1  查看账号与会话概览")
    print(" 2  列出全部会话")
    print(" 3  导出全部会话（Markdown）")
    print(" 4  切换共享账号（需关闭 Trae CN）")
    print(" 0  退出")
    print("-" * 56)


def _show_overview(db_path, key, current_uid):
    print("[*] 正在读取数据库...")
    rows, total, info = operations.account_overview(
        db_path, key, current_uid
    )
    ui.print_section("账号概览")
    ui.print_table(
        ["账号", "会话数", "说明"],
        _account_table(rows, current_uid),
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


def _switch(
    db_path,
    key,
    current_uid,
    preset_uid,
    backup,
    wait_exit,
):
    print("[*] 正在读取数据库...")
    rows, total, _info = operations.account_overview(
        db_path, key, current_uid
    )
    if len(rows) == 1 and rows[0][0] == current_uid:
        print(
            f"当前全部会话已归属账号 {current_uid}，无需切换。"
        )
        ui.pause()
        return 0
    target_uid = (
        preset_uid
        or interactive.choose_account(rows, current_uid)
    )
    if not target_uid:
        print("[!] 未选择目标账号")
        ui.pause()
        return 0
    if not interactive.confirm_execution(target_uid, total):
        print("已取消。")
        ui.pause()
        return 0
    code = operations.switch_owner(
        db_path,
        key,
        target_uid,
        backup=backup,
        wait_exit=wait_exit,
    )
    if code == 0:
        print()
        print(
            "请重新打开 Trae CN，"
            "登录目标账号后即可看到全部聊天记录。"
        )
        ui.pause("按回车键退出...")
    else:
        ui.pause()
    return code


def run(
    db_path,
    key_file,
    key,
    preset_uid="",
    backup=False,
    wait_exit=300,
):
    current_uid = ""
    try:
        current_uid = interactive.token_uid()
    except Exception:
        current_uid = ""

    while True:
        _print_dashboard(db_path, key_file, current_uid)
        try:
            choice = input("请选择操作（0-4）: ").strip()
        except EOFError:
            print()
            return 0

        if choice in ("0", "q", "Q"):
            return 0
        if choice == "1":
            _show_overview(db_path, key, current_uid)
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
                current_uid,
                preset_uid,
                backup,
                wait_exit,
            )
        else:
            print("输入无效，请输入 0-4。")
