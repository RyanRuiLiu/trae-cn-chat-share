"""交互式提示。"""
import base64
import json

from . import ui
from .constants import TOKEN_FILE


def token_uid():
    with open(TOKEN_FILE, "r", encoding="utf-8") as f:
        token = f.read().strip()
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    data = json.loads(base64.urlsafe_b64decode(payload))
    user = data.get("data") or {}
    return str(user.get("user_id") or user.get("id") or "")


def choose_account(accounts, current_uid):
    if not accounts:
        return ""
    ui.print_section("可用账号")
    rows = [
        (
            str(index),
            uid,
            str(count),
            "当前登录" if uid == current_uid else "",
        )
        for index, (uid, count) in enumerate(accounts, 1)
    ]
    ui.print_table(
        ["序号", "账号", "会话数", "说明"],
        rows,
        [6, 24, 8, 12],
    )
    default = next(
        (
            index
            for index, (uid, _count) in enumerate(accounts, 1)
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


def confirm_execution(target_uid, total_sessions):
    ui.print_section("确认操作")
    print(f"目标账号：{target_uid}")
    print(f"会话总数：{total_sessions} 个")
    print("执行将改写全部本地会话、产物与定时任务的归属账号。")
    answer = input("确认执行？(Y/N): ").strip().lower()
    return answer in ("y", "yes", "是", "确认")
