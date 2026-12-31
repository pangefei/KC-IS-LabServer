import json
import subprocess
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import metrics
import probe


HOSTS = [
    {"id": 2, "name": "二号机", "alias": "local", "mounts": ["/"]},
    {"id": 3, "name": "三号机", "alias": "test-remote", "mounts": ["/"]},
]


def reading():
    return dict(error=None, gpus=[{"index": 0, "free": 12450}], disks=[],
                memory={"total": 64, "used": 22}, cpu={"usage": 20})


class ProbeTests(unittest.TestCase):
    @patch("probe.os")
    def test_inode_usage_and_unprivileged_availability(self, system):
        fs = SimpleNamespace(f_frsize=2**30, f_blocks=20, f_bfree=8, f_bavail=4,
                             f_files=300, f_ffree=100, f_favail=85)
        system.statvfs.return_value = fs
        self.assertEqual(probe.disks(["/"]), [{
            "path": "/", "total": 20, "free": 4, "usage": 75,
            "inode_usage": 67, "inodes_free": 85,
        }])
        system.statvfs.assert_called_once_with("/")
        for total, free, usage, available in ((300, 0, 100, 0), (300, 300, 0, 300),
                                               (0, 0, None, None), (3, 4, None, None)):
            fs.f_files, fs.f_ffree, fs.f_favail = total, free, free
            disk, = probe.disks(["/"])
            self.assertEqual((disk["inode_usage"], disk["inodes_free"]), (usage, available))

    @patch("probe.time.sleep")
    @patch("probe.gpus", return_value=[{"index": 0, "free": 12000}])
    @patch("probe.os")
    def test_mount_failures_are_isolated_and_explained(self, system, gpus, _sleep):
        system.path.ismount.side_effect = lambda path: path != "/absent"
        system.stat.side_effect = [SimpleNamespace(st_dev=n) for n in (1, 1, 2, 3)]
        system.statvfs.side_effect = [
            SimpleNamespace(f_frsize=4096, f_blocks=100, f_bfree=20, f_bavail=18,
                            f_files=0, f_ffree=0, f_favail=0),
            PermissionError("private detail"), SimpleNamespace(f_frsize=4096, f_blocks=0),
        ]
        result = probe.collect(["/", "/alias", "/absent", "/private", "/bad"])
        self.assertEqual([d["path"] for d in result["disks"]], ["/"])
        issues = {item["path"]: item["reason"] for item in result["disk_issues"]}
        self.assertEqual(set(issues), {"/alias", "/absent", "/private", "/bad"})
        for path, reason in zip(("/alias", "/absent", "/private", "/bad"), ("重复", "挂载", "读取", "计数")):
            self.assertIn(reason, issues[path])
        self.assertNotIn("private detail", str(issues))
        self.assertEqual(system.statvfs.call_count, 3)
        self.assertIn("挂载", result["error"])
        self.assertEqual(result["gpus"], gpus.return_value)

    @patch("probe.time.sleep")
    @patch("probe.subprocess.check_output")
    def test_unknown_gpu_is_not_idle(self, command, _sleep):
        command.return_value = "0, Test GPU, 24576, N/A, [N/A], 1.0\n"
        with patch("probe.cpu_ticks", side_effect=[(1000, 250), (1100, 325)]):
            result = probe.collect(["/"])
        self.assertEqual(result["cpu"]["usage"], 25)
        self.assertEqual(result["gpus"][0]["total"], 24576)
        self.assertIsNone(result["gpus"][0]["free"])
        self.assertIsNone(result["gpus"][0]["usage"])
        self.assertIn("未知", result["error"])

    @patch("probe.time.sleep")
    @patch("probe.subprocess.check_output", side_effect=FileNotFoundError)
    def test_gpu_failure_retains_memory_and_unique_filesystems(self, *_):
        result = probe.collect(["/", "/", "/not-a-mount"])
        self.assertEqual([d["path"] for d in result["disks"]], ["/"])
        self.assertGreater(result["memory"]["total"], 0)
        self.assertFalse(result["gpus"])
        self.assertIn("GPU 采集失败", result["error"])


class MonitorTests(unittest.TestCase):
    @patch("metrics.sample", return_value=reading())
    def test_late_arrival_uses_remaining_cache_time(self, sample):
        monitor = metrics.Monitor(HOSTS[:1], None)
        with patch("metrics.time.monotonic", side_effect=[100, 158]):
            monitor._refresh(HOSTS[0])
            self.assertEqual(monitor.snapshot()[0]["refresh_in"], 2)
        self.assertEqual(sample.call_count, 1)

    @patch("metrics.subprocess.check_output")
    def test_remote_identity_comes_from_server_inventory(self, command):
        command.return_value = json.dumps(dict(reading(), id=2, name="untrusted"))
        monitor = metrics.Monitor(HOSTS[1:], "ssh_config")
        monitor._refresh(HOSTS[1])
        host = monitor.snapshot()[0]
        self.assertEqual((host["id"], host["name"]), (3, "三号机"))
        self.assertIn("StrictHostKeyChecking=yes", command.call_args.args[0])

    @patch("metrics.sample")
    def test_expired_reading_survives_timeout(self, sample):
        sample.side_effect = [reading(), subprocess.TimeoutExpired("secret", 18)]
        monitor = metrics.Monitor(HOSTS[:1], None)
        monitor._refresh(HOSTS[0])
        first = monitor.snapshot()[0]
        self.assertEqual(first["status"], "online")
        monitor._refresh(HOSTS[0])
        stale = monitor.snapshot()[0]
        self.assertEqual(stale["status"], "stale")
        self.assertEqual(stale["gpus"], first["gpus"])
        self.assertEqual(stale["sampled_at"], first["sampled_at"])
        self.assertNotIn("secret", stale["error"])

    @patch("metrics.sample")
    def test_initial_failure_and_partial(self, sample):
        sample.side_effect = [subprocess.CalledProcessError(255, "secret"),
                              dict(reading(), gpus=[], error="GPU 采集失败")]
        monitor = metrics.Monitor(HOSTS, None)
        for host in HOSTS:
            monitor._refresh(host)
        offline, partial = monitor.snapshot()
        self.assertEqual(offline["status"], "offline")
        self.assertIsNone(offline["sampled_at"])
        self.assertNotIn("secret", offline["error"])
        self.assertEqual(partial["status"], "partial")
        self.assertFalse(partial["gpus"])

    def test_slow_host_does_not_block_and_requests_share_sample(self):
        release = threading.Event()

        def delayed(host, _config):
            if host["id"] == 2:
                release.wait(3)
            return reading()

        monitor = metrics.Monitor(HOSTS, None)
        with patch("metrics.sample", side_effect=delayed) as sample:
            try:
                first = monitor.snapshot()
                self.assertEqual([h["status"] for h in first], ["loading", "loading"])
                self.assertTrue(all(h["refresh_in"] is None for h in first))
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    slow, fast = monitor.snapshot()
                    if fast["status"] == "online" and sample.call_count == 2:
                        break
                    time.sleep(0.01)
                self.assertEqual((slow["status"], fast["status"]), ("loading", "online"))
                for _ in range(10):
                    monitor.snapshot()
                self.assertEqual(sample.call_count, 2)
            finally:
                release.set()
