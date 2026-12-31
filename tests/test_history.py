from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from history import StorageHistory


def disk(free, path="/", total=100):
    return {"path": path, "free": free, "total": total}


class StorageHistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "history.sqlite"
        self.history = StorageHistory(self.path)

    def test_empty_and_failed_readings_create_no_points(self):
        self.assertFalse(self.path.exists())
        self.history.record(2, None, [disk(8)])
        self.history.record(2, 601, [])
        self.history.record(2, 802, [disk(None), disk(float("nan")), disk(1, total=0)])
        self.assertEqual(self.history.series(2, "/", 1000), [])
        self.assertFalse(self.path.exists())

    def test_last_sample_in_each_bucket_keeps_actual_time_and_gaps(self):
        self.history.record(2, 300, [disk(9)])
        self.history.record(2, 299.9, [disk(11.5)])
        self.history.record(2, 201, [disk(15)])
        self.history.record(2, 1217, [disk(0, total=200)])
        self.assertEqual(self.history.series(2, "/", 1216), [[299, 11.5, 100], [300, 9, 100]])
        self.assertEqual(self.history.series(2, "/", 1217),
                         [[299, 11.5, 100], [300, 9, 100], [1217, 0, 200]])

    def test_independent_hosts_and_mounts_survive_reopen(self):
        self.history.record(2, 600, [disk(12), disk(12), disk(15, "/store"), disk(None, "/lost")])
        self.history.record(3, 600, [disk(2)])
        reopened = StorageHistory(self.path)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(reopened.series(2, "/", 600), [[600, 12, 100]])
        self.assertEqual(reopened.series(3, "/", 600), [[600, 2, 100]])
        self.assertEqual(reopened.series(2, "/store", 600), [[600, 15, 100]])
        self.assertEqual(reopened.series(2, "/lost", 600), [])
        self.assertEqual(reopened.series(3, "/store", 600), [])

    def test_baseline_uses_actual_time_in_last_day_and_same_size(self):
        self.assertEqual(self.history.record(2, 600, [disk(9)]), {})
        self.assertEqual(self.history.record(2, 610, [disk(8)]), {})
        self.assertEqual(self.history.record(2, 1200, [disk(7)]), {"/": [610, 8]})
        self.assertEqual(self.history.record(2, 87011, [disk(6)]), {"/": [1200, 7]})
        self.assertEqual(self.history.record(2, 87500, [disk(4, total=50)]), {})
        self.assertEqual(self.history.record(2, 88500, [disk(9)]), {})

    def test_seven_day_cutoff_prunes_all_hosts_and_late_arrivals(self):
        now = 604800 + 600
        self.history.record(2, 599, [disk(18)])
        self.history.record(2, 600, [disk(17)])
        self.history.record(3, now, [disk(20)])
        self.history.record(2, 599, [disk(19)])
        self.assertEqual(self.history.series(2, "/", 599), [])
        self.assertEqual(self.history.series(2, "/", now), [[600, 17, 100]])
        self.assertEqual(self.history.series(2, "/", now + 1), [])

    def test_database_busy_is_reported_without_overwriting_a_point(self):
        self.history.record(2, 600, [disk(10)])
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("BEGIN EXCLUSIVE")
            with self.assertRaises(sqlite3.OperationalError):
                self.history.record(2, 650, [disk(5)])
        self.assertEqual(self.history.series(2, "/", 700), [[600, 10, 100]])
