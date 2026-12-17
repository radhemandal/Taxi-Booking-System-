"""Business rules: registration, login, booking, assignment, cancellation."""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from taxi_booking.errors import AccessDenied, AuthError, BookingError, ValidationError
from taxi_booking.models import ASSIGNED, CANCELLED, COMPLETED, PENDING
from taxi_booking.services import TaxiService
from taxi_booking.storage import FileManager

TOMORROW = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")


class ServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "data"
        self.service = self.new_service()
        self.admin = self.service.create_admin(
            "Ada Admin", "ada@example.com", "+254712345678", "Adm1n!Str0ng"
        )
        self.customer = self.service.register_customer(
            "John Customer", "12 Main Street, Nairobi", "0712345678",
            "john@example.com", "Cust0mer!Pass",
        )

    def new_service(self) -> TaxiService:
        return TaxiService(FileManager(self.dir))

    # -- fixtures ---------------------------------------------------------
    def make_driver(self, name="Dan Driver", email="dan@example.com", phone="0722000001",
                    licence="LIC-001") -> object:
        return self.service.add_driver(
            self.admin, name, email, phone, licence, "Dr1ver!Passw0rd"
        )

    def make_customer(self, name="Mary Passenger", email="mary@example.com",
                      phone="0711111111", password="Mary!Passw0rd", address="5 Other Road, Mombasa"):
        return self.service.register_customer(name, address, phone, email, password)

    def book(self, *, customer=None, pickup="Alpha Street 1", dropoff="Beta Avenue 2",
             day=TOMORROW, moment="10:00"):
        return self.service.book_taxi(customer or self.customer, pickup, dropoff, day, moment)


class AccountTests(ServiceTestCase):
    def test_login_for_every_role(self):
        self.make_driver()
        self.assertEqual(self.service.login("ada@example.com", "Adm1n!Str0ng").role, "admin")
        self.assertEqual(self.service.login("john@example.com", "Cust0mer!Pass").role, "customer")
        self.assertEqual(self.service.login("DAN@EXAMPLE.COM", "Dr1ver!Passw0rd").role, "driver")

    def test_bad_password_and_unknown_email(self):
        with self.assertRaises(AuthError):
            self.service.login("john@example.com", "Wrong!Passw0rd")
        with self.assertRaises(AuthError):
            self.service.login("ghost@example.com", "Cust0mer!Pass")
        with self.assertRaises(AuthError):
            self.service.login("", "")

    def test_lockout_after_five_failures(self):
        for _ in range(5):
            with self.assertRaises(AuthError):
                self.service.login("john@example.com", "Wrong!Passw0rd")
        with self.assertRaises(AuthError) as caught:
            self.service.login("john@example.com", "Cust0mer!Pass")
        self.assertIn("Too many", str(caught.exception))

    def test_duplicate_email_rejected_across_roles(self):
        self.make_driver()
        # the customer path must refuse an email already used by a driver
        with self.assertRaises(ValidationError):
            self.service.register_customer(
                "Someone Else", "9 New Road, Kisumu", "0733000000",
                "dan@example.com", "S0meone!Pass",
            )

    def test_second_admin_refused(self):
        with self.assertRaises(AuthError):
            self.service.create_admin("Second Admin", "two@example.com", "0700000000", "Adm1n!Str0ng")

    def test_passwords_are_not_stored_in_plain_text(self):
        text = (self.dir / "customers.txt").read_text(encoding="utf-8")
        self.assertNotIn("Cust0mer!Pass", text)
        self.assertIn("pbkdf2_sha256$", text)

    def test_registration_validation(self):
        with self.assertRaises(ValidationError):
            self.service.register_customer("J", "12 Main Street, Nairobi", "0712345678",
                                           "jo@example.com", "Cust0mer!Pass")
        with self.assertRaises(ValidationError):
            self.service.register_customer("Jo Bloggs", "12 Main Street, Nairobi", "0712345678",
                                           "jo@example.com", "weakpassword")


