import datetime
import os
import tempfile
import unittest

from taskbook import service
from taskbook.storage import Store


class ServiceTest(unittest.TestCase):
    def test_add_and_complete(self):
        tasks, a = service.add([], "one due:2024-05-01")
        tasks, b = service.add(tasks, "two")
        self.assertEqual((a.id, b.id), (1, 2))
        tasks, done = service.complete(tasks, 1)
        self.assertTrue(done.done)
        with self.assertRaises(service.TaskError):
            service.complete(tasks, 1)
        with self.assertRaises(service.TaskError):
            service.complete(tasks, 9)

    def test_storage_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(os.path.join(d, "t.jsonl"))
            tasks, _ = service.add([], "one due:2024-05-01 p:1 #a @b")
            store.save(tasks)
            self.assertEqual(store.load(), tasks)
            self.assertEqual(store.load()[0].due, datetime.date(2024, 5, 1))


if __name__ == "__main__":
    unittest.main()
