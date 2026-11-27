"""会话导出：生成供 AI 阅读的 Markdown 文件。"""
import json
import os
import re
import sqlite3
from datetime import datetime

from .ui import format_time

REMINDER = re.compile(
    r"<system-reminder>.*?</system-reminder>", re.S
)
ANSWER = re.compile(
    r"User has answered your questions:.*?(?=\n\n|$)", re.S
)


def _session_blocks(conn, session_id):
    rows = conn.execute(
        "SELECT messages, created_at FROM history_v2 "
        "WHERE session_id = ? AND deleted_at = 0 "
        "ORDER BY created_at, id",
        (session_id,),
    ).fetchall()
    seen = set()
    blocks = []
    for messages, created_at in rows:
        try:
            data = json.loads(messages)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        stamp = format_time(created_at)
        for message in data.get("raw_messages", []):
            role = message.get("role")
            text = "\n".join(
                part.get("text", "")
                for part in message.get("content", [])
                if part.get("type") == "text"
            )
            text = REMINDER.sub("", text).strip()
            if role == "tool":
                match = ANSWER.search(text)
                if not match:
                    continue
                text = match.group(0).strip()
                role = "user-answer"
            elif role not in ("user", "assistant"):
                continue
            if not text:
                continue
            key = (role, text)
            if key in seen:
                continue
            seen.add(key)
            blocks.append(
                (created_at, f"### {role}（{stamp}）\n\n{text}\n")
            )
    blocks.sort(key=lambda item: item[0] or 0)
    return [block for _created, block in blocks]


def export_sessions(plain_db, out_dir):
    """导出全部会话，返回 (会话数, 消息数)。"""
    os.makedirs(out_dir, exist_ok=True)
    conn = sqlite3.connect(f"file:{plain_db}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT p.user_id, s.session_id, s.session_title, "
            "s.created_at, s.updated_at "
            "FROM chat_session s "
            "JOIN project p ON p.project_id = s.project_id "
            "WHERE COALESCE(s.deleted_at, 0) = 0 "
            "ORDER BY s.updated_at DESC, s.session_id"
        ).fetchall()
        index = [
            "# Trae CN 会话索引",
            "",
            f"导出时间：{datetime.now():%Y-%m-%d %H:%M:%S}",
            "",
            "| 序号 | 账号 | 更新时间 | 标题 | 文件 |",
            "| --- | --- | --- | --- | --- |",
        ]
        total_messages = 0
        for number, row in enumerate(rows, 1):
            uid, session_id, title, created_at, updated_at = row
            blocks = _session_blocks(conn, session_id)
            heading = (title or "未命名会话").replace("\n", " ")
            safe_title = heading.replace("|", "\\|")
            filename = f"{session_id}.md"
            lines = [
                f"# {heading}",
                "",
                f"- 账号：{uid}",
                f"- 会话：{session_id}",
                f"- 创建时间：{format_time(created_at)}",
                f"- 更新时间：{format_time(updated_at)}",
                f"- 消息数：{len(blocks)}",
                "",
                "---",
                "",
            ]
            lines.extend(blocks)
            path = os.path.join(out_dir, filename)
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines).rstrip() + "\n")
            index.append(
                f"| {number} | {uid} | "
                f"{format_time(updated_at)} | "
                f"{safe_title} | {filename} |"
            )
            total_messages += len(blocks)
        index += [
            "",
            f"共 {len(rows)} 个会话，{total_messages} 条消息。",
        ]
        index_path = os.path.join(out_dir, "index.md")
        with open(index_path, "w", encoding="utf-8") as f:
            f.write("\n".join(index) + "\n")
        return len(rows), total_messages
    finally:
        conn.close()
