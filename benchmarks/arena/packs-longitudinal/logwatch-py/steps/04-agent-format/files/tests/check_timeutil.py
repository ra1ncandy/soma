import unittest

from logwatch import timeutil


class TimeutilTest(unittest.TestCase):
    def test_parse_ts(self):
        self.assertEqual(timeutil.parse_ts("1760000000"), 1760000000)
        self.assertEqual(timeutil.parse_ts("2025-10-09T08:53:20Z"), 1760000000)
        self.assertEqual(timeutil.parse_ts("2025-10-09T10:53:20+02:00"), 1760000000)
        self.assertEqual(timeutil.parse_ts("2025-10-09 08:53:20"), 1760000000)

    def test_bucket_start_is_half_open(self):
        self.assertEqual(timeutil.bucket_start(119, 60), 60)
        self.assertEqual(timeutil.bucket_start(120, 60), 120)

    def test_from_millis_rounds_down(self):
        self.assertEqual(timeutil.from_millis(1760000000999), 1760000000)

    def test_format_ts(self):
        self.assertEqual(timeutil.format_ts(1760000000), "2025-10-09T08:53:20Z")
