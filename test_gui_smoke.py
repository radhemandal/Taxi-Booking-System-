"""GUI construction smoke test (needs a display, e.g. xvfb-run)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

from taxi_booking.services import TaxiService
from taxi_booking.storage import FileManager

HAS_DISPLAY = bool(os.environ.get("DISPLAY")) or sys.platform in ("win32", "darwin")


@unittest.skipUnless(HAS_DISPLAY, "no display available for Tkinter")
class GuiSmokeTests(unittest.TestCase):
    def setUp(self):
        from taxi_booking.gui import TaxiApp

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.service = TaxiService(FileManager(Path(self.tmp.name) / "data"))
        self.admin = self.service.create_admin(
            "Ada Admin", "ada@example.com", "+254712345678", "Adm1n!Str0ng"
        )
        self.customer = self.service.register_customer(
            "John Customer", "12 Main Street, Nairobi", "0712345678",
            "john@example.com", "Cust0mer!Pass",
        )
        self.driver = self.service.add_driver(
            self.admin, "Dan Driver", "dan@example.com", "0722000001",
            "LIC-001", "Dr1ver!Passw0rd",
        )
        self.app = TaxiApp(self.service)
        self.addCleanup(self.app.destroy)

    def test_every_page_builds(self):
        for page in ("login", "register", "admin_setup"):
            self.app.show(page)
            self.app.update_idletasks()
            self.assertTrue(self.app._current.winfo_exists())

    def test_role_routing(self):
        for user in (self.customer, self.driver, self.admin):
            self.app.login_success(user)
            self.app.update_idletasks()
            self.assertIsNotNone(self.app.current_user)
        self.app.logout()
        self.app.update_idletasks()
        self.assertIsNone(self.app.current_user)

    def test_customer_booking_shows_in_table(self):
        from datetime import date, timedelta

        self.service.book_taxi(
            self.customer, "Alpha Street 1", "Beta Avenue 2",
            (date.today() + timedelta(days=1)).strftime("%Y-%m-%d"), "10:00",
        )
        self.app.login_success(self.customer)
        self.app.update_idletasks()
        rows = self.app._current.tree.tree.get_children()
        self.assertEqual(len(rows), 1)

    def test_driver_refresh_sees_trip_assigned_in_another_session(self):
        from datetime import date, timedelta

        from taxi_booking.gui import TaxiApp

        stale_service = TaxiService(FileManager(Path(self.tmp.name) / "data"))
        booking = self.service.book_taxi(
            self.customer, "Alpha Street 1", "Beta Avenue 2",
            (date.today() + timedelta(days=1)).strftime("%Y-%m-%d"), "10:00",
        )
        self.service.assign_driver(self.admin, booking.id, self.driver.id)

        driver = stale_service.login(self.driver.email, "Dr1ver!Passw0rd")
        driver_app = TaxiApp(stale_service)
        self.addCleanup(driver_app.destroy)
        driver_app.login_success(driver)

        rows = driver_app._current.tree.tree.get_children()
        self.assertEqual(len(rows), 1)
        self.assertEqual(driver_app._current.tree.tree.item(rows[0], "values")[0], booking.id)


if __name__ == "__main__":
    unittest.main()
