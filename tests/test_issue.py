"""用临时套接字、一次性测试密钥和模拟账号验证开通与交付。"""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import issue
import provision
from users import Problem


class IssueTests(unittest.TestCase):
    def exchange(self, code, uid=None):
        client, server = socket.socketpair()
        with client, server:
            client.sendall((code + "\n").encode())
            return issue.issue(server, os.getuid() if uid is None else uid, "one-use", "student", 4)

    def test_bad_approval_never_generates_key_or_creates_account(self):
        with patch("issue.make_key") as generate, patch("issue.create_account") as create:
            for code, uid in [("wrong", None), ("one-use", os.getuid() + 1)]:
                with self.assertRaises(issue.HostError):
                    self.exchange(code, uid)
            generate.assert_not_called()
            create.assert_not_called()

    def test_socket_target_is_limited_to_new_linux_name_and_lab_hosts(self):
        for host, name in [(1, "student"), (2.0, "student"), (3, "../test"), (4, "student\n")]:
            with self.assertRaises(issue.HostError):
                issue.socket_path(host, name)

    @unittest.skipUnless(Path("/usr/bin/ssh-keygen").exists(), "需要 OpenSSH")
    def test_disposable_ed25519_download_matches_public_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = issue.make_key
            with patch("issue.make_key", side_effect=lambda n, h: real(n, h, tmp)), \
                    patch("issue.create_account") as create:
                result = self.exchange("one-use")
            self.assertEqual(list(Path(tmp).iterdir()), [])
            with patch("provision.subprocess.run") as run:
                run.return_value.stdout = json.dumps(result)
                data = provision.provision("lab4", "/test/config", 4, "student", "one-use")
                args, kwargs = run.call_args
                self.assertIn("StrictHostKeyChecking=yes", args[0])
                self.assertNotIn("one-use", " ".join(args[0]))
                self.assertEqual(json.loads(kwargs["input"])["approval"], "one-use")
            self.assertEqual(data["filename"], "student_machine4.pem")
            with tempfile.NamedTemporaryFile(mode="w", dir=tmp) as file:
                file.write(data["private_key"])
                file.flush()
                public = subprocess.check_output(["/usr/bin/ssh-keygen", "-y", "-P", "", "-f", file.name],
                                                 text=True)
            create.assert_called_once_with("student", " ".join(public.split()[:2]))
            actual = subprocess.check_output(["/usr/bin/ssh-keygen", "-lf", "-", "-E", "sha256"],
                                             text=True, input=public)
            self.assertEqual(data["fingerprint"], actual.split()[1])

    def test_unavailable_or_incomplete_result_has_no_secret(self):
        with patch("provision.subprocess.run") as run:
            for reply in ["not-json", '{"private_key":"sensitive"}', '{"error":"尚未授权"}']:
                run.return_value.stdout = reply
                with self.assertRaises(Problem) as error:
                    provision.provision("local", None, 2, "student", "one-use")
                self.assertNotIn("sensitive", str(error.exception))
                self.assertEqual(run.call_args.args[0][0], "/usr/bin/python3")
            run.side_effect = subprocess.TimeoutExpired(["test"], 1)
            with self.assertRaisesRegex(Problem, "核实账号"):
                provision.provision("local", None, 2, "student", "one-use")
