import datetime
import os
import tempfile
import unittest

from taskbook import service
from taskbook.storage import Store

TODAY = datetime.date(2024, 5, 10)


class ServiceTest(unittest.TestCase):
    def test_add_and_complete(self):
        tasks, a = service.add([], "one due:2024-05-01")
        tasks, b = service.add(tasks, "two")
        self.assertEqual((a.id, b.id), (1, 2))
        tasks, done, follow = service.complete(tasks, 1, TODAY)
        self.assertTrue(done.done)
        self.assertIsNone(follow)
        with self.assertRaises(service.TaskError):
            service.complete(tasks, 1, TODAY)
        with self.assertRaises(service.TaskError):
            service.complete(tasks, 9, TODAY)

    def test_recurring(self):
        tasks, _ = service.add([], "water due:2024-05-01 repeat:1w #plants")
        tasks, done, follow = service.complete(tasks, 1, TODAY)
        self.assertEqual(follow.id, 2)
        self.assertEqual(follow.due, datetime.date(2024, 5, 15))
        self.assertEqual(tasks, [done, follow])

    def test_storage_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(os.path.join(d, "t.jsonl"))
            tasks, _ = service.add([], "one due:2024-05-01 repeat:3d p:1 #a @b")
            store.save(tasks)
            self.assertEqual(store.load(), tasks)
            self.assertEqual(store.load()[0].due, datetime.date(2024, 5, 1))


if __name__ == "__main__":
    unittest.main()
