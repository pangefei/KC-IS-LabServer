"""本地挂载点容量历史。只存实测值，不平滑或补齐未采样的时段。"""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3


BUCKET = 5 * 60
WEEK = 7 * 24 * 3600


class StorageHistory:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _database(self):
        if not self.path.exists():
            self.path.touch(mode=0o600)
        with closing(sqlite3.connect(self.path, timeout=0.2)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS samples (
                    host INTEGER, path TEXT, bucket INTEGER,
                    sampled_at INTEGER NOT NULL, free REAL NOT NULL, total REAL NOT NULL,
                    PRIMARY KEY (host, path, bucket)
                ) WITHOUT ROWID
            """)
            yield db

    def record(self, host_id, sampled_at, disks):
        if sampled_at is None:
            return {}
        stamp = int(sampled_at)
        rows = []
        for disk in disks:
            path, free, total = disk.get("path"), disk.get("free"), disk.get("total")
            if (isinstance(path, str) and path.startswith("/")
                    and type(free) in (int, float) and type(total) in (int, float)
                    and 0 <= free <= total and 0 < total < float("inf")):
                rows.append((host_id, path, stamp // BUCKET, stamp, free, total))
        if not rows and not self.path.exists():
            return {}
        with self._database() as db:
            db.executemany("""
                INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (host, path, bucket) DO UPDATE SET
                    sampled_at = excluded.sampled_at, free = excluded.free, total = excluded.total
                WHERE excluded.sampled_at >= samples.sampled_at
            """, rows)
            # 各主机刷新可能乱序。延迟到达的旧读数不能把保留窗口往回推。
            db.execute("""
                DELETE FROM samples
                WHERE sampled_at < max(?, (SELECT max(sampled_at) FROM samples)) - ?
            """, (stamp, WEEK))
            # 只比较近 24 小时内至少两次采样、总容量未变的分区。
            first = db.execute("""
                WITH starts AS (
                    SELECT path, min(bucket) AS bucket FROM samples
                    WHERE host = ? AND sampled_at BETWEEN ? AND ?
                    GROUP BY path HAVING count(*) >= 2 AND min(total) = max(total)
                )
                SELECT path, sampled_at, free FROM samples JOIN starts USING (path, bucket)
                WHERE host = ?
            """, (host_id, stamp - 86400, stamp, host_id))
            return {path: [start, free] for path, start, free in first}

    def series(self, host_id, path, now):
        if not self.path.exists():
            return []
        with self._database() as db:
            rows = db.execute("""
                SELECT sampled_at, free, total FROM samples
                WHERE host = ? AND path = ? AND sampled_at BETWEEN ? AND ?
                ORDER BY bucket
            """, (host_id, path, now - WEEK, now))
            return [list(row) for row in rows]
