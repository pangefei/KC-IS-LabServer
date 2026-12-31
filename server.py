"""LabServer 回环开发服务器。"""
import argparse
from contextlib import nullcontext
from http.client import HTTPConnection, HTTPException
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import threading
import time
from urllib.parse import urlsplit

from account import PRIVATE, account_write, password_record
from users import Accounts, Problem, check_fields, check_password
import demo
from files import FileAccessError, list_directory
from history import StorageHistory
from metrics import Monitor
from provision import provision, check_request

WEB = Path(__file__).parent / "static"
ASSETS = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
          "/ops.js": ("ops.js", "text/javascript"), "/ops.css": ("ops.css", "text/css"),
          "/users.js": ("users.js", "text/javascript"), "/users.css": ("users.css", "text/css"),
          "/app.js": ("app.js", "text/javascript"), "/mark.svg": ("mark.svg", "image/svg+xml"),
          "/cluster.svg": ("cluster.svg", "image/svg+xml")}
LIFETIME = 8 * 3600


class Lab:
    def __init__(self, directory=PRIVATE, simulated=False):
        self.directory = directory
        self.demo = simulated
        self.lock = threading.RLock()
        self.sessions = {}
        self.failures = {}
        self._maintenance = {}
        self.provisioning = set()
        self.ssh = directory / "ssh_config"
        if simulated:
            self.accounts = Accounts(None, demo.USERS)
            self.monitor = demo.DemoMonitor()
            self.mounts = {k: {d[0] for d in volumes} for k, volumes in demo.VOLUMES.items()}
            self.host_names = {2: "二号机", 3: "三号机", 4: "四号机"}
        else:
            config = json.loads((directory / "labserver.local.json").read_text())
            self.accounts = Accounts(directory, config["users"])
            for host in config["hosts"]:
                host.setdefault("name", f'{host["id"]} 号机')
            self.aliases = {h["id"]: h.get("alias") for h in config["hosts"]}
            self.host_names = {h["id"]: h["name"] for h in config["hosts"]}
            self.mounts = {h["id"]: set(h.get("mounts", [])) for h in config["hosts"]}
            self.history = StorageHistory(directory / "storage.local.sqlite3")
            self.monitor = Monitor(config["hosts"], self.ssh, history=self.history)
            self.state = directory / "maintenance.local.json"
            if self.state.exists():
                saved = json.loads(self.state.read_text())
                if isinstance(saved, list):  # 旧版仅保存手动维护的主机编号。
                    saved = {key: {"reason": "", "until": None} for key in saved}
                self._maintenance = {int(key): value for key, value in saved.items()}
        self.ids = set(self.host_names)

    @property
    def maintenance(self):
        # 读取时统一判定到期。无须后台计时器，下次修改时一并清理过期记录。
        now = time.time()
        return {key: item for key, item in self._maintenance.items()
                if item["until"] is None or item["until"] > now}

    def verify(self, name, value, setup=False):
        now = time.monotonic()
        bucket = name if isinstance(name, str) and name in self.accounts.names else None
        recent = [t for t in self.failures.get(bucket, ()) if now - t < 60]
        if len(recent) >= 10:
            raise Problem(429, "尝试次数过多，请稍后再试")
        rec = self.accounts.verify(name, value, setup)
        if not rec:
            self.failures[bucket] = recent + [now]
        return rec

    def login(self, name, password):
        with self.lock:
            rec = self.verify(name, password)
            if not rec:
                raise Problem(401, "账号或密码不正确，或账号尚未启用")
            token = secrets.token_urlsafe(32)
            now = time.monotonic()
            self.sessions = {k: v for k, v in self.sessions.items() if v[1] > now}
            self.sessions[token] = (name, now + LIFETIME, rec["salt"])
        return token

    def user(self, token):
        with self.lock:
            current = self.sessions.get(token)
            if current:
                name, expires, stamp = current
                rec = self.accounts.read(name)
                if expires > time.monotonic() and stamp == rec.get("salt") and self.accounts.view(name, rec)["state"] == "active":
                    return name
                self.sessions.pop(token, None)
        return None

    def who(self, name):
        return self.accounts.view(name) if name else None

    def revoke(self, name):
        self.sessions = {k: v for k, v in self.sessions.items() if v[0] != name}

    def password(self, name, data, setup=False):
        check_fields(data, ["name", "code", "password"] if setup else ["current", "password"])
        password = data["password"]
        check_password(password)
        value = data["code" if setup else "current"]
        rec = self.verify(name, value, setup)
        if not rec:
            raise Problem(400, "账号或设置码无效，可能已过期" if setup else "当前密码不正确")
        if password == value:
            raise Problem(400, "新密码不能与原密码或设置码相同")
        rec.update(password_record(password))
        rec.pop("expires_at", None)
        self.accounts.write(name, rec)
        self.revoke(name)
        return {"ok": True}

    def manage_users(self, actor, action, data):
        if self.who(actor)["role"] != "admin":
            raise Problem(403, "需要管理员权限")
        if not action:
            active = self.maintenance
            targets = [dict(id=key, name=self.host_names[key], maintenance=key in active)
                       for key in (2, 3, 4) if key in self.ids]
            return {"users": [self.who(n) for n in sorted(self.accounts.names)], "targets": targets}
        result, revoke = self.accounts.manage(actor, action, data)
        if revoke:
            self.revoke(data["name"])
        return result

    def hosts(self, actor=None):
        hosts = self.monitor.snapshot()
        with self.lock:
            admin = actor and self.who(actor)["role"] == "admin"
            active = self.maintenance
            for h in hosts:
                if not admin:
                    h.pop("baselines", None)
                    h.pop("history_error", None)
                elif not h["disks"] and not h.get("disk_issues"):
                    # 服务重启后首次采样可能失败，仍可按配置的挂载点查看历史。
                    reason = h.get("error") or ("正在采样" if h["status"] == "loading" else "暂无读数")
                    h["disk_issues"] = [{"path": path, "reason": reason}
                                        for path in sorted(self.mounts.get(h["id"], ()))]
                item = active.get(h["id"])
                h["maintenance"] = item is not None
                h["maintenance_reason"] = item["reason"] if item else ""
                h["maintenance_until"] = item["until"] if item else None
        return dict(hosts=hosts, interval=self.monitor.interval, now=int(time.time()))

    def storage_history(self, actor, data):
        if self.who(actor)["role"] != "admin":
            raise Problem(403, "需要管理员权限")
        check_fields(data, ["id", "path"])
        host, path = self.target(data), data["path"]
        if not isinstance(path, str) or path not in self.mounts[host]:
            raise Problem(400, "只能查看此主机已配置的挂载点")
        now = int(time.time())
        try:
            samples = (demo.storage_series(host, path, now) if self.demo
                       else self.history.series(host, path, now))
        except (sqlite3.Error, OSError):
            raise Problem(503, "暂时无法读取本地容量历史，实时采样仍可使用") from None
        return {"samples": samples, "now": now}

    def provision_user(self, token, data):
        with self.lock:
            actor = self.user(token)
            if not actor:
                raise Problem(401, "登录已过期，请重新登录")
            if self.who(actor)["role"] != "admin":
                raise Problem(403, "需要管理员权限")
            if self.demo:
                raise Problem(403, "模拟环境不会创建 Linux 账号或签发密钥")
            host = self.target(data)
            name = check_request(self, data, host)
            if host in self.provisioning:
                raise Problem(409, "该主机正在开通账号，请稍后重试")
            if not self.verify(actor, data["current"]):
                raise Problem(403, "管理员平台密码不正确")
            self.provisioning.add(host)
        try:
            # SSH 期间不持有全局锁，只阻止同机再次开通或进入维护。
            result = provision(self.aliases[host], self.ssh, host, name, data["approval"])
            with self.lock:
                if self.user(token) != actor or self.who(actor)["role"] != "admin":
                    raise Problem(403, "管理员会话已失效，未交付私钥，请在目标机核查账号")
                try:
                    check_request(self, data, host)
                except Problem:
                    raise Problem(409, "账号或主机状态已变化，未交付私钥，请在目标机核查账号") from None
            return result
        finally:
            with self.lock:
                self.provisioning.remove(host)

    def target(self, data):
        host = data.get("id")
        if type(host) is not int or host not in self.ids:
            raise Problem(400, "无效的主机编号")
        return host

    def mark_maintenance(self, name, data):
        host = self.target(data)
        if self.who(name)["role"] != "admin":
            raise Problem(403, "需要管理员权限")
        enabled = data.get("enabled")
        if type(enabled) is not bool:
            raise Problem(400, "无效的维护设置")
        check_fields(data, ["id", "enabled"], ["reason", "minutes"] if enabled else [])
        updated = self.maintenance
        if enabled:
            if host in self.provisioning:
                raise Problem(409, "该主机正在开通账号，完成后才能进入维护")
            reason = data.get("reason", "")
            if not isinstance(reason, str) or len(reason.strip()) > 80 or not reason.strip().isprintable():
                raise Problem(400, "维护原因须为单行可显示文字，最多 80 个字符")
            minutes = data.get("minutes", 0)
            if type(minutes) is not int or minutes not in (0, 60, 240, 1440):
                raise Problem(400, "请选择手动结束或维护 1、4、24 小时")
            until = int(time.time()) + minutes * 60 if minutes else None
            updated[host] = {"reason": reason.strip(), "until": until}
        else:
            updated.pop(host, None)
        if not self.demo and updated != self._maintenance:
            temp = self.state.with_suffix(".tmp")
            temp.write_text(json.dumps(updated, ensure_ascii=False))
            temp.replace(self.state)
        self._maintenance = updated
        return {"ok": True}

    def file_identity(self, name, data):
        host = self.target(data)
        user = self.who(name)
        if set(data) != {"id", "path"} or not isinstance(data["path"], str):
            raise Problem(400, "只支持按主机编号和目录路径查询")
        if user["files_locked"]:
            raise Problem(403, "密码重置后，需通过可信终端核验身份以恢复文件访问")
        if host not in user["connected"]:
            raise Problem(403, "此主机未关联你的个人账号")
        return self.accounts.bindings(name)[str(host)]


