"""交互式提示。"""
from . import ui


def choose_account(accounts, current_uid):
    if not accounts:
        return ""
    ui.print_section("可用账号")
    rows = [
        (
            str(index),
            label,
            str(count),
            "当前登录" if uid == current_uid else "",
        )
        for index, (uid, count, label) in enumerate(accounts, 1)
    ]
    ui.print_table(
        ["序号", "账号", "会话数", "说明"],
        rows,
        [6, 24, 8, 12],
    )
    default = next(
        (
            index
            for index, (uid, _count, _label) in enumerate(accounts, 1)
            if uid == current_uid
        ),
        1,
    )
    while True:
        prompt = f"请选择目标账号序号（直接回车 = {default}）: "
        raw = input(prompt).strip()
        if not raw:
            return accounts[default - 1][0]
        if raw.isdigit() and 1 <= int(raw) <= len(accounts):
            return accounts[int(raw) - 1][0]
        print("输入无效，请输入列表中的序号。")


def confirm_migration(target_label, total_sessions):
    ui.print_section("确认迁移")
    print(f"当前登录账号：{target_label}")
    print(f"会话总数：{total_sessions} 个")
    print(
        "确认后将自动关闭 Trae CN，完成归属改写后自动重新启动。"
    )
    answer = input("开始迁移？(Y/N): ").strip().lower()
    return answer in ("y", "yes", "是", "确认")
