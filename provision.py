"""平台经本机或校园网 SSH 发送单次授权码。目标机负责建号及签发密钥。"""
import json
import re
import subprocess

from users import Problem, check_fields
from host_accounts import HostError, validate_name


def check_request(lab, data, host):
    check_fields(data, ["name", "id", "current", "confirm", "approval"])
    if data["confirm"] is not True:
        raise Problem(400, "请先确认授予 Docker 和 Conda 权限")
    name = data["name"]
    if not isinstance(data["approval"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{22}", data["approval"]):
        raise Problem(400, "请输入目标机管理员终端显示的本次授权码")
    try:
        validate_name(name)
    except HostError as error:
        raise Problem(400, str(error)) from None
    if name not in lab.accounts.names:
        raise Problem(404, "用户不存在")
    target = lab.who(name)
    if target["role"] != "member" or target["state"] not in ("active", "pending"):
        raise Problem(409, "只允许为已启用或待设置的普通成员开通")
    if target["files_locked"]:
        raise Problem(409, "此成员的文件身份待核验，请先完成核验")
    if str(host) in lab.accounts.bindings(name):
        raise Problem(409, "该成员已有此主机的文件身份，请人工核实")
    if host not in (2, 3, 4) or host in lab.maintenance:
        raise Problem(409, "主机不可用或处于维护状态")
    return name


def provision(alias, ssh_config, host, name, approval):
    cmd = ["/usr/bin/python3", "-I", "-B", "-S", "/usr/local/libexec/labserver/issue.py", "client"]
    if alias != "local":
        if not alias:
            raise Problem(409, "未配置校园网直连主机")
        cmd = ["/usr/bin/ssh", "-F", str(ssh_config), "-o", "BatchMode=yes",
               "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=6",
               "-T", "--", alias, *cmd]
    try:
        request = {"id": host, "name": name, "approval": approval}
        response = subprocess.run(cmd, input=json.dumps(request), text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  check=True, timeout=100)
        result = json.loads(response.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        raise Problem(502, "未收到完整开通结果，请先在目标机核实账号，切勿重复开通") from None
    except (OSError, subprocess.CalledProcessError):
        raise Problem(503, "无法连接目标机的开通程序，请核查直连、部署和账号状态") from None
    if isinstance(result, dict):
        if result.get("error"):
            raise Problem(409, result["error"])
        key = result.get("private_key")
        fingerprint = result.get("fingerprint")
        if (isinstance(key, str) and key.startswith("-----BEGIN OPENSSH PRIVATE KEY-----\n")
                and key.endswith("-----END OPENSSH PRIVATE KEY-----\n")
                and isinstance(fingerprint, str) and re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", fingerprint)):
            return dict(private_key=key, fingerprint=fingerprint, filename=f"{name}_machine{host}.pem")
    raise Problem(502, "密钥交付异常，请在目标机核实账号")