class Handler(BaseHTTPRequestHandler):
    server_version = "LabServer"
    timeout = 20

    def log_message(self, *args):
        # 不记录路径、Cookie 和登录请求。
        pass

    def send_bytes(self, status, body, mime, cookie=None):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
        if cookie is not None:
            self.send_header("Set-Cookie", f"{self.cookie}={cookie}; HttpOnly; Path=/; "
                             f"SameSite=Strict; Max-Age={LIFETIME if cookie else 0}")
        self.end_headers()
        self.wfile.write(body)

    def reply(self, value, status=200, cookie=None):
        self.send_bytes(status, json.dumps(value, ensure_ascii=False).encode(),
                        "application/json", cookie)

    def body(self):
        if self.headers.get_content_type() != "application/json" or self.headers.get("X-LabServer") != "1":
            raise Problem(403, "请求来源无效")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 32768:
            raise Problem(400, "请求长度无效")
        obj = json.loads(self.rfile.read(length))
        if not isinstance(obj, dict):
            raise Problem(400, "请求格式无效")
        return obj

    def dispatch(self):
        port = self.server.server_port
        self.cookie = f"labserver_{port}"
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if host.split(":")[0] not in ("localhost", "127.0.0.1") or (
                origin and origin != "http://" + host):
            raise Problem(403, "请从本机回环地址访问")
        route = urlsplit(self.path).path
        post = self.command == "POST"
        if not post and route == "/healthz":
            return self.reply({"status": "ok"})
        if not post and route in ASSETS:
            filename, mime = ASSETS[route]
            return self.send_bytes(200, (WEB / filename).read_bytes(), mime)
        lab = self.server.lab
        cookies = SimpleCookie(self.headers.get("Cookie", ""))
        token = cookies[self.cookie].value if self.cookie in cookies else ""
        data = self.body() if post else {}
        if post and route == "/api/login":
            key = lab.login(data.get("name"), data.get("password"))
            with lab.lock:
                lab.sessions.pop(token, None)
            return self.reply({"user": lab.who(data["name"])}, cookie=key)
        if post and route == "/api/logout":
            with lab.lock:
                lab.sessions.pop(token, None)
            return self.reply({"ok": True}, cookie="")
        if post and route == "/api/provision":
            return self.reply(lab.provision_user(token, data))
        # 认证、权限检查和账号变更在同一锁内，避免设置码重复消费或并发降级。
        changing = post and route.startswith(("/api/users/", "/api/password/"))
        lock = account_write(lab.accounts.directory) if changing else nullcontext()
        binding = None
        with lab.lock, lock:
            name = lab.user(token)
            if post and route == "/api/password/setup":
                result = lab.password(data.get("name"), data, setup=True)
            elif not post and route == "/api/session":
                result = {"user": lab.who(name), "demo": lab.demo}
            elif not name:
                raise Problem(401, "登录已过期，请重新登录")
            elif post and route == "/api/password/change":
                result = lab.password(name, data)
            elif not post and route == "/api/users":
                result = lab.manage_users(name, "", data)
            elif post and route.startswith("/api/users/") and route != "/api/users/":
                result = lab.manage_users(name, route.removeprefix("/api/users/"), data)
            elif post and route == "/api/maintenance":
                result = lab.mark_maintenance(name, data)
            elif post and route == "/api/storage/history":
                result = lab.storage_history(name, data)
            elif post and route == "/api/files":
                binding = lab.file_identity(name, data)
                result = None
            else:
                result = None
        if result is not None:
            return self.reply(result, cookie="" if route == "/api/password/change" else None)
        if not post and route == "/api/hosts":
            return self.reply(lab.hosts(name))
        if binding is not None:
            # SFTP 期间不阻塞其他用户。响应前再检查，防止返回已撤销会话的目录。
            if lab.demo:
                try:
                    result = demo.listing(name, data["path"])
                except PermissionError:
                    raise Problem(403, "此目录不在演示范围内") from None
            else:
                result = list_directory(binding, lab.ssh, data["path"])
            if lab.user(token) != name:
                raise Problem(401, "登录已过期，请重新登录")
            return self.reply(result)
        raise Problem(404, "未找到该资源")

    def do_GET(self):
        try:
            self.dispatch()
        except (Problem, FileAccessError) as exc:
            self.reply({"error": str(exc)}, exc.status)
        except (ValueError, UnicodeError):
            self.reply({"error": "请求格式无效"}, 400)
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            self.reply({"error": "服务暂时不可用，请稍后重试"}, 500)

    do_POST = do_GET


