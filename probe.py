"""经标准输入执行的一次性 Linux 采样脚本。仅使用 Python 标准库。"""

import csv
import json
import math
import os
from pathlib import Path
import subprocess
import time


def cpu_ticks():
    with open("/proc/stat") as f:
        # guest 已计入 user 和 nice，因此只取前八列。idle 和 iowait 都不计作繁忙。
        ticks = list(map(int, f.readline().split()[1:9]))
    return sum(ticks), ticks[3] + ticks[4]


def memory():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        if key in ("MemTotal", "MemAvailable"):
            values[key] = int(value.split()[0])
    total = values["MemTotal"]
    return {"total": round(total / 2**20, 2),
            "used": round((total - values["MemAvailable"]) / 2**20, 2)}


def disks(mounts, issues=None):
    if issues is None:
        issues = []
    result = []
    devices = set()
    for path in dict.fromkeys(mounts):
        try:
            if not os.path.ismount(path):
                issues.append({"path": path, "reason": "未挂载或路径不可达"})
                continue
            device = os.stat(path).st_dev
            if device in devices:
                issues.append({"path": path, "reason": "与已统计的文件系统重复"})
                continue
            fs = os.statvfs(path)
        except OSError:
            issues.append({"path": path, "reason": "无法读取文件系统信息"})
            continue
        if (fs.f_frsize <= 0 or fs.f_blocks <= 0
                or not 0 <= fs.f_bavail <= fs.f_bfree <= fs.f_blocks):
            issues.append({"path": path, "reason": "容量计数异常"})
            continue
        devices.add(device)
        used = fs.f_blocks - fs.f_bfree
        # df -i 的使用率按全部 inode 计算，可用数则只取普通用户的份额。
        inode_usage = inodes_free = None
        if fs.f_files > 0 and 0 <= fs.f_ffree <= fs.f_files:
            inode_usage = math.ceil(100 * (fs.f_files - fs.f_ffree) / fs.f_files)
            if 0 <= fs.f_favail <= fs.f_ffree:
                inodes_free = fs.f_favail
        # 与 df 一样，保留块不计入普通用户的可用空间。
        result.append({
            "path": path,
            "total": round(fs.f_blocks * fs.f_frsize / 2**30, 2),
            "free": round(fs.f_bavail * fs.f_frsize / 2**30, 2),
            "usage": math.ceil(100 * used / max(1, used + fs.f_bavail)),
            "inode_usage": inode_usage,
            "inodes_free": inodes_free,
        })
    return result


def gpus():
    fields = "index,name,memory.total,memory.free,utilization.gpu,driver_version"
    output = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=" + fields, "--format=csv,noheader,nounits"],
        text=True, stderr=subprocess.DEVNULL, timeout=8,
    )
    result = []
    for row in csv.reader(output.splitlines(), skipinitialspace=True):
        index, name, total, free, usage, driver = row
        result.append({
            "index": int(index), "name": name, "driver": driver,
            "total": int(total) if total.isdigit() else None,
            "free": int(free) if free.isdigit() else None,
            "usage": int(usage) if usage.isdigit() else None,
        })
    return result


def collect(mounts):
    start_total, start_idle = cpu_ticks()
    with open("/proc/cpuinfo") as f:
        model = next((line.split(":", 1)[1].strip() for line in f
                      if line.startswith("model name")), "未知")
    errors = []
    disk_issues = []
    volumes = disks(mounts, disk_issues)
    if len(volumes) < len(mounts):
        errors.append("部分挂载点不可用或重复")
    try:
        cards = gpus()
    except (OSError, subprocess.SubprocessError, ValueError, csv.Error):
        cards = []
    if not cards:
        errors.append("GPU 采集失败")
    elif any(None in card.values() for card in cards):
        errors.append("部分显存或 GPU 负载未知")
    time.sleep(0.25)
    total, idle = cpu_ticks()
    elapsed = total - start_total
    usage = None
    if elapsed > 0:
        usage = round(100 * (1 - (idle - start_idle) / elapsed), 1)
        usage = min(100, max(0, usage))
    else:
        errors.append("CPU 负载未知")
    return {
        "cpu": {"name": model, "cores": len(os.sched_getaffinity(0)), "usage": usage},
        "memory": memory(), "disks": volumes, "disk_issues": disk_issues, "gpus": cards,
        "error": "，".join(errors) or None,
    }
