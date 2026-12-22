"""仅在临时目录模拟账号和系统命令，不需要也不请求特权。"""
import base64
import os
from pathlib import Path
from types import SimpleNamespace
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import host_accounts as hosts

KEY = "ssh-ed25519 " + base64.b64encode(b"\0\0\0\x0bssh-ed25519\0\0\0\x20" + bytes(range(32))).decode()
POLICY = """pubkeyauthentication yes
pubkeyacceptedalgorithms ssh-rsa,ssh-ed25519
authenticationmethods any
passwordauthentication no
kbdinteractiveauthentication no
hostbasedauthentication no
gssapiauthentication no
permitemptypasswords no
authorizedkeysfile .ssh/authorized_keys .ssh/authorized_keys2
"""


class HostAccountTests(unittest.TestCase):
    def mock(self, target, attr, **kwargs):
        mocked = patch.object(target, attr, **kwargs)
        self.addCleanup(mocked.stop)
        return mocked.start()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name)
        self.home = self.parent / "student"
        self.keys = self.home / ".ssh" / "authorized_keys"
        self.policy = POLICY
        self.created = False
        self.groups = {"docker": 105, "conda": 109, "users": 100}
        self.membership = [1235, 100]
        self.account = SimpleNamespace(pw_uid=1234, pw_gid=1235, pw_dir=str(self.home))
        self.run = self.mock(subprocess, "run", side_effect=self.command)
        self.chown = self.mock(os, "fchown")
        self.mock(hosts, "HOME", new=self.parent)
        self.mock(hosts, "SKEL", new=self.parent / "skel")
        self.mock(hosts.platform, "freedesktop_os_release", return_value={"ID": "ubuntu", "VERSION_ID": "24.04"})
        self.mock(os, "geteuid", return_value=0)
        self.mock(os, "getgrouplist", return_value=self.membership)
        self.mock(hosts.pwd, "getpwnam", side_effect=self.user)
        self.mock(hosts.grp, "getgrnam", side_effect=self.group)
        self.mock(hosts, "DOCKER", new=SimpleNamespace(is_socket=lambda: True))
        self.mock(hosts, "CONDA", new=SimpleNamespace(is_file=lambda: True))
        self.mock(os, "fstat", return_value=SimpleNamespace(st_uid=0))
        lstat = Path.lstat

        def owners(path):
            info = lstat(path)
            uid, gid = (1234, 1235) if path == self.home else (0, 0)
            return SimpleNamespace(st_mode=info.st_mode, st_uid=uid, st_gid=gid)

        self.mock(Path, "lstat", new=owners)

    def user(self, name):
        if self.created:
            return self.account
        raise KeyError(name)

    def group(self, name):
        return SimpleNamespace(gr_gid=self.groups[name], gr_mem=[])

    def command(self, args, **kwargs):
        self.assertFalse(self.keys.is_file())
        self.assertFalse(kwargs.get("shell"))
        self.assertTrue(Path(args[0]).is_absolute())
        command = Path(args[0]).name
        output = ""
        if command == "sshd":
            self.assertEqual(args[1:], ["-T", "-C", "user=student"])
            output = self.policy
        elif command == "adduser":
            self.assertIn("--disabled-password", args)
            self.membership[:] = [1235, 100]
            self.created = True
            self.groups["student"] = 1235
            self.home.mkdir()
            self.home.chmod(0o777)
        elif command == "usermod":
            self.membership.extend([105, 109])
            self.assertEqual(args[1:], ["-a", "-G", "docker,conda", "-p", "NP", "student"])
        elif command == "getent":
            self.assertEqual(args[1:], ["shadow", "student"])
            output = "student:NP:12345::::::\n"
        else:
            self.assertEqual(command, "test")
            self.assertEqual(kwargs["extra_groups"], [105, 109])
            self.assertEqual((kwargs["user"], kwargs["group"]), (1234, 1235) if self.created else (65534, 65534))
        return SimpleNamespace(stdout=output.encode())

    def create(self):
        return hosts.create_account("student", KEY + "\n")

    def test_success(self):
        self.assertIsNone(self.create())
        self.assertEqual(self.keys.read_text(), KEY + "\n")
        for path, mode in [(self.home, 0o755), (self.keys.parent, 0o700), (self.keys, 0o600)]:
            self.assertEqual(path.stat().st_mode & 0o777, mode)
        self.assertEqual([c.args[1:] for c in self.chown.call_args_list], [(1234, 1235)] * 2)
        checks = [c.kwargs["user"] for c in self.run.call_args_list if c.args[0][0] == "/usr/bin/test"]
        self.assertEqual(checks, [65534] * 3 + [1234] * 3)

    def test_publickey_policy_alone_is_sufficient(self):
        self.policy = POLICY.replace("any", "publickey").replace("passwordauthentication no", "passwordauthentication yes")
        self.create()

    def test_input(self):
        self.assertEqual(hosts.validate_name("a0_-"), "a0_-")
        self.assertEqual(hosts.validate_name("a" * 32), "a" * 32)
        for name in [None, "", "A", "-name", "a.b", "student\n", "a" * 33, "中文", "../test"]:
            with self.assertRaises(hosts.HostError):
                hosts.create_account(name, KEY)
        for key in [None, "ssh-ed25519 " + "A" * 68, KEY + " comment", KEY + "\n" + KEY, KEY + "\r\n"]:
            with self.assertRaises(hosts.HostError):
                hosts.create_account("student", key)
        self.run.assert_not_called()

    def test_existing_names_home_or_symlink(self):
        self.created = True
        with self.assertRaisesRegex(hosts.HostError, "已存在"):
            self.create()
        self.created = False
        self.groups["student"] = 1235
        with self.assertRaisesRegex(hosts.HostError, "已存在"):
            self.create()
        del self.groups["student"]
        self.home.mkdir()
        with self.assertRaisesRegex(hosts.HostError, "已存在"):
            self.create()
        self.home.rmdir()
        self.home.symlink_to(self.parent / "missing")
        with self.assertRaisesRegex(hosts.HostError, "已存在"):
            self.create()
        self.run.assert_not_called()

    def test_unsafe_ssh_rejected_before_adduser(self):
        for source, replacement in [("authenticationmethods any", "authenticationmethods publickey,password"),
                                    ("pubkeyauthentication yes", "pubkeyauthentication no"),
                                    ("ssh-ed25519", "other"), (".ssh/authorized_keys", "/etc/keys"),
                                    ("passwordauthentication no", "passwordauthentication yes"),
                                    ("kbdinteractiveauthentication no", "kbdinteractiveauthentication yes"),
                                    ("hostbasedauthentication no", "hostbasedauthentication yes"),
                                    ("gssapiauthentication no", "gssapiauthentication yes")]:
            self.policy = POLICY.replace(source, replacement)
            with self.assertRaisesRegex(hosts.HostError, "SSH"):
                self.create()
        self.assertFalse(self.created)

    def test_missing_group(self):
        del self.groups["conda"]
        with self.assertRaisesRegex(hosts.HostError, "缺少"):
            self.create()
        self.run.assert_not_called()

    def test_template_ssh_config_rejected_before_adduser(self):
        (hosts.SKEL / ".ssh").mkdir(parents=True)
        with self.assertRaisesRegex(hosts.HostError, "模板"):
            self.create()
        self.run.assert_not_called()

    def test_preflight_denied(self):
        def denied(args, **kwargs):
            if args[1] == "-x":
                raise subprocess.CalledProcessError(1, args, stderr=b"private")
            return self.command(args, **kwargs)

        self.run.side_effect = denied
        with self.assertRaisesRegex(hosts.HostError, "Conda") as exc:
            self.create()
        self.assertFalse(self.created)
        self.assertNotIn("private", str(exc.exception))

    def test_account_mismatch(self):
        self.account.pw_gid = 1236
        with self.assertRaisesRegex(hosts.HostError, "个人用户组.*人工核查"):
            self.create()
        self.assertFalse(self.keys.exists())

    def test_inherited_ssh_config_is_never_replaced(self):
        def inherited(args, **kwargs):
            result = self.command(args, **kwargs)
            if args[0].endswith("adduser"):
                self.keys.parent.mkdir()
                self.keys.write_text("existing")
            return result

        self.run.side_effect = inherited
        with self.assertRaisesRegex(hosts.HostError, "拒绝覆盖.*人工核查"):
            self.create()
        self.assertEqual(self.keys.read_text(), "existing")

    def test_unexpected_groups(self):
        os.getgrouplist.side_effect = [[1235, 100, 27]]
        with self.assertRaisesRegex(hosts.HostError, "附加组.*人工核查"):
            self.create()
        self.assertFalse(self.keys.exists())
        self.assertFalse(any(c.args[0][0].endswith("usermod") for c in self.run.call_args_list))

    def test_partial_failure_preserves_account_and_withholds_key(self):
        for command in ("/usr/bin/getent", "/usr/sbin/sshd", "/usr/bin/test"):
            with self.subTest(command=command):
                def fail(args, **kwargs):
                    if self.created and args[0] == command:
                        raise subprocess.TimeoutExpired("hidden detail", 1)
                    return self.command(args, **kwargs)

                self.run.side_effect = fail
                with self.assertRaisesRegex(hosts.HostError, "人工核查") as exc:
                    self.create()
                self.assertNotIn("hidden detail", str(exc.exception))
                self.assertFalse(self.keys.exists())
                self.assertTrue(self.home.exists())
                self.home.rmdir()
                self.created = False
                del self.groups["student"]
