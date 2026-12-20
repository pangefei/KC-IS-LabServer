"""完全离线的固定样例。没有真实账号、主机地址、文件名或登录通道。"""
import time

USERS = {
    "admin": {"role": "admin", "label": "演示管理员", "bindings": {"2": {}, "3": {}, "4": {}}},
    "member": {"role": "member", "label": "演示成员", "bindings": {"2": {}, "4": {}}},
}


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
            disks = [dict(path="/", total=1024, free=360, usage=65),
                     dict(path="/mnt/data", total=2048, free=120, usage=94)]
            hosts.append(dict(id=num, name=name, cpu=dict(name=cpu, cores=cores, usage=cpu_pct),
                              memory=dict(total=mem, used=mem * 0.42), gpus=cards, disks=disks,
                              status="online", sampled_at=now, error=None))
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
