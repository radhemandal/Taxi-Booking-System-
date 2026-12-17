"""MySQL/MariaDB backend tests through the real TaxiService.

These need a reachable server, so they are skipped unless TAXI_MYSQL_TEST_PORT
is set (and optionally TAXI_MYSQL_TEST_HOST / _USER / _PASSWORD)::

    TAXI_MYSQL_TEST_PORT=3306 python3 -m unittest tests.test_mysql_storage -v

The database name is randomised and dropped again afterwards.
"""

from __future__ import annotations

import os
import unittest
import uuid
from datetime import date, timedelta

from taxi_booking.errors import BookingError, StorageError
from taxi_booking.models import ASSIGNED, COMPLETED, PENDING
from taxi_booking.mysql_storage import MySQLManager
from taxi_booking.services import TaxiService

PORT = os.environ.get("TAXI_MYSQL_TEST_PORT")
TOMORROW = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")


def connect_kwargs(database: str) -> dict:
    return {
        "host": os.environ.get("TAXI_MYSQL_TEST_HOST", "127.0.0.1"),
        "port": int(PORT or 0),
        "user": os.environ.get("TAXI_MYSQL_TEST_USER", "root"),
        "password": os.environ.get("TAXI_MYSQL_TEST_PASSWORD", ""),
        "database": database,
        # the throw-away server above uses a self-signed certificate
        "ssl_disabled": os.environ.get("TAXI_MYSQL_TEST_SSL", "1") != "0",
    }


