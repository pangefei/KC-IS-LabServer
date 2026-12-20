import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import files


LOCAL = {"alias": "local", "user": "example"}


class FileAccessTests(unittest.TestCase):
    def test_invalid_path_and_wrong_account_do_not_start_sftp(self):
        with patch("files.subprocess.Popen") as launch:
            for path in (None, "relative", "/bad\0name", "/\ud800", "/" + "a" * 4096):
                with self.assertRaises(files.FileAccessError) as error:
                    files.list_directory(LOCAL, None, path)
                self.assertEqual(error.exception.status, 400)
            for binding in (None, {}, {"alias": "local", "user": "different/nonexistent"}):
                with self.assertRaises(files.FileAccessError) as error:
                    files.list_directory(binding, None, "")
                self.assertEqual(error.exception.status, 403)
            launch.assert_not_called()

    def test_remote_session_uses_only_bound_identity_and_subsystem(self):
        config = Path("private/example_config")
        binding = {"user": "member", "alias": "member-lab3"}
        cmd, cwd = files._command(binding, config)
        self.assertIsNone(cwd)
        self.assertEqual(cmd[:3], ["ssh", "-F", str(config)])
        self.assertIn("-oControlPath=none", cmd)
        self.assertIn("-oBatchMode=yes", cmd)
        self.assertEqual(cmd[-5:], ["-l", "member", "-s", "member-lab3", "sftp"])

    def test_unusable_session_and_timeout(self):
        for program, status in (("pass", 502), ("import time; time.sleep(5)", 504)):
            command = [sys.executable, "-B", "-c", program]
            with patch("files._command", return_value=(command, None)), patch("files.TIMEOUT", 0.3):
                with self.assertRaises(files.FileAccessError) as error:
                    files.list_directory(LOCAL, None, "")
            self.assertEqual(error.exception.status, status)


@unittest.skipUnless(Path("/usr/lib/openssh/sftp-server").is_file(), "requires OpenSSH sftp-server")
class LocalSFTPTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        account = SimpleNamespace(pw_name=LOCAL["user"], pw_dir=str(self.home))
        account_patch = patch("files.pwd.getpwuid", return_value=account)
        account_patch.start()
        self.addCleanup(account_patch.stop)

    def test_home_metadata_links_and_literal_paths(self):
        subdir = self.home / "中文 目录\n!cmd * [a] $'\""
        subdir.mkdir()
        (self.home / "link").symlink_to(subdir)
        example = self.home / "example.txt"
        example.write_bytes(b"sample")
        result = files.list_directory(LOCAL, None, "")
        self.assertEqual(result["path"], str(self.home))
        self.assertEqual(result["home"], str(self.home))
        self.assertFalse(result["truncated"])
        self.assertEqual([row["type"] for row in result["entries"]], ["dir", "file", "link"])
        self.assertEqual(result["entries"][1], {
            "name": "example.txt", "type": "file", "size": 6, "mtime": int(example.stat().st_mtime),
        })
        for name in ("link", subdir.name):
            child = files.list_directory(LOCAL, None, str(self.home / name))
            self.assertEqual(child["path"], str(subdir))
            self.assertEqual(child["entries"], [])

    def test_limit_and_truncation(self):
        with patch("files.MAX_ENTRIES", 2):
            for i in range(3):
                (self.home / str(i)).touch()
                result = files.list_directory(LOCAL, None, "")
                self.assertEqual(result["truncated"], i == 2)
                self.assertLessEqual(len(result["entries"]), 2)

    def test_missing_and_non_directory(self):
        (self.home / "file").touch()
        for entry, code in (("file", 400), ("not-found", 404)):
            with self.assertRaises(files.FileAccessError) as error:
                files.list_directory(LOCAL, None, str(self.home / entry))
            self.assertEqual(error.exception.status, code)

    @unittest.skipIf(os.geteuid() == 0, "root bypasses file permissions")
    def test_unreadable_directory(self):
        denied = self.home / "denied"
        denied.mkdir(mode=0)
        self.addCleanup(denied.chmod, 0o700)
        with self.assertRaises(files.FileAccessError) as error:
            files.list_directory(LOCAL, None, str(denied))
        self.assertEqual(error.exception.status, 403)
