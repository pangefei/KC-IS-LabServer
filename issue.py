"""目标机的单次开通程序。管理员在终端指定账号和机器，网页通过本机套接字领取结果。"""
import argparse
import json
import os
from pathlib import Path
import pwd
import resource
import secrets
import socket
import struct
import subprocess
import sys
import tempfile

if __name__ == "__main__":
    # 以 python3 -I -B -S 执行。部署目录与两个程序都须由 root 控制。
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from host_accounts import HostError, create_account, validate_name


def make_key(name, host, scratch="/run"):
    def keygen(*args):
        return subprocess.run(
            ["/usr/bin/ssh-keygen", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True,
            env={"PATH": "/usr/bin", "SSH_ASKPASS_REQUIRE": "never"},
            start_new_session=True, timeout=15, check=True).stdout

    with tempfile.TemporaryDirectory(dir=scratch) as folder:
        path = Path(folder) / "key"
        keygen("-q", "-t", "ed25519", "-N", "", "-f", path, "-C", f"{name}@machine{host}")
        public = keygen("-y", "-f", path).split()[:2]
        if public != path.with_suffix(".pub").read_text().split()[:2]:
            raise HostError("密钥校验失败，未创建账号")
        fingerprint = keygen("-lf", path.with_suffix(".pub"), "-E", "sha256").split()[1]
        return " ".join(public), dict(private_key=path.read_text(), fingerprint=fingerprint)


def socket_path(host, name):
    validate_name(name)
    if type(host) is not int or host not in (2, 3, 4):
        raise HostError("无效的主机编号")
    return f"/run/labserver-issue-{host}-{name}.sock"


def peer_uid(conn):
    return struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


def issue(conn, uid, code, name, host):
    if peer_uid(conn) != uid:
        raise HostError("开通请求身份不符")
    conn.settimeout(5)
    with conn.makefile("rb") as stream:
        supplied = stream.readline(64)
    if not secrets.compare_digest(supplied, (code + "\n").encode()):
        raise HostError("授权码不正确，未创建账号。请重新进行终端授权")
    public, result = make_key(name, host)
    create_account(name, public)
    return result


def approve(host, name, client):
    if os.geteuid() != 0 or not sys.stdout.isatty():
        raise HostError("请由管理员在目标机交互终端授权")
    uid = pwd.getpwnam(client).pw_uid
    path = socket_path(host, name)
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(path)
        try:
            os.chmod(path, 0o600)
            os.chown(path, uid, -1)
            listener.listen(1)
            listener.settimeout(180)
            code = secrets.token_urlsafe(16)
            print(f"已授权 {client} 在 {host} 号机为 {name} 开通 Docker 和 Conda，含主机 root 级能力。")
            print("请在 3 分钟内将本次授权码填入开通页面", code, flush=True)
            conn, _ = listener.accept()
        finally:
            os.unlink(path)
    with conn:
        try:
            result = issue(conn, uid, code, name, host)
        except HostError as error:
            conn.sendall(json.dumps({"error": str(error)}).encode())
            raise
        print(f"已创建 {name}，请到网页下载私钥并核对指纹 {result['fingerprint']}", flush=True)
        conn.sendall(json.dumps(result).encode())


def receive(host, name, code):
    path = socket_path(host, name)
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(90)
        try:
            conn.connect(path)
        except (FileNotFoundError, ConnectionRefusedError, PermissionError):
            raise HostError("目标机尚未授权或授权已过期，请在目标机管理员终端确认本次开通") from None
        if peer_uid(conn) != 0:
            raise HostError("目标机授权程序身份不符")
        conn.sendall((code + "\n").encode())
        with conn.makefile("rb") as stream:
            return json.loads(stream.read(8192))


def main():
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    auth = commands.add_parser("approve", help="仅授权一次指定的 Linux 账号")
    auth.add_argument("host", type=int, choices=[2, 3, 4])
    auth.add_argument("name", help="新成员的 Linux 用户名")
    auth.add_argument("client", help="本机接收密钥的 LabServer 运行或 SSH 账号")
    commands.add_parser("client", help="仅供平台调用")
    args = parser.parse_args()
    if args.command == "client":
        if sys.stdout.isatty():
            sys.exit("此入口仅供平台调用")
        data = json.load(sys.stdin)
        try:
            result = receive(data["id"], data["name"], data["approval"])
        except HostError as error:
            result = {"error": str(error)}
        print(json.dumps(result))
        return
    try:
        approve(args.host, args.name, args.client)
    except KeyError:
        sys.exit("请核实目标机上的平台运行账号")
    except TimeoutError:
        sys.exit("授权已过期")
    except HostError as error:
        sys.exit(str(error))
    except (OSError, subprocess.SubprocessError):
        sys.exit("开通或交付中断，请核查目标机账号和授权状态")


if __name__ == "__main__":
    main()
