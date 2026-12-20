"""LabServer 回环开发服务器。"""
import argparse
from http.client import HTTPConnection, HTTPException
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import threading
import time
from urllib.parse import urlsplit

from account import PRIVATE, credentials, digest
import demo
from files import FileAccessError, list_directory
from metrics import Monitor

WEB = Path(__file__).parent / "static"
ASSETS = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
          "/app.js": ("app.js", "text/javascript"), "/mark.svg": ("mark.svg", "image/svg+xml"),
          "/cluster.svg": ("cluster.svg", "image/svg+xml")}
LIFETIME = 8 * 3600


class Problem(Exception):
    def __init__(self, status, text):
        self.status = status
        super().__init__(text)


class Lab:
    def __init__(self, directory=PRIVATE, simulated=False):
        self.directory = directory
        self.demo = simulated
        self.lock = threading.Lock()
        self.sessions = {}
        self.auth_lock = threading.Lock()
        self.failures = []
        self.maintenance = set()
        self.ssh = directory / "ssh_config"
        if simulated:
            self.users = demo.USERS
            self.monitor = demo.DemoMonitor()
            self.ids = {2, 3, 4}
        else:
            config = json.loads((directory / "labserver.local.json").read_text())
            self.users = config["users"]
            self.ids = {h["id"] for h in config["hosts"]}
            self.monitor = Monitor(config["hosts"], self.ssh)
            self.state = directory / "maintenance.local.json"
            if self.state.exists():
                self.maintenance = set(json.loads(self.state.read_text()))

    def login(self, name, password):
        valid = False
        stamp = None
        if not (isinstance(name, str) and isinstance(password, str) and len(password) <= 256):
            raise Problem(400, "请输入账号和密码")
        with self.auth_lock:
            now = time.monotonic()
            self.failures = [t for t in self.failures if now - t < 60]
            if len(self.failures) >= 10:
                raise Problem(429, "尝试次数过多，请稍后再试")
            if self.demo:
                valid = name in self.users and password == "demo"
            else:
                rec = credentials(self.directory, name) if name in self.users else {}
                stamp = rec.get("salt")
                value = digest(password, stamp or "00" * 16)
                valid = secrets.compare_digest(value, rec.get("digest", ""))
            if not valid:
                self.failures.append(now)
                raise Problem(401, "账号或密码不正确，或账号尚未启用")
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v[1] > now}
            self.sessions[token] = (name, now + LIFETIME, stamp)
        return token

    def user(self, token):
        with self.lock:
            current = self.sessions.get(token)
        if current:
            name, expires, stamp = current
            if expires > time.monotonic() and (self.demo or
                    stamp == credentials(self.directory, name).get("salt")):
                return name
        return None

    def who(self, name):
        if not name:
            return None
        u = self.users[name]
        return dict(name=name, label=u["label"], role=u["role"],
                    connected=[int(k) for k in u["bindings"]])

    def hosts(self):
        hosts = self.monitor.snapshot()
        with self.lock:
            for h in hosts:
                h["maintenance"] = h["id"] in self.maintenance
        return dict(hosts=hosts, interval=self.monitor.interval, now=int(time.time()))

    def action(self, name, route, data):
        host = data.get("id")
        if type(host) is not int or host not in self.ids:
            raise Problem(400, "无效的主机编号")
        user = self.users[name]
        if route == "/api/maintenance":
            if user["role"] != "admin":
                raise Problem(403, "需要管理员权限")
            if set(data) != {"id", "enabled"} or type(data["enabled"]) is not bool:
                raise Problem(400, "无效的维护设置")
            with self.lock:
                updated = self.maintenance.copy()
                if data["enabled"]:
                    updated.add(host)
                else:
                    updated.discard(host)
                if not self.demo:
                    temp = self.state.with_suffix(".tmp")
                    temp.write_text(json.dumps(sorted(updated)))
                    temp.replace(self.state)
                self.maintenance = updated
            return {"ok": True}
        if route == "/api/files":
            if set(data) != {"id", "path"} or not isinstance(data["path"], str):
                raise Problem(400, "只支持按主机编号和目录路径查询")
            if str(host) not in user["bindings"]:
                raise Problem(403, "此主机未关联你的个人账号")
            if self.demo:
                try:
                    return demo.listing(name, data["path"])
                except PermissionError:
                    raise Problem(403, "此目录不在演示范围内") from None
            return list_directory(user["bindings"][str(host)], self.ssh, data["path"])
        raise Problem(404, "未知操作")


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
        name = lab.user(token)
        if not post and route == "/api/session":
            return self.reply({"user": lab.who(name), "demo": lab.demo})
        if not name:
            raise Problem(401, "登录已过期，请重新登录")
        if not post and route == "/api/hosts":
            return self.reply(lab.hosts())
        if post:
            return self.reply(lab.action(name, route, data))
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
