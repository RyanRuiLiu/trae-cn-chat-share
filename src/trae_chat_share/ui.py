"""终端显示辅助：宽度计算、表格、分隔线与时间格式。"""
import unicodedata
from datetime import datetime


def format_time(value):
    if not value:
        return ""
    try:
        stamp = datetime.fromtimestamp(int(value))
        return stamp.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError):
        return ""


def text_width(text):
    width = 0
    for char in str(text):
        wide = unicodedata.east_asian_width(char) in ("W", "F")
        width += 2 if wide else 1
    return width


def truncate(text, max_width):
    text = str(text)
    if max_width <= 0:
        return ""
    if text_width(text) <= max_width:
        return text
    limit = max_width - 1
    result = []
    width = 0
    for char in text:
        wide = unicodedata.east_asian_width(char) in ("W", "F")
        char_width = 2 if wide else 1
        if width + char_width > limit:
            break
        result.append(char)
        width += char_width
    return "".join(result) + "…"


def pad(text, width):
    text = truncate(text, width)
    return text + " " * max(0, width - text_width(text))


def print_header(title):
    line = "=" * 56
    print(line)
    print(title)
    print(line)


def print_section(title):
    print()
    print(f"【{title}】")


def print_table(headers, rows, max_widths=None):
    rows = [[str(cell) for cell in row] for row in rows]
    widths = []
    for index, header in enumerate(headers):
        width = text_width(header)
        for row in rows:
            width = max(width, text_width(row[index]))
        if max_widths and max_widths[index]:
            width = min(width, max_widths[index])
        widths.append(width)
    header_line = "  ".join(
        pad(header, widths[i]) for i, header in enumerate(headers)
    )
    print(header_line.rstrip())
    print("  ".join("-" * width for width in widths))
    for row in rows:
        line = "  ".join(
            pad(cell, widths[i]) for i, cell in enumerate(row)
        )
        print(line.rstrip())


def pause(message="按回车键返回菜单..."):
    try:
        input(message)
    except EOFError:
        pass
    print()
