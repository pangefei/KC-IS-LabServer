"""仅供目标机上的受控入口调用。创建新账号，不接管或删除已有账号。"""
import base64
import grp
import os
from pathlib import Path
import platform
import pwd
import re
import stat
import subprocess

HOME = Path("/home")
SKEL = Path("/etc/skel")
DOCKER = Path("/run/docker.sock")
CONDA = Path("/opt/miniconda3/bin/conda")


class HostError(Exception):
    """可向管理员显示的错误，不包含子命令输出。"""


def validate_name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name):
        raise HostError("Linux 账号须以小写字母开头，仅允许小写字母、数字、下划线和短横线，最多 32 位")
    return name


def _run(args, error, **identity):
    try:
        result = subprocess.run(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
            timeout=25, check=True, **identity,
        )
        return result.stdout.decode()
    except (OSError, subprocess.SubprocessError, ValueError):
        raise HostError(error) from None


def _check_ssh(name):
    output = _run(["/usr/sbin/sshd", "-T", "-C", f"user={name}"], "无法核验 SSH 认证策略")
    config = dict(line.split(None, 1) for line in output.splitlines() if " " in line.strip())
    methods = config.get("authenticationmethods")
    other = ("passwordauthentication", "kbdinteractiveauthentication",
             "hostbasedauthentication", "gssapiauthentication", "permitemptypasswords")
    if methods != "publickey" and not (methods == "any" and all(config.get(k) == "no" for k in other)):
        raise HostError("当前 SSH 认证策略未限定为仅公钥登录")
    if (config.get("pubkeyauthentication") != "yes" or
            "ssh-ed25519" not in config.get("pubkeyacceptedalgorithms", "").split(",")):
        raise HostError("SSH 未允许 Ed25519 公钥登录")
    paths = set(config.get("authorizedkeysfile", "").split())
    primary = {".ssh/authorized_keys", "%h/.ssh/authorized_keys",
               f"/home/{name}/.ssh/authorized_keys", "/home/%u/.ssh/authorized_keys"}
    if not paths.intersection(primary) or paths - primary - {".ssh/authorized_keys2"}:
        raise HostError("SSH 未使用预期的个人公钥文件")


def _check_access(uid, gid, groups):
    # 只检查路径和权限，不以新用户或 root 执行共享软件。
    identity = dict(user=uid, group=gid, extra_groups=groups)
    _run(["/usr/bin/test", "-w", str(DOCKER)], "Docker 套接字不可写", **identity)
    for flag in ("-r", "-x"):
        _run(["/usr/bin/test", flag, str(CONDA)], "Conda 入口不可读、不可执行或上级目录不可进入", **identity)


def _preflight(name, home):
    release = platform.freedesktop_os_release()
    if os.geteuid() != 0 or release.get("ID") != "ubuntu" or release.get("VERSION_ID") != "24.04":
        raise HostError("仅支持 Ubuntu 24.04 的受控管理员入口")
    for lookup in (pwd.getpwnam, grp.getgrnam):
        try:
            lookup(name)
        except KeyError:
            continue
        raise HostError("同名 Linux 账号或用户组已存在")
    parent = HOME.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_mode & 0o022:
        raise HostError("家目录上级路径的类型、属主或权限不符合要求")
    if os.path.lexists(home):
        raise HostError("同名家目录或链接已存在")
    if os.path.lexists(SKEL / ".ssh"):
        raise HostError("系统账号模板含 SSH 配置，拒绝继承")
    try:
        groups = [grp.getgrnam(g).gr_gid for g in ("docker", "conda")]
    except KeyError:
        raise HostError("缺少 docker 或 conda 组") from None
    if 0 in groups or groups[0] == groups[1]:
        raise HostError("docker 或 conda 组编号异常")
    if not DOCKER.is_socket() or not CONDA.is_file():
        raise HostError("未找到 Docker 套接字或 Conda 入口")
    # Ubuntu 的 nobody 身份预检附加组权限。创建后再按实际身份复核。
    _check_access(65534, 65534, groups)
    _check_ssh(name)
    return groups


def _publish(home, account, key):
    ssh = home / ".ssh"
    ssh.mkdir(mode=0o700)  # 已有文件、目录或链接一律拒绝。
    directory = os.open(ssh, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if os.fstat(directory).st_uid != 0:
            raise HostError("新建的 SSH 目录属主异常")
        os.fchmod(directory, 0o700)
        fd = os.open("authorized_keys", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(fd, 0o600)
            os.fchown(fd, account.pw_uid, account.pw_gid)
            stream.write((key + "\n").encode("ascii"))
        os.fchown(directory, account.pw_uid, account.pw_gid)
    finally:
        os.close(directory)


def create_account(name, public_key):
    validate_name(name)
    match = isinstance(public_key, str) and re.fullmatch(r"ssh-ed25519 ([A-Za-z0-9+/]{68})\n?", public_key)
    if not match or not base64.b64decode(match[1]).startswith(b"\0\0\0\x0bssh-ed25519\0\0\0\x20"):
        raise HostError("需要单行且不含注释的 Ed25519 公钥")
    home = HOME / name
    started = False
    try:
        groups = _preflight(name, home)
        started = True
        _run(["/usr/sbin/adduser", "--disabled-password", "--comment", "", "--home", str(home), name],
             "添加 Linux 账号失败")
        account = pwd.getpwnam(name)
        uid, gid = account.pw_uid, account.pw_gid
        own_group = grp.getgrnam(name)
        info = home.lstat()
        if (uid < 1000 or gid < 1000 or gid != own_group.gr_gid or gid in groups
                or any(member != name for member in own_group.gr_mem)
                or account.pw_dir != str(home) or not stat.S_ISDIR(info.st_mode)
                or (info.st_uid, info.st_gid) != (uid, gid)):
            raise HostError("新账号、个人用户组或家目录不符合要求")
        home.chmod(stat.S_IMODE(info.st_mode) & ~0o022)
        if os.path.lexists(home / ".ssh"):
            raise HostError("新家目录已有 SSH 配置，拒绝覆盖")
        # Ubuntu 24.04 的 adduser 默认还会加入 users 组。拒绝其他继承的权限。
        initial = set(os.getgrouplist(name, gid))
        if initial != {gid} and (0 in initial or initial != {gid, grp.getgrnam("users").gr_gid}):
            raise HostError("新账号已有意外的附加组")
        _check_access(uid, gid, groups)
        # 仅针对刚创建的账号。NP 是无效密码占位符，不带非 PAM 模式的锁定前缀。
        _run(["/usr/sbin/usermod", "-a", "-G", "docker,conda", "-p", "NP", name],
             "设置附加组和禁用口令失败")
        entry = _run(["/usr/bin/getent", "shadow", name], "无法确认口令状态")
        if entry.split(":")[:2] != [name, "NP"]:
            raise HostError("新账号的口令状态异常")
        if set(os.getgrouplist(name, gid)) != initial.union(groups):
            raise HostError("新账号的附加组与预期不符")
        _check_ssh(name)
        _publish(home, account, public_key.rstrip("\n"))
    except (HostError, OSError, KeyError, ValueError) as exc:
        message = str(exc) if isinstance(exc, HostError) else "无法核实系统账号、路径或权限"
        if started:
            message += "。账号可能已部分创建，请管理员人工核查，系统不会自动删除账号"
        raise HostError(message) from None
