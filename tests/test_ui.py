"""终端表格与宽度测试。"""
import contextlib
import io
import unittest

from trae_chat_share import ui


class UiTest(unittest.TestCase):
    def test_text_width(self):
        self.assertEqual(ui.text_width("abc"), 3)
        self.assertEqual(ui.text_width("中文"), 4)

    def test_truncate(self):
        self.assertEqual(ui.truncate("中文abc", 5), "中文…")

    def test_pad(self):
        self.assertEqual(ui.text_width(ui.pad("中", 4)), 4)

    def test_print_table(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            ui.print_table(
                ["账号", "会话数"],
                [("user-a", 3)],
                [10, 6],
            )
        lines = buffer.getvalue().splitlines()
        self.assertIn("账号", lines[0])
        self.assertIn("user-a", lines[2])

    def test_format_time_invalid(self):
        self.assertEqual(ui.format_time(None), "")
        self.assertEqual(ui.format_time("bad"), "")


if __name__ == "__main__":
    unittest.main()
