"""通过临时回环 HTTP 服务测试平台账户，不连接真实主机。"""
from http.client import HTTPConnection
import json
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import unittest
from unittest.mock import patch

import account
import demo
import server
if __package__:
    from . import test_server
else:
    import test_server


INVITE = dict(name="student", label="新成员", email="student@example.org", role="member")
OLD, NEW = "Temporary-Test-01", "Temporary-Test-02"


class UserTests(unittest.TestCase):
    def setUp(self):
        test_server.ServerTests.setUp(self)
        monitor = patch("server.Monitor", return_value=demo.DemoMonitor())
        files = patch("server.list_directory", return_value={"entries": []})
        monitor.start()
        self.addCleanup(monitor.stop)
        self.listing = files.start()
        self.addCleanup(files.stop)
        users = {
            "operator": dict(label="管理员", role="admin", bindings={}),
            "reader": dict(label="组员", role="member",
                           bindings={"2": {"alias": "fake", "user": "mock_linux"}}),
        }
        config = {"hosts": [{"id": 2}], "users": users}
        (self.root / "labserver.local.json").write_text(json.dumps(config))
        for name in users:
            account.set_password(self.root, name, OLD)
        self.restart()

    def restart(self):
        self.http.lab = server.Lab(self.root)
        self.admin = self.login("operator")

    def api(self, route, data=None, *, cookie="", denied=False):
        conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=3)
        try:
            conn.request("GET" if data is None else "POST", "/api/" + route,
                         None if data is None else json.dumps(data),
                         {"Content-Type": "application/json", "X-LabServer": "1", "Cookie": cookie})
            result = conn.getresponse()
            body = json.loads(result.read())
            self.assertIn(result.status, range(400, 500) if denied else (200,), (route, body))
            if route == "login" and not denied:
                return result.getheader("Set-Cookie").split(";", 1)[0]
            return body
        finally:
            conn.close()

    def login(self, name, password=OLD):
        return self.api("login", dict(name=name, password=password))

    def users(self):
        return {u["name"]: u for u in self.api("users", cookie=self.admin)["users"]}

    def test_invite_setup_edit_persist(self):
        invite = self.api("users/create", INVITE, cookie=self.admin)
        self.assertAlmostEqual(invite["expires_at"] - time.time(), 86400, delta=5)
        self.restart()
        pending = self.users()["student"]
        self.assertEqual(pending["state"], "pending")
        self.assertEqual(pending["connected"], [])
        self.assertNotIn(invite["code"], json.dumps(pending))
        setup = dict(name="student", code=invite["code"], password=NEW)
        for invalid in (dict(code="wrong"), dict(password="short"), dict(password="x"*257)):
            self.api("password/setup", {**setup, **invalid}, denied=True)
        self.api("password/setup", setup)
        self.api("password/setup", setup, denied=True)
        cookie = self.login("student", NEW)
        self.api("files", {"id": 2, "path": ""}, cookie=cookie, denied=True)
        self.listing.assert_not_called()
        edited = dict(INVITE, role="admin", label="新管理员", email="staff@example.org")
        self.api("users/edit", edited, cookie=self.admin)
        self.restart()
        user = self.users()["student"]
        self.assertEqual(user["state"], "active")
        self.assertEqual({k: user[k] for k in edited}, edited)
        self.api("users", cookie=self.login("student", NEW))

    def test_invitation_expires(self):
        invite = self.api("users/create", INVITE, cookie=self.admin)
        with patch("time.time", return_value=invite["expires_at"] + 1):
            self.assertEqual(self.users()["student"]["state"], "expired")
            self.api("password/setup", dict(name="student", code=invite["code"], password=NEW), denied=True)

    def test_admin_only_and_self_protection(self):
        self.api("users", denied=True)
        member = self.login("reader")
        self.api("users", cookie=member, denied=True)
        self.api("users/create", INVITE, cookie=member, denied=True)
        for op, data in (("edit", dict(INVITE, name="operator")),
                         ("status", {"name": "operator", "enabled": False}),
                         ("reset", {"name": "operator"}), ("logout", {"name": "operator"})):
            for actor in (member, self.admin):
                self.api("users/" + op, data, cookie=actor, denied=True)
        self.assertEqual(self.users()["operator"]["role"], "admin")

    def test_reject_invalid_names_and_binding_changes(self):
        for invalid in (dict(name="../bad"), dict(name=""), dict(role="root"),
                        dict(bindings={"2": {}}), dict(password=NEW)):
            self.api("users/create", {**INVITE, **invalid}, cookie=self.admin, denied=True)
        self.api("users/edit", dict(INVITE, name="reader", bindings={}), cookie=self.admin, denied=True)
        self.api("users/status", dict(name="reader", enabled="false"), cookie=self.admin, denied=True)
        self.assertEqual(self.users()["reader"]["connected"], [2])
        self.assertNotIn("student", self.users())

    def test_disable_enable_and_force_logout(self):
        reader = {"name": "reader"}
        cookie = self.login("reader")
        self.api("users/logout", reader, cookie=self.admin)
        self.api("hosts", cookie=cookie, denied=True)
        cookie = self.login("reader")
        self.api("users/status", dict(reader, enabled=False), cookie=self.admin)
        self.api("hosts", cookie=cookie, denied=True)
        self.api("login", dict(reader, password=OLD), denied=True)
        self.assertEqual(self.users()["reader"]["state"], "disabled")
        self.api("users/status", dict(reader, enabled=True), cookie=self.admin)
        self.api("hosts", cookie=cookie, denied=True)
        self.login("reader")

    def test_password_change_revokes_all_sessions(self):
        first, second = self.login("reader"), self.login("reader")
        change = dict(current=OLD, password=NEW)
        self.api("password/change", dict(change, current="wrong"), cookie=first, denied=True)
        self.api("password/change", dict(change, name="operator"), cookie=first, denied=True)
        self.api("password/change", change, cookie=first)
        for cookie in (first, second):
            self.api("hosts", cookie=cookie, denied=True)
        self.api("login", dict(name="reader", password=OLD), denied=True)
        self.login("reader", NEW)

    def test_reset_locks_previously_bound_files(self):
        cookie = self.login("reader")
        query = {"id": 2, "path": ""}
        self.api("files", query, cookie=cookie)
        reset = self.api("users/reset", {"name": "reader"}, cookie=self.admin)
        self.assertAlmostEqual(reset["expires_at"] - time.time(), 1800, delta=5)
        self.api("hosts", cookie=cookie, denied=True)
        self.api("login", dict(name="reader", password=OLD), denied=True)
        self.api("password/setup", dict(name="reader", code=reset["code"], password=NEW))
        self.restart()
        self.assertTrue(self.users()["reader"]["files_locked"])
        self.api("files", query, cookie=self.login("reader", NEW), denied=True)
        self.listing.assert_called_once()
        account.set_password(self.root, "reader", OLD)
        self.api("files", query, cookie=self.login("reader"))
        self.assertFalse(self.users()["reader"]["files_locked"])

    def test_profile_update_preserves_email_and_session_until_role_changes(self):
        cookie = self.login("reader")
        data = dict(name="reader", label="组员", email="reader@example.org")
        self.api("users/edit", data, cookie=self.admin)
        self.api("users/edit", {"name":"reader","label":"新名字"}, cookie=self.admin)
        info = self.api("session", cookie=cookie)["user"]
        self.assertEqual((info["label"], info["email"]), ("新名字", data["email"]))
        self.api("users/edit", dict(data, role="admin"), cookie=self.admin)
        self.api("hosts", cookie=cookie, denied=True)

    def test_no_listing_after_administrator_revokes_session(self):
        started, release = Event(), Event()
        def delayed(*_):
            started.set()
            release.wait(2)
            return {"entries": []}
        self.listing.side_effect = delayed
        cookie = self.login("reader")
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.api, "files", {"id":2,"path":""}, cookie=cookie, denied=True)
            try:
                self.assertTrue(started.wait(1))
                self.api("users/logout", {"name":"reader"}, cookie=self.admin)
            finally:
                release.set()
            self.assertNotIn("entries", future.result())

    def test_pending_code_replaced_and_cancelled_on_disable(self):
        invite = self.api("users/create", INVITE, cookie=self.admin)
        target = {"name": INVITE["name"]}
        reset = self.api("users/reset", target, cookie=self.admin)
        self.api("password/setup", dict(target, code=invite["code"], password=NEW), denied=True)
        for enabled in (False, True):
            self.api("users/status", dict(target, enabled=enabled), cookie=self.admin)
        self.api("password/setup", dict(target, code=reset["code"], password=NEW), denied=True)
        self.assertEqual(self.users()["student"]["state"], "uninitialized")
