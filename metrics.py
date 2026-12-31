"""按需采样。没有页面访问时不轮询，用户之间共享每台机器的最新快照。"""

import json
from pathlib import Path
import sqlite3
import subprocess
import threading
import time


PROBE = Path(__file__).with_name("probe.py").read_text(encoding="utf-8")


def sample(host, ssh_config):
    cmd = ["python3", "-I", "-B", "-S", "-"]
    if host["alias"] != "local":
        cmd = ["ssh", "-F", str(ssh_config), "-o", "BatchMode=yes",
               "-o", "StrictHostKeyChecking=yes", "-T", "--", host["alias"], *cmd]
    # 命令、目标和挂载点全部由服务端配置决定，浏览器无法传入命令或路径。
    script = PROBE + f"\nprint(json.dumps(collect({host['mounts']!r})))\n"
    raw = subprocess.check_output(cmd, input=script, text=True, timeout=18,
                                  stderr=subprocess.DEVNULL)
    data = json.loads(raw)
    # 主机编号和名称始终取自本地清单。
    result = {k: data[k] for k in ("cpu", "memory", "gpus", "disks", "error")}
    result["disk_issues"] = data.get("disk_issues", [])
    return result


class Monitor:
    def __init__(self, hosts, ssh_config, interval=60, history=None):
        self.hosts = hosts
        self.ssh_config = ssh_config
        self.interval = interval
        self.history = history
        self._lock = threading.Lock()
        self._next = {}
        self._cache = {
            h["id"]: dict(id=h["id"], name=h["name"], status="loading", sampled_at=None,
                          cpu=None, memory=None, gpus=[], disks=[], disk_issues=[], error=None)
            for h in hosts
        }

    def snapshot(self):
        with self._lock:
            now = time.monotonic()
            for host in self.hosts:
                key = host["id"]
                # 正在采样的主机不再启动另一条 SSH 连接。
                if now < self._next.get(key, 0):
                    continue
                self._next[key] = float("inf")
                if self._cache[key]["sampled_at"] is not None:
                    self._cache[key]["status"] = "stale"
                threading.Thread(target=self._refresh, args=(host,), daemon=True).start()
            # 新打开的页面可能正好赶上别人的缓存即将过期。
            return [dict(self._cache[key],
                         refresh_in=None if deadline == float("inf") else round(deadline - now, 2))
                    for key, deadline in self._next.items()]

    def _refresh(self, host):
        key = host["id"]
        try:
            reading = sample(host, self.ssh_config)
            reading.update(status="partial" if reading["error"] else "online",
                           sampled_at=int(time.time()))
        except subprocess.TimeoutExpired:
            reading = {"error": "采集超时"}
        except subprocess.CalledProcessError as exc:
            reading = {"error": "SSH 连接失败" if exc.returncode == 255 else "采集执行失败"}
        except (OSError, ValueError, KeyError, TypeError):
            reading = {"error": "采集结果不可用"}
        # 只存这一轮实际读到的分区。写入失败时仍交付本次实时读数。
        if self.history and reading.get("disks"):
            try:
                reading["baselines"] = self.history.record(key, reading["sampled_at"], reading["disks"])
                reading["history_error"] = False
            except (sqlite3.Error, OSError):
                reading["history_error"] = True
                reading["baselines"] = {}
        with self._lock:
            cached = self._cache[key]
            if "sampled_at" not in reading:
                reading["status"] = "offline" if cached["sampled_at"] is None else "stale"
            cached.update(reading)
            self._next[key] = time.monotonic() + self.interval
