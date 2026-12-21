"""平台凭据和资料沿用每人一份私有 JSON。Linux 身份单独保存在主机配置中。"""
import argparse
from contextlib import contextmanager
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile

PRIVATE = Path(__file__).resolve().parent.parent / "private"


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt),
                          n=2**14, r=8, p=1, dklen=32).hex()


def password_record(password):
    salt = secrets.token_hex(16)
    return {"salt": salt, "digest": digest(password, salt)}


def save_record(directory, name, record):
    dest = directory / f"login-{name}.local.json"
    with tempfile.NamedTemporaryFile("w", dir=directory, delete=False) as tmp:
        json.dump(record, tmp, ensure_ascii=False)
    Path(tmp.name).replace(dest)


@contextmanager
def account_write(directory):
    """终端和网页共用同一把锁，避免旧资料覆盖刚更新的凭据或账号状态。"""
    if directory is None:
        yield
        return
    with (directory / ".accounts.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def set_password(directory, name, password):
    # 可信终端核验身份后重新设置个人密码，同时解除管理员重置产生的文件暂停。
    with account_write(directory):
        rec = credentials(directory, name)
        updated = password_record(password)
        if "profile" in rec:
            updated["profile"] = rec["profile"]
        save_record(directory, name, updated)
        return updated.get("profile", {}).get("enabled", True)


def credentials(directory, name):
    try:
        return json.loads((directory / f"login-{name}.local.json").read_text())
    except FileNotFoundError:
        return {}


def account_names(directory, seeds):
    names = set(seeds)
    for path in directory.glob("login-*.local.json"):
        name = path.name[len("login-"):-len(".local.json")]
        if name not in names and "profile" in credentials(directory, name):
            names.add(name)
    return names


if __name__ == "__main__":
    os.umask(0o077)
    users = json.loads((PRIVATE / "labserver.local.json").read_text())["users"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=sorted(account_names(PRIVATE, users)))
    args = parser.parse_args()
    if not sys.stdin.isatty():
        sys.exit("请使用本人终端设置密码。")
    pwd = getpass.getpass("新的 LabServer 密码（至少 12 位，请勿复用 Linux 密码） ")
    if not pwd.strip() or len(pwd) < 12 or len(pwd) > 256 or pwd != getpass.getpass("再次输入密码 "):
        sys.exit("密码长度不合要求或两次输入不一致，未保存。")
    enabled = set_password(PRIVATE, args.name, pwd)
    print("已保存。可直接登录，无需重启。" if enabled else "已保存。账号仍为停用状态，请联系管理员启用。")
