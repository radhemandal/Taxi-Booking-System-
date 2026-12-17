"""FileManager persistence behaviour."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from taxi_booking.errors import StorageError
from taxi_booking.storage import FileManager


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "data"
        self.fm = FileManager(self.dir)

    def test_missing_file_returns_empty_list(self):
        self.assertEqual(self.fm.load_records(self.fm.bookings_file), [])

    def test_round_trip(self):
        records = [
            {"id": "BK-1", "pickup": "Main Street", "note": "quote \" and comma, ok"},
            {"id": "BK-2", "pickup": "Ünïcode Straße"},
        ]
        self.fm.write_records(self.fm.bookings_file, records)
        self.assertEqual(self.fm.load_records(self.fm.bookings_file), records)

    def test_data_files_are_private(self):
        self.fm.write_records(self.fm.customers_file, [{"id": "CUS-1"}])
        mode = stat.S_IMODE(os.stat(self.fm.customers_file).st_mode)
        self.assertEqual(mode, 0o600)
        dir_mode = stat.S_IMODE(os.stat(self.dir).st_mode)
        self.assertEqual(dir_mode, 0o700)

    def test_no_temporary_files_left_behind(self):
        self.fm.write_records(self.fm.customers_file, [{"id": "CUS-1"}])
        self.fm.write_records(self.fm.customers_file, [{"id": "CUS-2"}])
        leftovers = [p for p in self.dir.iterdir() if p.name.startswith(".")]
        self.assertEqual(leftovers, [])

    def test_corrupt_file_is_reported_with_line_number(self):
        self.fm.admins_file.write_text('{"id": "A"}\nnot json\n', encoding="utf-8")
        with self.assertRaises(StorageError) as caught:
            self.fm.load_records(self.fm.admins_file)
        self.assertIn("line 2", str(caught.exception))

    def test_non_object_record_rejected(self):
        self.fm.admins_file.write_text("[]\n", encoding="utf-8")
        with self.assertRaises(StorageError):
            self.fm.load_records(self.fm.admins_file)


if __name__ == "__main__":
    unittest.main()
