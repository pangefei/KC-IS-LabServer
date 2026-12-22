"""仅在临时账号库验证开通接口，所有实际开通动作均替换为模拟返回。"""
import json
import unittest
from unittest.mock import patch

import server
if __package__:
    from . import test_users
else:
    import test_users


REQUEST = dict(name="student", id=2, current=test_users.OLD, confirm=True, approval="a" * 22)
RESULT = dict(private_key="MOCK", fingerprint="sample", filename="student_machine2.pem")


class ProvisionTests(unittest.TestCase):
    api = test_users.UserTests.api
    login = test_users.UserTests.login
    users = test_users.UserTests.users
    restart = test_users.UserTests.restart

    def setUp(self):
        mock = patch("server.provision", return_value=RESULT)
        self.provision = mock.start()
        self.addCleanup(mock.stop)
        test_users.UserTests.setUp(self)
        self.http.lab.aliases[2] = "local"
        self.invite = self.api("users/create", test_users.INVITE, cookie=self.admin)

    def test_pending_member_receives_result_without_storing_key_or_binding(self):
        self.assertEqual(self.api("provision", REQUEST, cookie=self.admin), RESULT)
        self.provision.assert_called_once_with("local", self.root / "ssh_config", 2, "student", REQUEST["approval"])
        users = self.users()
        self.assertEqual(users["student"]["connected"], [])
        self.assertNotIn(RESULT["private_key"], json.dumps(users))
        for path in self.root.glob("*.json"):
            self.assertNotIn(RESULT["private_key"], path.read_text())

    def test_active_member_still_needs_separate_file_identity(self):
        setup = dict(name="student", code=self.invite["code"], password=test_users.NEW)
        self.api("password/setup", setup)
        self.assertEqual(self.api("provision", REQUEST, cookie=self.admin), RESULT)
        student = self.login("student", test_users.NEW)
        self.api("files", dict(id=2, path=""), cookie=student, denied=True)
        self.listing.assert_not_called()

    def test_authorization_and_explicit_confirmation(self):
        for cookie in ("", self.login("reader")):
            self.api("provision", REQUEST, cookie=cookie, denied=True)
        for change in (dict(current="wrong"), dict(id=99), dict(id="2"), dict(alias="other"),
                       dict(confirm=False), dict(confirm=1), dict(name="operator"), dict(approval="wrong")):
            with self.subTest(change=change):
                self.api("provision", {**REQUEST, **change}, cookie=self.admin, denied=True)
        self.api("maintenance", dict(id=2, enabled=True), cookie=self.admin)
        self.api("provision", REQUEST, cookie=self.admin, denied=True)
        self.provision.assert_not_called()

    def test_ineligible_targets(self):
        for name, role in (("manager", "admin"), ("123", "member")):
            self.api("users/create", dict(test_users.INVITE, name=name, role=role), cookie=self.admin)
            self.api("provision", dict(REQUEST, name=name), cookie=self.admin, denied=True)
        with patch("time.time", return_value=self.invite["expires_at"] + 1):
            self.api("provision", REQUEST, cookie=self.admin, denied=True)
        for enabled, state in ((False, "disabled"), (True, "uninitialized")):
            self.api("users/status", dict(name="student", enabled=enabled), cookie=self.admin)
            self.assertEqual(self.users()["student"]["state"], state)
            self.api("provision", REQUEST, cookie=self.admin, denied=True)
        self.provision.assert_not_called()

    def test_logout_during_provision_prevents_key_delivery(self):
        def revoke(*_):
            self.api("logout", {}, cookie=self.admin)
            return RESULT

        self.provision.side_effect = revoke
        response = self.api("provision", REQUEST, cookie=self.admin, denied=True)
        self.provision.assert_called_once()
        self.assertNotIn(RESULT["private_key"], json.dumps(response))

    def test_demo_never_provisions(self):
        self.http.lab = server.Lab(self.root, simulated=True)
        admin = self.login("admin", "demo")
        self.api("users/create", test_users.INVITE, cookie=admin)
        self.api("provision", dict(REQUEST, current="demo"), cookie=admin, denied=True)
        self.provision.assert_not_called()