def create_server(lab, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.lab = lab
    return server


def watchdog(port, address, interval):
    """只有本机 HTTP 服务正确响应时才向 systemd 报告就绪和心跳。"""
    if address.startswith("@"):
        address = "\0" + address[1:]
    message = b"READY=1\nWATCHDOG=1"
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notify:
        while True:
            conn = HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                conn.request("GET", "/healthz")
                response = conn.getresponse()
                if response.status == 200 and json.load(response) == {"status": "ok"}:
                    notify.sendto(message, address)
                    message = b"WATCHDOG=1"
            except (OSError, HTTPException, ValueError):
                pass  # 持续失败时由 systemd 的启动或看门狗超时机制恢复。
            finally:
                conn.close()
            time.sleep(interval)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="完全离线的模拟数据")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with create_server(Lab(simulated=args.demo), args.port) as http:
        address = os.environ.pop("NOTIFY_SOCKET", None)
        timeout_us = int(os.environ.pop("WATCHDOG_USEC", "0"))
        if address and timeout_us > 0:
            threading.Thread(target=watchdog, args=(http.server_port, address, timeout_us / 3_000_000),
                             daemon=True).start()
        print(f"LabServer {'模拟' if args.demo else '真实'}  http://127.0.0.1:{http.server_port}", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
