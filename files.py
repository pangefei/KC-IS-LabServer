"""List one directory through an account-bound OpenSSH SFTP v3 session."""
import io
import os
import pwd
import re
import stat
import struct
import subprocess
from threading import Timer


MAX_ENTRIES = 1000
TIMEOUT = 12
INIT, VERSION, CLOSE, OPENDIR, READDIR, REALPATH, STAT = 1, 2, 4, 11, 12, 16, 17
STATUS, HANDLE, NAME, ATTRS = 101, 102, 104, 105


class FileAccessError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _command(binding, ssh_config):
    if not binding or not binding.get("alias") or not binding.get("user"):
        raise FileAccessError(403, "尚未关联这台服务器的个人账号")
    alias, user = binding["alias"], binding["user"]
    if alias == "local":
        account = pwd.getpwuid(os.geteuid())
        if user != account.pw_name:
            raise FileAccessError(403, "本机身份与绑定账号不一致")
        return ["/usr/lib/openssh/sftp-server", "-R"], account.pw_dir
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", alias):
        raise FileAccessError(403, "服务器别名无效")
    return [
        "ssh", "-F", str(ssh_config), "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
        "-oClearAllForwardings=yes", "-oForwardAgent=no", "-oControlPath=none",
        "-oProxyCommand=none", "-oConnectTimeout=7", "-l", user, "-s", alias, "sftp",
    ], None


def _uint(stream):
    return struct.unpack(">I", stream.read(4))[0]


def _string(stream):
    size = _uint(stream)
    value = stream.read(size)
    if len(value) != size:
        raise EOFError
    return value


def _attrs(stream):
    flags = _uint(stream)
    size = struct.unpack(">Q", stream.read(8))[0] if flags & 1 else 0
    if flags & 2:
        stream.read(8)  # uid, gid
    mode = _uint(stream) if flags & 4 else 0
    mtime = struct.unpack(">II", stream.read(8))[1] if flags & 8 else 0
    if flags & 0x80000000:
        for _ in range(_uint(stream)):
            _string(stream)
            _string(stream)
    return mode, size, mtime


def _entry(stream):
    raw_name = _string(stream)
    _string(stream)  # Discard the human-readable longname. Use structured metadata.
    mode, size, mtime = _attrs(stream)
    kinds = {stat.S_IFDIR: "dir", stat.S_IFREG: "file", stat.S_IFLNK: "link"}
    kind = kinds.get(stat.S_IFMT(mode), "other")
    try:
        name = raw_name.decode()
    except UnicodeDecodeError:
        name, kind = raw_name.decode(errors="replace"), "other"
    return {"name": name, "type": kind, "size": size, "mtime": mtime}


class _SFTP:
    """Frame paths as binary strings, never as shell or interactive SFTP commands."""

    def __init__(self, process):
        self.process = process
        self.sequence = 0
        reply = self._exchange(struct.pack(">BI", INIT, 3))
        if struct.unpack(">BI", reply.read(5)) != (VERSION, 3):
            raise ValueError

    def _exchange(self, packet):
        self.process.stdin.write(struct.pack(">I", len(packet)) + packet)
        self.process.stdin.flush()
        size = _uint(self.process.stdout)
        if size < 5 or size > 1024 * 1024:
            raise ValueError
        data = self.process.stdout.read(size)
        if len(data) != size:
            raise EOFError
        return io.BytesIO(data)

    def _request(self, op, argument, expected):
        self.sequence += 1
        reply = self._exchange(struct.pack(">BII", op, self.sequence, len(argument)) + argument)
        kind, seq = struct.unpack(">BI", reply.read(5))
        if seq != self.sequence:
            raise ValueError
        if kind == STATUS:
            code = _uint(reply)
            if (op == READDIR and code == 1) or (op == CLOSE and code == 0):
                return None
            if code == 2:
                raise FileAccessError(404, "目录不存在")
            if code == 3:
                raise FileAccessError(403, "当前 Linux 账号无权访问此目录")
            if op == OPENDIR and code == 4:
                raise FileAccessError(400, "无法打开该路径，请选择目录")
            raise FileAccessError(502, "服务器无法完成目录查询")
        if kind != expected:
            raise ValueError
        return reply

    def _realpath(self, path):
        reply = self._request(REALPATH, path.encode(), NAME)
        if _uint(reply) != 1:
            raise ValueError
        return _string(reply).decode()

    def directory(self, path):
        home = self._realpath(".")
        path = self._realpath(path) if path else home
        mode, _, _ = _attrs(self._request(STAT, path.encode(), ATTRS))
        if mode and not stat.S_ISDIR(mode):
            raise FileAccessError(400, "此路径不是目录")
        handle = _string(self._request(OPENDIR, path.encode(), HANDLE))
        entries = []
        truncated = False
        while not truncated:
            reply = self._request(READDIR, handle, NAME)
            if reply is None:
                break
            count = _uint(reply)
            if not count:
                raise ValueError
            for _ in range(count):
                item = _entry(reply)
                if item["name"] in (".", ".."):
                    continue
                if len(entries) == MAX_ENTRIES:
                    truncated = True
                    break
                entries.append(item)
        self._request(CLOSE, handle, STATUS)
        entries.sort(key=lambda item: (item["type"] != "dir", item["name"].casefold()))
        return {"home": home, "path": path, "entries": entries, "truncated": truncated}


def list_directory(binding, ssh_config, path):
    if not isinstance(path, str) or (path and not path.startswith("/")) or "\0" in path:
        raise FileAccessError(400, "请输入绝对路径")
    try:
        length = len(path.encode())
    except UnicodeEncodeError:
        raise FileAccessError(400, "路径编码无效") from None
    if length > 4096:
        raise FileAccessError(400, "路径过长")
    command, cwd = _command(binding, ssh_config)
    try:
        process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        raise FileAccessError(502, "无法启动个人 SFTP 会话") from None
    deadline = Timer(TIMEOUT, process.kill)
    deadline.start()
    try:
        with process:
            return _SFTP(process).directory(path)
    except (OSError, EOFError, ValueError, struct.error):
        if process.returncode == -9:
            raise FileAccessError(504, "目录查询超时") from None
        raise FileAccessError(502, "SFTP 连接或认证失败") from None
    finally:
        deadline.cancel()
