"""从本机终端设置平台口令，Linux 登录凭据不进入平台数据库。"""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys

PRIVATE = Path(__file__).resolve().parent.parent / "private"


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt),
                          n=2**14, r=8, p=1, dklen=32).hex()


def set_password(directory, name, password):
    salt = secrets.token_hex(16)
    record = {"salt": salt, "digest": digest(password, salt)}
    dest = directory / f"login-{name}.local.json"
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(record))
    tmp.chmod(0o600)
    tmp.replace(dest)


def credentials(directory, name):
    try:
        return json.loads((directory / f"login-{name}.local.json").read_text())
    except FileNotFoundError:
        return {}


if __name__ == "__main__":
    os.umask(0o077)
    users = json.loads((PRIVATE / "labserver.local.json").read_text())["users"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=sorted(users))
    args = parser.parse_args()
    if not sys.stdin.isatty():
        sys.exit("请使用本人终端设置密码。")
    pwd = getpass.getpass("新的 LabServer 密码（至少 12 位，请勿复用 Linux 密码） ")
    if len(pwd) < 12 or len(pwd) > 256 or pwd != getpass.getpass("再次输入密码 "):
        sys.exit("密码长度不合要求或两次输入不一致，未保存。")
    set_password(PRIVATE, args.name, pwd)
    print("已保存。可直接登录，无需重启。")