class BookingTests(ServiceTestCase):
    def test_booking_is_pending_and_persisted(self):
        booking = self.book()
        self.assertEqual(booking.status, PENDING)
        self.assertIsNone(booking.driver_id)

        reloaded = self.new_service()
        customer = reloaded.login("john@example.com", "Cust0mer!Pass")
        trips = reloaded.list_bookings_for_customer(customer)
        self.assertEqual([t.id for t in trips], [booking.id])
        self.assertEqual(trips[0].pickup, "Alpha Street 1")

    def test_booking_input_validation(self):
        yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
        with self.assertRaises(ValidationError):
            self.book(day=yesterday)
        with self.assertRaises(ValidationError):
            self.book(dropoff="  Alpha Street 1 ")
        with self.assertRaises(ValidationError):
            self.book(moment="25:00")
        with self.assertRaises(ValidationError):
            self.book(pickup="ab")
        with self.assertRaises(ValidationError):
            self.book(day="14/05/2026")

    def test_times_are_normalised(self):
        booking = self.book(moment=" 09:05 ")
        self.assertEqual(booking.time, "09:05")
        self.assertEqual(booking.date, TOMORROW)

    def test_same_customer_cannot_double_book(self):
        self.book(moment="10:00")
        with self.assertRaises(BookingError):
            self.book(moment="10:30", pickup="Gamma Close 7", dropoff="Delta Way 8")
        # a later, non-overlapping slot is fine
        self.book(moment="11:00", pickup="Gamma Close 7", dropoff="Delta Way 8")

    def test_update_booking(self):
        booking = self.book()
        updated = self.service.update_booking(
            self.customer, booking.id, "New Pickup 9", "New Dropoff 10", TOMORROW, "15:00"
        )
        self.assertEqual(updated.dropoff, "New Dropoff 10")
        self.assertEqual(updated.time, "15:00")

        reloaded = self.new_service()
        customer = reloaded.login("john@example.com", "Cust0mer!Pass")
        self.assertEqual(reloaded.list_bookings_for_customer(customer)[0].time, "15:00")

    def test_cannot_update_cancelled_booking(self):
        booking = self.book()
        self.service.cancel_booking(self.customer, booking.id)
        with self.assertRaises(BookingError):
            self.service.update_booking(
                self.customer, booking.id, "New Pickup 9", "New Dropoff 10", TOMORROW, "15:00"
            )

    def test_customer_cannot_touch_another_customers_booking(self):
        other = self.make_customer()
        booking = self.book()
        with self.assertRaises(AccessDenied):
            self.service.update_booking(other, booking.id, "Hack 1", "Hack 2", TOMORROW, "12:00")
        with self.assertRaises(AccessDenied):
            self.service.cancel_booking(other, booking.id)
        self.assertEqual(
            len(self.service.list_bookings_for_customer(other)), 0
        )

    def test_cancel_frees_the_slot(self):
        driver = self.make_driver()
        other = self.make_customer()
        first = self.book(moment="10:00")
        self.service.assign_driver(self.admin, first.id, driver.id)
        self.service.cancel_booking(self.customer, first.id)

        replacement = self.book(customer=other, moment="10:00")
        assigned = self.service.assign_driver(self.admin, replacement.id, driver.id)
        self.assertEqual(assigned.status, ASSIGNED)

    def test_cancel_inside_cutoff_refused(self):
        soon = datetime.now() + timedelta(minutes=10)
        booking = self.service.book_taxi(
            self.customer, "Alpha Street 1", "Beta Avenue 2",
            soon.strftime("%Y-%m-%d"), soon.strftime("%H:%M"),
        )
        with self.assertRaises(BookingError) as caught:
            self.service.cancel_booking(self.customer, booking.id)
        self.assertIn("cannot be cancelled within", str(caught.exception))

    def test_cannot_cancel_twice(self):
        booking = self.book()
        self.service.cancel_booking(self.customer, booking.id)
        with self.assertRaises(BookingError):
            self.service.cancel_booking(self.admin, booking.id)

    def test_admin_can_cancel_any_booking(self):
        booking = self.book()
        cancelled = self.service.cancel_booking(self.admin, booking.id)
        self.assertEqual(cancelled.status, CANCELLED)


