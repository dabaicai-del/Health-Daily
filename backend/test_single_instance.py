"""单进程锁的单测。跑法：python backend/test_single_instance.py"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import store  # noqa: E402


class SingleInstance(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._original = store.db_path
        store.db_path = lambda: Path(self._tmp.name) / "lock-test.db"

    def tearDown(self):
        store.db_path = self._original
        self._tmp.cleanup()

    def test_second_acquire_fails(self):
        first = store.acquire_single_instance_lock()
        try:
            with self.assertRaises(RuntimeError) as context:
                store.acquire_single_instance_lock()
            self.assertIn("另一个后端进程", str(context.exception))
        finally:
            first.close()

    def test_lock_is_released_after_close(self):
        first = store.acquire_single_instance_lock()
        first.close()
        second = store.acquire_single_instance_lock()
        second.close()

    def test_lock_file_next_to_db(self):
        handle = store.acquire_single_instance_lock()
        try:
            lock_path = Path(str(store.db_path()) + ".lock")
            self.assertTrue(lock_path.exists())
        finally:
            handle.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
