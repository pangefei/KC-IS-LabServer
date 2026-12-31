import json
import sqlite3
import subprocess
import unittest
from unittest.mock import Mock, patch

import account
import metrics
import server

if __package__:
    from . import test_server
else:
    import test_server


ROUTE = "storage/history"
HOST = {"id": 2, "name": "测试机", "alias": "fixture", "mounts": ["/volume"]}
DISK = {"path": "/volume", "free": 8.5, "total": 100}


class StorageApiTests(unittest.TestCase):
    setUp = test_server.ServerTests.setUp
    request = test_server.ServerTests.request
    login = test_server.ServerTests.login

    def test_admin_only_and_exact_configured_mount(self):
        query = {"id": 4, "path": "/mnt/scratch"}
        self.request(ROUTE, query, status=401)
        self.request(ROUTE, query, cookie=self.login("member"), status=403)
        admin = self.login("admin")
        self.request(ROUTE, query, cookie=admin)
        for invalid in (dict(query, id=2), dict(query, id=99), dict(query, path=None),
                        dict(query, path="/mnt/scratch/.."), dict(query, alias="other")):
            self.request(ROUTE, invalid, cookie=admin, status=400)

    def test_demo_is_synthetic_without_sampling_or_disk_writes(self):
        admin = self.login("admin")
        with patch.object(self.http.lab.monitor, "snapshot") as sample:
            result = self.request(ROUTE, {"id": 2, "path": "/"}, cookie=admin)
            sample.assert_not_called()
        self.assertEqual(result["samples"][-1][0], result["now"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_comparison_is_admin_only(self):
        admin = self.request("hosts", cookie=self.login("admin"))["hosts"]
        member = self.request("hosts", cookie=self.login("member"))["hosts"]
        self.assertIn("/", admin[0]["baselines"])
        self.assertTrue(all("baselines" not in h for h in member))

    def test_live_mode_reads_local_history_without_collecting_on_request(self):
        config = {"hosts": [HOST], "users": {"operator": {"label": "测试", "role": "admin"}}}
        (self.root / "labserver.local.json").write_text(json.dumps(config))
        account.set_password(self.root, "operator", "temporary-only-password")
        self.http.lab = lab = server.Lab(self.root)
        cookie = self.login("operator", "temporary-only-password")
        query = {"id": 2, "path": "/volume"}
        with patch("metrics.sample", return_value={"disks": [DISK], "error": None}) as sample:
            self.assertEqual(self.request(ROUTE, query, cookie=cookie)["samples"], [])
            lab.monitor._refresh(HOST)
            stamp = lab.monitor.snapshot()[0]["sampled_at"]
            result = self.request(ROUTE, query, cookie=cookie)
            sample.assert_called_once()
        self.assertEqual(result["samples"], [[stamp, 8.5, 100]])
        self.http.lab = lab = server.Lab(self.root)
        cookie = self.login("operator", "temporary-only-password")
        with patch("metrics.sample", side_effect=subprocess.TimeoutExpired("fixture", 1)):
            lab.monitor._refresh(HOST)
            offline = self.request("hosts", cookie=cookie)["hosts"][0]
            self.assertEqual(offline["status"], "offline")
            self.assertEqual(offline["disk_issues"], [{"path": "/volume", "reason": "采集超时"}])
            self.assertEqual(self.request(ROUTE, query, cookie=cookie)["samples"], result["samples"])
        with patch.object(lab.history, "series", side_effect=sqlite3.OperationalError("private")):
            error = self.request(ROUTE, query, cookie=cookie, status=503)
        self.assertNotIn("private", error["error"])


class HistoryRefreshTests(unittest.TestCase):
    def test_timeout_does_not_record_stale_disks(self):
        history = Mock()
        monitor = metrics.Monitor([HOST], None, history=history)
        with patch("metrics.sample", side_effect=[{"disks": [DISK], "error": "GPU 未知"},
                                                 subprocess.TimeoutExpired("fixture", 1)]):
            monitor._refresh(HOST)
            monitor._refresh(HOST)
            stale = monitor.snapshot()[0]
        self.assertEqual(stale["status"], "stale")
        self.assertEqual(stale["disks"], [DISK])
        history.record.assert_called_once_with(2, stale["sampled_at"], [DISK])

    def test_database_error_keeps_live_sample_and_recovers(self):
        history = Mock()
        history.record.side_effect = [sqlite3.OperationalError("busy"), None]
        monitor = metrics.Monitor([HOST], None, history=history)
        with patch("metrics.sample", return_value={"disks": [DISK], "error": None}):
            for failed in (True, False):
                monitor._refresh(HOST)
                current = monitor.snapshot()[0]
                self.assertEqual(current["status"], "online")
                self.assertEqual(current["disks"], [DISK])
                self.assertIs(current["history_error"], failed)
