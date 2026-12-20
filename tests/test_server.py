"""在临时目录和随机回环端口验证 HTTP 权限边界。"""
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import account
import demo
import server


class ServerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.http = server.create_server(server.Lab(self.root, simulated=True), 0)
        self.addCleanup(self.http.server_close)
        threading.Thread(target=self.http.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.http.shutdown)

    def request(self, route, body=None, *, cookie="", status=200, headers=None):
        conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=3)
        fields = {"Content-Type": "application/json", "X-LabServer": "1", "Cookie": cookie}
        fields.update(headers or {})
        try:
            method = "GET" if body is None else "POST"
            conn.request(method, "/api/" + route, None if body is None else json.dumps(body), fields)
            response = conn.getresponse()
            data = json.loads(response.read())
            self.assertEqual(response.status, status, data)
            if status >= 400:
                self.assertIn("error", data)
            if route == "login" and status == 200:
                token = response.getheader("Set-Cookie")
                self.assertIn("HttpOnly", token)
                self.assertIn("SameSite=Strict", token)
                return token.split(";", 1)[0]
            return data
        finally:
            conn.close()

    def login(self, name, password="demo"):
        return self.request("login", {"name": name, "password": password})

    def test_health_does_not_sample_or_expose_details(self):
        with patch.object(self.http.lab.monitor, "snapshot") as sample:
            conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=3)
            self.addCleanup(conn.close)
            conn.request("GET", "/healthz")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read()), {"status": "ok"})
            sample.assert_not_called()

    def test_login_required_and_logout_revokes_cookie(self):
        self.assertIsNone(self.request("session")["user"])
        self.request("hosts", status=401)
        self.request("files", {"id": 2, "path": ""}, status=401)
        self.request("maintenance", {"id": 2, "enabled": True}, status=401)
        self.request("login", {"name": "member", "password": "wrong"}, status=401)
        cookie = self.login("member")
        self.request("logout", {}, cookie=cookie)
        self.request("hosts", cookie=cookie, status=401)

    def test_maintenance_is_admin_only(self):
        member, admin = self.login("member"), self.login("admin")
        change = {"id": 3, "enabled": True}
        self.request("maintenance", change, cookie=member, status=403)
        self.request("maintenance", change, cookie=admin, headers={"X-LabServer": ""}, status=403)
        self.request("maintenance", change, cookie=admin, headers={"Origin": "https://example.org"}, status=403)
        self.request("maintenance", dict(change, enabled="true"), cookie=admin, status=400)
        for enabled in (True, False):
            self.request("maintenance", dict(change, enabled=enabled), cookie=admin)
            hosts = self.request("hosts", cookie=member)["hosts"]
            self.assertEqual([h["id"] for h in hosts if h["maintenance"]], [3] if enabled else [])

    def test_personal_directory_and_no_write_api(self):
        member, admin = self.login("member"), self.login("admin")
        listing = {"id": 2, "path": ""}
        self.assertEqual(self.request("files", listing, cookie=member)["home"], "/home/member")
        self.request("files", dict(listing, id=3), cookie=member, status=403)
        self.request("files", dict(listing, id=99), cookie=admin, status=400)
        self.request("files", dict(listing, path="/home/member"), cookie=admin, status=403)
        for extra in ({"user": "member"}, {"alias": "other"}, {"action": "delete"}, {"command": "write"}):
            self.request("files", {**listing, **extra}, cookie=admin, status=400)
        self.request("files/delete", listing, cookie=admin, status=404)

    @patch("server.list_directory", return_value={"entries": []})
    @patch("server.Monitor", return_value=demo.DemoMonitor())
    def test_configured_identity_and_password_change(self, _monitor, listing):
        binding = {"user": "fake_lab_user", "alias": "fake_host"}
        user = {"label": "模拟账号", "role": "member", "bindings": {"2": binding}}
        config = {"hosts": [{"id": 2}], "users": {"tester": user}}
        (self.root / "labserver.local.json").write_text(json.dumps(config))
        account.set_password(self.root, "tester", "test-only-old-password")
        self.http.lab = server.Lab(self.root)
        cookie = self.login("tester", "test-only-old-password")
        query = {"id": 2, "path": "/mnt/data"}
        self.request("files", dict(query, user="other"), cookie=cookie, status=400)
        self.request("files", query, cookie=cookie)
        listing.assert_called_once_with(binding, self.root / "ssh_config", "/mnt/data")
        listing.side_effect = server.FileAccessError(403, "无权限")
        self.request("files", query, cookie=cookie, status=403)
        account.set_password(self.root, "tester", "test-only-new-password")
        self.request("files", query, cookie=cookie, status=401)
        self.assertEqual(listing.call_count, 2)
        self.login("tester", "test-only-new-password")
