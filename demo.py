"""完全离线的固定样例。没有真实账号、主机地址、文件名或登录通道。"""
import math
import time

USERS = {
    "admin": {"role": "admin", "label": "演示管理员", "bindings": {"2": {}, "3": {}, "4": {}}},
    "member": {"role": "member", "label": "演示成员", "bindings": {"2": {}, "4": {}}},
}


VOLUMES = {
    2: [("/", 960, 38, 96, 36), ("/mnt/data", 2048, 580, 72, 43)],
    3: [("/", 1800, 142, 93, 58), ("/mnt/data", 7200, 3456, 52, 12)],
    4: [("/", 960, 228, 77, 29), ("/mnt/data", 2048, 31, 99, 68),
        ("/mnt/scratch", 2048, 680, 67, 96)],
}


def storage_series(host, path, now):
    # 固定趋势中间留出一段没有采样的时间，以便在演示中检查断点。
    _, total, free, _usage, _inode = next(d for d in VOLUMES[host] if d[0] == path)
    rate = 0.4 if host == 4 and path == "/mnt/data" else (0.12 if path == "/" else -0.06)
    return [[now - i * 300, round(free + rate * min(i, 430) + 4 * math.sin(i / 6), 2), total]
            for i in [*range(460, 419, -1), *range(120, -1, -1)] if not 46 <= i <= 57]


class DemoMonitor:
    interval = 60

    def snapshot(self):
        now = int(time.time())
        hosts = []
        for num, name, cpu, cores, mem, cpu_pct, free in [
            (2, "二号机", "AMD EPYC 7542", 128, 128, 28, [22.6, 18.4]),
            (3, "三号机", "Intel Core i9-13900K", 32, 64, 13, [12.3, 23.2]),
            (4, "四号机", "Intel Xeon w5-3423", 24, 256, 67, [4.6, 7.8, 9.2, 16.8]),
        ]:
            cards = [dict(index=i, name="RTX 3090" if num == 4 else "RTX 4090",
                          total=24576, free=int(v * 1024), usage=[12, 68, 91, 74][i] if num == 4
                          else [32, 5][i], driver="模拟") for i, v in enumerate(free)]
            disks = [dict(path=path, total=total, free=space, usage=usage, inode_usage=inode,
                          inodes_free=(100 - inode) * 150000)
                     for path, total, space, usage, inode in VOLUMES[num]]
            baselines = {d["path"]: next(row[:2] for row in storage_series(num, d["path"], now)
                                         if row[0] >= now - 86400) for d in disks}
            hosts.append(dict(id=num, name=name, baselines=baselines, cpu=dict(name=cpu, cores=cores, usage=cpu_pct),
                              memory=dict(total=mem, used=mem * 0.42), gpus=cards, disks=disks,
                              status="online", sampled_at=now, disk_issues=[], error=None))
        return hosts


def listing(name, path):
    home = "/home/" + name
    path = path or home
    now = int(time.time()) - 3600
    tree = {
        "/": ["home/", "mnt/"], "/home": [name + "/"], "/mnt": ["data/"],
        "/mnt/data": ["共享数据集/", "索引.csv"], "/mnt/data/共享数据集": ["示例标注.json"],
        home: ["datasets/", "experiments/", "笔记/", "README.md", "config.yaml", ".profile"],
        home + "/datasets": ["train/", "labels.csv"], home + "/datasets/train": [],
        home + "/experiments": ["metrics.csv", "model.py"], home + "/笔记": ["进度.md"],
    }
    if path not in tree:
        raise PermissionError
    entries = [dict(name=item.rstrip("/"), type="dir" if item.endswith("/") else "file",
                    size=2048 + i * 478, mtime=now - i*300) for i, item in enumerate(tree[path])]
    return dict(home=home, path=path, entries=entries, truncated=False)
