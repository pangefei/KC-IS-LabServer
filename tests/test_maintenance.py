"""用临时配置、回环请求和模拟开通检查维护标记。"""
import json
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import server
if __package__:
    from . import test_provision_api, test_server
else:
    import test_provision_api, test_server

MARK = {"id": 2, "enabled": True}


class MaintenanceTests(unittest.TestCase):
    request = test_server.ServerTests.request
    api = test_provision_api.ProvisionTests.api
    login = test_provision_api.ProvisionTests.login
    restart = test_provision_api.ProvisionTests.restart

    def setUp(self):
        test_provision_api.ProvisionTests.setUp(self)
        self.state = self.root / "maintenance.local.json"

    def test_old_file_and_api_and_no_implicit_write(self):
        self.assertFalse(self.state.exists())
        self.state.write_text("[2]")
        self.restart()
        row = self.request("hosts", cookie=self.login("reader"))["hosts"][0]
        self.assertTrue(row["maintenance"])
        self.assertEqual(row["maintenance_reason"], "")
        self.assertIsNone(row["maintenance_until"])
        self.assertEqual(self.state.read_text(), "[2]")
        self.request("maintenance", {"id": 2, "enabled": False}, cookie=self.admin)
        self.restart()
        self.assertNotIn(2, self.http.lab.maintenance)
        self.request("maintenance", MARK, cookie=self.admin)
        self.restart()
        self.assertIn(2, self.http.lab.maintenance)

    def test_timed_mark_survives_restart_and_expires_without_polling(self):
        now = int(time.time())
        with patch("time.time", return_value=now) as clock:
            self.request("maintenance", dict(MARK, reason="  更换风扇  ", minutes=60), cookie=self.admin)
            self.restart()
            member = self.login("reader")
            row = self.request("hosts", cookie=member)["hosts"][0]
            self.assertTrue(row["maintenance"])
            self.assertEqual(row["maintenance_reason"], "更换风扇")
            self.assertEqual(row["maintenance_until"], now + 3600)
            clock.return_value += 3599
            self.request("provision", test_provision_api.REQUEST, cookie=self.admin, status=409)
            self.provision.assert_not_called()
            clock.return_value += 1
            self.request("provision", test_provision_api.REQUEST, cookie=self.admin)
            self.provision.assert_called_once()
            self.assertFalse(self.request("users", cookie=self.admin)["targets"][0]["maintenance"])
            row = self.request("hosts", cookie=member)["hosts"][0]
            self.assertFalse(row["maintenance"])
            self.assertEqual(row["maintenance_reason"], "")
            self.assertIsNone(row["maintenance_until"])

    def test_fields_and_permissions(self):
        self.request("maintenance", dict(MARK, reason="升级"), cookie=self.login("reader"), status=403)
        for minutes in (True, False, 60.0, "60", -1, 30, None):
            self.request("maintenance", dict(MARK, minutes=minutes), cookie=self.admin, status=400)
        for reason in ("字" * 81, "两\n行", "有\x00控制符", None, 42):
            self.request("maintenance", dict(MARK, reason=reason), cookie=self.admin, status=400)
        for extra in ({"reason": ""}, {"minutes": 0}):
            self.request("maintenance", dict(id=2, enabled=False, **extra), cookie=self.admin, status=400)
        self.assertFalse(self.state.exists())
        for minutes in (240, 1440, 0):
            self.request("maintenance", dict(MARK, reason="字" * 80, minutes=minutes), cookie=self.admin)
            row = self.request("hosts", cookie=self.admin)["hosts"][0]
            self.assertEqual(row["maintenance_until"] is None, minutes == 0)

    def test_targets_only_include_configured_machines_without_sampling(self):
        path = self.root / "labserver.local.json"
        config = json.loads(path.read_text())
        config["hosts"].extend([{"id": 4, "name": "实验节点", "alias": "test"}, {"id": 5}])
        path.write_text(json.dumps(config))
        self.restart()
        self.request("maintenance", MARK, cookie=self.admin)
        with patch.object(self.http.lab.monitor, "snapshot") as sample:
            self.assertEqual(self.request("users", cookie=self.admin)["targets"], [
                {"id": 2, "name": "2 号机", "maintenance": True},
                {"id": 4, "name": "实验节点", "maintenance": False},
            ])
            sample.assert_not_called()

    def test_demo_keeps_changes_in_memory(self):
        self.http.lab = server.Lab(self.root, simulated=True)
        admin = self.login("admin", "demo")
        self.request("maintenance", dict(MARK, minutes=240), cookie=admin)
        targets = self.request("users", cookie=admin)["targets"]
        self.assertEqual([(t["id"], t["maintenance"]) for t in targets], [(2, True), (3, False), (4, False)])
        self.assertFalse(self.state.exists())

    def test_failed_replace_preserves_original_mark(self):
        self.request("maintenance", MARK, cookie=self.admin)
        saved = self.state.read_text()
        with patch.object(Path, "replace", side_effect=OSError):
            self.request("maintenance", dict(id=2, enabled=False), cookie=self.admin, status=500)
        self.assertIn(2, self.http.lab.maintenance)
        self.assertEqual(self.state.read_text(), saved)

    def test_provision_excludes_only_same_machine_and_releases_on_success(self):
        self.http.lab.ids.add(3)
        def during_provision(*_):
            self.request("maintenance", MARK, cookie=self.admin, status=409)
            self.request("provision", test_provision_api.REQUEST, cookie=self.admin, status=409)
            self.request("maintenance", dict(MARK, id=3), cookie=self.admin)
            return test_provision_api.RESULT

        self.provision.side_effect = during_provision
        result = self.request("provision", test_provision_api.REQUEST, cookie=self.admin)
        self.assertEqual(result, test_provision_api.RESULT)
        self.provision.assert_called_once()
        self.request("maintenance", MARK, cookie=self.admin)
        self.assertEqual(set(self.http.lab.maintenance), {2, 3})

    def test_failed_provision_releases_machine(self):
        self.provision.side_effect = server.Problem(503, "模拟开通失败")
        self.request("provision", test_provision_api.REQUEST, cookie=self.admin, status=503)
        self.request("maintenance", MARK, cookie=self.admin)