class AssignmentTests(ServiceTestCase):
    def test_assign_driver_and_driver_sees_trip(self):
        driver = self.make_driver()
        booking = self.book()
        assigned = self.service.assign_driver(self.admin, booking.id, driver.id)
        self.assertEqual(assigned.status, ASSIGNED)
        self.assertEqual(assigned.driver_id, driver.id)

        signed_in = self.service.login("dan@example.com", "Dr1ver!Passw0rd")
        trips = self.service.list_trips_for_driver(signed_in)
        self.assertEqual([t.id for t in trips], [booking.id])

    def test_overlapping_assignment_refused(self):
        driver = self.make_driver()
        mary = self.make_customer()
        first = self.book(moment="10:00")
        second = self.book(customer=mary, moment="10:30", pickup="Gamma Close 7", dropoff="Delta Way 8")
        self.service.assign_driver(self.admin, first.id, driver.id)
        with self.assertRaises(BookingError) as caught:
            self.service.assign_driver(self.admin, second.id, driver.id)
        self.assertIn("already has booking", str(caught.exception))

        # exactly at the end of the first trip is allowed
        peter = self.make_customer(name="Peter Rider", email="peter@example.com", phone="0755000000")
        third = self.book(customer=peter, moment="11:00", pickup="Epsilon Lane 3", dropoff="Zeta Grove 4")
        self.service.assign_driver(self.admin, third.id, driver.id)

    def test_available_drivers_filtered(self):
        d1 = self.make_driver(name="Dan Driver", email="dan@example.com")
        d2 = self.make_driver(name="Eve Driver", email="eve@example.com", phone="0722000002",
                              licence="LIC-002")
        mary = self.make_customer()
        first = self.book(moment="10:00")
        second = self.book(customer=mary, moment="10:15", pickup="Gamma Close 7", dropoff="Delta Way 8")
        self.service.assign_driver(self.admin, first.id, d1.id)

        available = self.service.available_drivers(self.admin, second.id)
        self.assertEqual([d.id for d in available], [d2.id])

    def test_update_rechecks_assigned_driver(self):
        driver = self.make_driver()
        mary = self.make_customer()
        first = self.book(moment="10:00")
        second = self.book(customer=mary, moment="13:00", pickup="Gamma Close 7", dropoff="Delta Way 8")
        self.service.assign_driver(self.admin, first.id, driver.id)
        self.service.assign_driver(self.admin, second.id, driver.id)

        with self.assertRaises(BookingError):
            self.service.update_booking(
                self.customer, first.id, "Alpha Street 1", "Beta Avenue 2", TOMORROW, "13:15"
            )

    def test_completion_rules(self):
        driver = self.make_driver()
        booking = self.book()
        self.service.assign_driver(self.admin, booking.id, driver.id)
        signed_in = self.service.login("dan@example.com", "Dr1ver!Passw0rd")

        with self.assertRaises(BookingError):
            self.service.set_trip_status(signed_in, booking.id, COMPLETED)

        self.service._now = lambda: datetime.now() + timedelta(days=2)
        completed = self.service.set_trip_status(signed_in, booking.id, COMPLETED)
        self.assertEqual(completed.status, COMPLETED)
        self.assertEqual(self.service.list_trips_for_driver(signed_in), [])

        with self.assertRaises(BookingError):
            self.service.set_trip_status(signed_in, booking.id, COMPLETED)

    def test_driver_cannot_complete_someone_elses_trip(self):
        d1 = self.make_driver(name="Dan Driver", email="dan@example.com")
        d2 = self.make_driver(name="Eve Driver", email="eve@example.com",
                              phone="0722000002", licence="LIC-002")
        mary = self.make_customer()
        first = self.book(moment="10:00")
        second = self.book(customer=mary, moment="14:00", pickup="Gamma Close 7", dropoff="Delta Way 8")
        self.service.assign_driver(self.admin, first.id, d1.id)
        self.service.assign_driver(self.admin, second.id, d2.id)

        signed_in = self.service.login("dan@example.com", "Dr1ver!Passw0rd")
        with self.assertRaises(AccessDenied):
            self.service.set_trip_status(signed_in, second.id, COMPLETED)


class PermissionTests(ServiceTestCase):
    def test_role_checks_in_the_service_layer(self):
        driver = self.make_driver()
        booking = self.book()
        with self.assertRaises(AccessDenied):
            self.service.list_all_bookings(self.customer)
        with self.assertRaises(AccessDenied):
            self.service.assign_driver(self.customer, booking.id, driver.id)
        with self.assertRaises(AccessDenied):
            self.service.add_driver(self.customer, "X Y", "x@example.com", "0700000000",
                                    "LIC-9", "S0meone!Pass")
        with self.assertRaises(AccessDenied):
            self.service.list_trips_for_driver(self.customer)
        with self.assertRaises(AccessDenied):
            self.service.book_taxi(self.admin, "Alpha Street 1", "Beta Avenue 2", TOMORROW, "10:00")
        with self.assertRaises(AccessDenied):
            self.service.available_drivers(self.customer, booking.id)

    def test_admin_cannot_use_customer_features(self):
        with self.assertRaises(AccessDenied):
            self.service.list_bookings_for_customer(self.admin)

    def test_unknown_booking_id(self):
        with self.assertRaises(BookingError):
            self.service.cancel_booking(self.customer, "BK-NOPE")


if __name__ == "__main__":
    unittest.main()
