"""管理员可以分配平台角色，不能在网页上更换个人 SSH 身份。"""
import re
import secrets
import time

from account import account_names, credentials, digest, password_record, save_record


class Problem(Exception):
    def __init__(self, status, text):
        self.status = status
        super().__init__(text)


def check_fields(data, required, optional=()):
    if not set(required) <= data.keys() <= set(required).union(optional):
        raise Problem(400, "请求字段不正确")


def check_password(password):
    if not isinstance(password, str) or not password.strip() or not 12 <= len(password) <= 256:
        raise Problem(400, "平台密码须为 12 到 256 个字符，不能全为空格")


def profile(data, previous):
    label = data["label"]
    role = data.get("role", previous.get("role", "member"))
    email = data.get("email", previous.get("email", ""))
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 40 or not label.strip().isprintable():
        raise Problem(400, "显示名应为 1 到 40 个可显示字符")
    if not isinstance(email, str) or len(email) > 120 or (
            email.strip() and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email.strip())):
        raise Problem(400, "请输入有效的邮箱或留空")
    if role not in ("admin", "member"):
        raise Problem(400, "无效的角色")
    return dict(label=label.strip(), role=role, email=email.strip(), enabled=previous.get("enabled", True))


class Accounts:
    """真实模式只写平台账号文件。模拟模式用独立的内存记录。"""

    def __init__(self, directory, seeds):
        self.directory = directory
        self.seeds = seeds
        if directory is None:
            self.memory = {name: password_record("demo") for name in seeds}
            self.names = set(seeds)
        else:
            self.names = account_names(directory, seeds)

    def read(self, name):
        if not isinstance(name, str) or name not in self.names:
            return {}
        if self.directory is None:
            return self.memory[name].copy()
        return credentials(self.directory, name)

    def write(self, name, record):
        if self.directory is None:
            self.memory[name] = record
        else:
            save_record(self.directory, name, record)
        self.names.add(name)

    def bindings(self, name):
        return self.seeds.get(name, {}).get("bindings", {})

    def view(self, name, record=None):
        if record is None:
            record = self.read(name)
        info = record.get("profile", self.seeds.get(name, {}))
        enabled = info.get("enabled", True)
        expires = record.get("expires_at")
        locked = record.get("files_locked", False)
        if not enabled:
            state = "disabled"
        elif expires:
            state = "pending" if expires > time.time() else "expired"
        else:
            state = "active" if "digest" in record else "uninitialized"
        return dict(name=name, label=info["label"], role=info["role"], email=info.get("email", ""),
                    enabled=enabled, state=state, expires_at=expires, files_locked=locked,
                    connected=[] if locked else [int(k) for k in self.bindings(name)])

    def verify(self, name, value, setup=False):
        if not isinstance(name, str) or not isinstance(value, str) or len(value) > 256:
            raise Problem(400, "无效的账号或凭据")
        rec = self.read(name)
        supplied = digest(value, rec.get("salt", "00" * 16))
        if secrets.compare_digest(supplied, rec.get("digest", "")):
            wanted = "pending" if setup else "active"
            if self.view(name, rec)["state"] == wanted:
                return rec
        return None

    def manage(self, actor, action, data):
        """只允许预定义字段。登录名是不可变的账号标识。"""
        name = data.get("name")
        if not isinstance(name, str):
            raise Problem(400, "缺少账号")
        if action == "create":
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", name):
                raise Problem(400, "账号须以字母或数字开头，可使用字母、数字、下划线和短横线，最多 32 位")
            if name.lower() in {n.lower() for n in self.names}:
                raise Problem(409, "此账号已存在")
            rec, info = {}, {}
        else:
            if name not in self.names:
                raise Problem(404, "用户不存在")
            rec = self.read(name)
            info = self.view(name, rec)
            if name == actor and (action != "edit" or data.get("role", info["role"]) != info["role"]):
                raise Problem(403, "不能更改自己的角色、停用或重置自己，请使用个人密码入口")

        if action in ("create", "edit"):
            check_fields(data, ["name", "label"], ["email", "role"])
            rec["profile"] = profile(data, info)
        elif action == "status":
            check_fields(data, ["name", "enabled"])
            if type(data["enabled"]) is not bool:
                raise Problem(400, "无效的账号状态")
            rec["profile"] = dict(profile(info, info), enabled=data["enabled"])
            if not data["enabled"] and rec.get("expires_at"):
                for key in ("salt", "digest", "expires_at"):
                    rec.pop(key, None)
        elif action in ("reset", "logout"):
            check_fields(data, ["name"])
            if action == "logout":
                return {"ok": True}, True
            if not info["enabled"]:
                raise Problem(409, "请先启用该账号")
        else:
            raise Problem(404, "未知用户操作")

        if action in ("create", "reset"):
            code = secrets.token_urlsafe(18)
            expires = int(time.time()) + (86400 if action == "create" else 1800)
            # 设置码与密码共用摘要字段，签发时立即废止旧口令和上一个设置码。
            rec.update(password_record(code), expires_at=expires)
            if self.bindings(name):
                rec["files_locked"] = True
            self.write(name, rec)
            return {"user": self.view(name, rec), "code": code, "expires_at": expires}, True

        self.write(name, rec)
        revoke = action == "status" or rec["profile"]["role"] != info["role"]
        return {"ok": True}, revoke