@unittest.skipUnless(PORT, "set TAXI_MYSQL_TEST_PORT to run the MySQL tests")
class MySQLStorageTests(unittest.TestCase):
    def setUp(self):
        self.database = f"taxi_test_{uuid.uuid4().hex[:10]}"
        self.store = MySQLManager(**connect_kwargs(self.database))
        self.addCleanup(self._drop_database)
        self.service = TaxiService(self.store)
        self.admin = self.service.create_admin(
            "Ada Admin", "ada@example.com", "+254712345678", "Adm1n!Str0ng"
        )
        self.customer = self.service.register_customer(
            "John Customer", "12 Main Street, Nairobi", "0712345678",
            "john@example.com", "Cust0mer!Pass",
        )

    def _drop_database(self):
        try:
            with self.store._connection().cursor() as cursor:
                cursor.execute(f"DROP DATABASE IF EXISTS `{self.database}`")
            self.store._connection().commit()
        finally:
            self.store.close()

    # -- schema -------------------------------------------------------------
    def test_schema_is_created(self):
        tables = {
            row["table_name"]
            for row in self.store.query(
                "SELECT TABLE_NAME AS table_name FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = %s",
                (self.database,),
            )
        }
        self.assertTrue({"customers", "drivers", "admins", "bookings"} <= tables)
        self.assertIn("users", tables)  # reporting view

    def test_passwords_are_hashed_in_the_database(self):
        rows = self.store.query("SELECT password_hash FROM customers WHERE email = %s",
                                ("john@example.com",))
        self.assertNotIn("Cust0mer!Pass", rows[0]["password_hash"])
        self.assertTrue(rows[0]["password_hash"].startswith("pbkdf2_sha256$"))

    def test_query_helper_returns_dictionaries(self):
        rows = self.store.query("SELECT name, role FROM users WHERE role = %s", ("admin",))
        self.assertEqual(rows, [{"name": "Ada Admin", "role": "admin"}])
        self.assertEqual(self.store.count("customers"), 1)

    def test_bad_sql_becomes_a_storage_error(self):
        with self.assertRaises(StorageError):
            self.store.query("SELECT * FROM no_such_table")

    # -- full workflow ------------------------------------------------------
    def test_booking_workflow_survives_a_restart(self):
        driver = self.service.add_driver(
            self.admin, "Dan Driver", "dan@example.com", "0722000001", "LIC-001",
            "Dr1ver!Passw0rd",
        )
        booking = self.service.book_taxi(
            self.customer, "Alpha Street 1", "Beta Avenue 2", TOMORROW, "10:00"
        )
        self.assertEqual(booking.status, PENDING)
        assigned = self.service.assign_driver(self.admin, booking.id, driver.id)
        self.assertEqual(assigned.status, ASSIGNED)

        # a second service instance reads the same rows back from MySQL
        reopened = TaxiService(MySQLManager(**connect_kwargs(self.database)))
        signed_in = reopened.login("john@example.com", "Cust0mer!Pass")
        trips = reopened.list_bookings_for_customer(signed_in)
        self.assertEqual([(t.id, t.date, t.time, t.driver_id) for t in trips],
                         [(booking.id, TOMORROW, "10:00", driver.id)])
        self.assertEqual(reopened.driver_name(driver.id), "Dan Driver")

        updated = reopened.update_booking(
            signed_in, booking.id, "Gamma Close 7", "Delta Way 8", TOMORROW, "15:00"
        )
        self.assertEqual((updated.pickup, updated.time), ("Gamma Close 7", "15:00"))
        reopened.cancel_booking(signed_in, booking.id)

        final = TaxiService(MySQLManager(**connect_kwargs(self.database)))
        again = final.login("john@example.com", "Cust0mer!Pass")
        self.assertEqual(final.list_bookings_for_customer(again)[0].status, "Cancelled")

    def test_overlap_rule_uses_database_rows(self):
        driver = self.service.add_driver(
            self.admin, "Dan Driver", "dan@example.com", "0722000001", "LIC-001",
            "Dr1ver!Passw0rd",
        )
        first = self.service.book_taxi(
            self.customer, "Alpha Street 1", "Beta Avenue 2", TOMORROW, "10:00"
        )
        self.service.assign_driver(self.admin, first.id, driver.id)

        reopened = TaxiService(MySQLManager(**connect_kwargs(self.database)))
        second = reopened.book_taxi(
            reopened.login("john@example.com", "Cust0mer!Pass"),
            "Gamma Close 7", "Delta Way 8", TOMORROW, "11:00",
        )
        admin = reopened.login("ada@example.com", "Adm1n!Str0ng")
        # 11:00 is exactly the end of the 10:00 trip, so it is allowed
        reopened.assign_driver(admin, second.id, driver.id)
        self.assertEqual(
            [d.id for d in reopened.available_drivers(admin, second.id)], [driver.id]
        )

    def test_driver_completion_is_persisted(self):
        driver = self.service.add_driver(
            self.admin, "Dan Driver", "dan@example.com", "0722000001", "LIC-001",
            "Dr1ver!Passw0rd",
        )
        booking = self.service.book_taxi(
            self.customer, "Alpha Street 1", "Beta Avenue 2", TOMORROW, "10:00"
        )
        self.service.assign_driver(self.admin, booking.id, driver.id)
        self.service._now = lambda: __import__("datetime").datetime.now() + timedelta(days=3)
        signed_in = self.service.login("dan@example.com", "Dr1ver!Passw0rd")
        self.assertEqual(
            self.service.set_trip_status(signed_in, booking.id, COMPLETED).status, COMPLETED
        )
        reopened = TaxiService(MySQLManager(**connect_kwargs(self.database)))
        admin = reopened.login("ada@example.com", "Adm1n!Str0ng")
        self.assertEqual(reopened.list_all_bookings(admin)[0].status, COMPLETED)
        driver_login = reopened.login("dan@example.com", "Dr1ver!Passw0rd")
        self.assertEqual(reopened.list_trips_for_driver(driver_login), [])

    def test_duplicate_booking_still_refused_by_service(self):
        self.service.book_taxi(
            self.customer, "Alpha Street 1", "Beta Avenue 2", TOMORROW, "10:00"
        )
        with self.assertRaises(BookingError):
            self.service.book_taxi(
                self.customer, "Gamma Close 7", "Delta Way 8", TOMORROW, "10:30"
            )


if __name__ == "__main__":
    unittest.main()
