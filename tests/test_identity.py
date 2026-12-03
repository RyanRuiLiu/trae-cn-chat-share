"""账号身份解析测试。"""
import os
import tempfile
import unittest

from trae_chat_share import identity

OLD_UID = "1111222233334444"
NEW_UID = "5555666677778888"


class IdentityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        directory = os.path.join(self.root, "20261203T120000")
        os.makedirs(directory)
        log = os.path.join(directory, "main.log")
        with open(log, "w", encoding="utf-8") as f:
            f.write(
                '2026-12-03T12:00:00 [info] [updateUserInfo] '
                f'{{"token":"x","userId":"{OLD_UID}"}}\n'
            )
            f.write(
                "2026-12-03T12:00:01 [info] [getUserInfo] "
                f'response success {{"Result":{{"UserID":"{NEW_UID}",'
                '"ScreenName":"Tester","UIDFusionInfo":{'
                f'"OldUID":"{OLD_UID}","NewUID":"{NEW_UID}"}}}}}} '
                "extra\n"
            )

    def tearDown(self):
        self.tmp.cleanup()

    def test_login_info(self):
        info = identity.login_info(self.root)
        self.assertEqual(info["uid"], OLD_UID)
        self.assertEqual(info["name"], "Tester")
        self.assertEqual(info["new_uid"], NEW_UID)
        self.assertEqual(info["old_uid"], OLD_UID)

    def test_account_names(self):
        names = identity.account_names(self.root)
        self.assertEqual(names[OLD_UID], "Tester")
        self.assertEqual(names[NEW_UID], "Tester")

    def test_canonical_uid(self):
        aliases = {NEW_UID: OLD_UID}
        self.assertEqual(
            identity.canonical_uid(NEW_UID, aliases), OLD_UID
        )
        self.assertEqual(
            identity.canonical_uid(OLD_UID, aliases), OLD_UID
        )

    def test_account_label(self):
        self.assertEqual(
            identity.account_label(OLD_UID, "Tester", True),
            "Tester（4444）",
        )
        self.assertEqual(
            identity.account_label(OLD_UID, "", True), OLD_UID
        )


if __name__ == "__main__":
    unittest.main()
