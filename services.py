"""TaxiService: the complete application logic.

The GUI is a thin layer on top of this class. Every permission check, overlap
test and persistence step lives here, so the rules hold no matter which front
end calls them.
"""

from __future__ import annotations

import threading
from datetime import date as date_cls, datetime, timedelta

from . import config, validators
from .errors import AccessDenied, AuthError, BookingError, StorageError, TaxiError, ValidationError
from .models import (
    ACTIVE_STATUSES,
    ASSIGNED,
    CANCELLED,
    COMPLETED,
    PENDING,
    Admin,
    Booking,
    Customer,
    Driver,
    User,
    new_id,
    now_iso,
)
from .security import LoginThrottle, hash_password, verify_password
from .storage import FileManager, RecordStore

# Used to keep failed logins for unknown accounts as slow as known ones, so an
# attacker cannot enumerate registered email addresses by timing the response.
_DUMMY_HASH = hash_password("timing-guard-not-a-real-password")


class TaxiService:
    """Coordinates users, drivers and bookings."""

    def __init__(self, storage: RecordStore | None = None, now=None) -> None:
        self._store = storage or FileManager()
        self._now = now or datetime.now
        self._throttle = LoginThrottle()
        self._lock = threading.RLock()
        self._customers: dict[str, Customer] = {}
        self._drivers: dict[str, Driver] = {}
        self._admins: dict[str, Admin] = {}
        self._bookings: dict[str, Booking] = {}
        self.load()

    # ------------------------------------------------------------------ load
    def load(self) -> None:
        """Reload persisted records into memory."""
        with self._lock:
            customers: dict[str, Customer] = {}
            for record in self._store.load("customers"):
                customer = Customer.from_record(record)
                customers[customer.id] = customer
            drivers: dict[str, Driver] = {}
            for record in self._store.load("drivers"):
                driver = Driver.from_record(record)
                drivers[driver.id] = driver
            admins: dict[str, Admin] = {}
            for record in self._store.load("admins"):
                admin = Admin.from_record(record)
                admins[admin.id] = admin
            bookings: dict[str, Booking] = {}
            for record in self._store.load("bookings"):
                booking = Booking.from_record(record)
                bookings[booking.id] = booking
            self._customers, self._drivers, self._admins, self._bookings = (
                customers,
                drivers,
                admins,
                bookings,
            )

    # ------------------------------------------------------------------ save
    def _save_customers(self) -> None:
        self._store.save("customers", [c.to_record() for c in self._customers.values()])

    def _save_drivers(self) -> None:
        self._store.save("drivers", [d.to_record() for d in self._drivers.values()])

    def _save_admins(self) -> None:
        self._store.save("admins", [a.to_record() for a in self._admins.values()])

    def _save_bookings(self) -> None:
        self._store.save("bookings", [b.to_record() for b in self._bookings.values()])

    # ------------------------------------------------------------ look-ups
    def _find_user_by_email(self, email: str) -> User | None:
        normalised = email.strip().lower()
        for collection in (self._customers, self._drivers, self._admins):
            for user in collection.values():
                if user.email == normalised:
                    return user
        return None

    def _get_booking(self, booking_id: str) -> Booking:
        booking = self._bookings.get((booking_id or "").strip())
        if booking is None:
            raise BookingError("That booking no longer exists. Refresh the list.")
        return booking

    def customer_name(self, customer_id: str) -> str:
        customer = self._customers.get(customer_id)
        return customer.name if customer else "Unknown customer"

    def driver_name(self, driver_id: str | None) -> str:
        if not driver_id:
            return "Unassigned"
        driver = self._drivers.get(driver_id)
        return driver.name if driver else "Unknown driver"

    # ------------------------------------------------------------- accounts
    def has_admin(self) -> bool:
        with self._lock:
            return bool(self._admins)

    def create_admin(self, name: str, email: str, phone: str, password: str) -> Admin:
        """Create the first administrator account (first-run set-up)."""
        with self._lock:
            if self._admins:
                raise AuthError("An administrator account already exists.")
            validated_name = validators.validate_name(name)
            validated_email = validators.validate_email(email)
            validated_phone = validators.validate_phone(phone)
            validators.validate_password(password, email=validated_email, name=validated_name)
            if self._find_user_by_email(validated_email):
                raise ValidationError("An account with this email already exists.")
            admin = Admin(
                id=new_id("ADM"),
                name=validated_name,
                email=validated_email,
                phone=validated_phone,
                address="",
                password_hash=hash_password(password),
            )
            self._admins[admin.id] = admin
            self._save_admins()
        return admin

    def register_customer(self, name: str, address: str, phone: str, email: str, password: str) -> Customer:
        """Customer self-registration."""
        validated_name = validators.validate_name(name)
        validated_address = validators.validate_address(address)
        validated_phone = validators.validate_phone(phone)
        validated_email = validators.validate_email(email)
        validators.validate_password(password, email=validated_email, name=validated_name)
        with self._lock:
            if self._find_user_by_email(validated_email):
                raise ValidationError("An account with this email already exists.")
            customer = Customer(
                id=new_id("CUS"),
                name=validated_name,
                email=validated_email,
                phone=validated_phone,
                address=validated_address,
                password_hash=hash_password(password),
            )
            self._customers[customer.id] = customer
            self._save_customers()
        return customer

    def login(self, email: str, password: str) -> User:
        """Authenticate any role with the same code path (pattern reuse)."""
        identifier = (email or "").strip().lower()
        locked, remaining = self._throttle.is_locked(identifier)
        if locked:
            minutes = max(1, remaining // 60)
            raise AuthError(
                f"Too many failed sign-in attempts. Try again in about {minutes} minute(s)."
            )
        if not identifier or not password:
            raise AuthError("Enter both your email address and password.")

        with self._lock:
            user = self._find_user_by_email(identifier)
            stored_hash = user.password_hash if user else _DUMMY_HASH
        password_ok = verify_password(password, stored_hash)
        if user is None or not password_ok:
            self._throttle.register_failure(identifier)
            raise AuthError("Invalid email address or password.")
        self._throttle.reset(identifier)
        return user

    # -------------------------------------------------------------- drivers
    def add_driver(
        self,
        actor: User,
        name: str,
        email: str,
        phone: str,
        license_number: str,
        password: str,
    ) -> Driver:
        self._require_admin(actor)
        validated_name = validators.validate_name(name)
        validated_email = validators.validate_email(email)
        validated_phone = validators.validate_phone(phone)
        validated_license = validators.validate_license(license_number)
        validators.validate_password(password, email=validated_email, name=validated_name)
        with self._lock:
            if self._find_user_by_email(validated_email):
                raise ValidationError("An account with this email already exists.")
            driver = Driver(
                id=new_id("DRV"),
                name=validated_name,
                email=validated_email,
                phone=validated_phone,
                address="",
                password_hash=hash_password(password),
                license_number=validated_license,
            )
            self._drivers[driver.id] = driver
            self._save_drivers()
        return driver

    def list_drivers(self, actor: User | None = None) -> list[Driver]:
        if actor is not None:
            self._require_admin(actor)
        with self._lock:
            return sorted(self._drivers.values(), key=lambda d: d.name.lower())

    # ------------------------------------------------------------- bookings
    def book_taxi(
        self,
        customer: User,
        pickup: str,
        dropoff: str,
        date: str,
        time: str,
    ) -> Booking:
        """Create a pending booking for the signed-in customer."""
        self._require_customer(customer)
        validated = self._validate_trip(pickup, dropoff, date, time)
        with self._lock:
            booking = Booking(
                id=new_id("BK"),
                customer_id=customer.id,
                pickup=validated["pickup"],
                dropoff=validated["dropoff"],
                date=validated["date"],
                time=validated["time"],
                status=PENDING,
            )
            clash = next(
                (
                    other
                    for other in self._bookings.values()
                    if other.is_active
                    and other.customer_id == customer.id
                    and other.overlaps(booking)
                ),
                None,
            )
            if clash is not None:
                raise BookingError(
                    f"You already have a booking at that time ({clash.id}: "
                    f"{clash.date} {clash.time})."
                )
            self._bookings[booking.id] = booking
            self._save_bookings()
        return booking

    def update_booking(
        self,
        customer: User,
        booking_id: str,
        pickup: str,
        dropoff: str,
        date: str,
        time: str,
    ) -> Booking:
        """Change the details of an existing booking owned by *customer*."""
        self._require_customer(customer)
        validated = self._validate_trip(pickup, dropoff, date, time)
        with self._lock:
            booking = self._get_booking(booking_id)
            self._require_owner(booking, customer)
            if booking.status == CANCELLED:
                raise BookingError("A cancelled booking cannot be edited.")
            if booking.status == COMPLETED:
                raise BookingError("A completed trip cannot be edited.")

            candidate = Booking(
                id=booking.id,
                customer_id=booking.customer_id,
                pickup=validated["pickup"],
                dropoff=validated["dropoff"],
                date=validated["date"],
                time=validated["time"],
                status=booking.status,
                driver_id=booking.driver_id,
            )
            for other in self._bookings.values():
                if other.id == booking.id or not other.is_active:
                    continue
                if other.customer_id == customer.id and other.overlaps(candidate):
                    raise BookingError(
                        f"You already have another booking at that time ({other.id})."
                    )
            if booking.driver_id:
                clash = self._conflicting_booking(booking.driver_id, candidate, ignore_id=booking.id)
                if clash is not None:
                    raise BookingError(
                        f"{self.driver_name(booking.driver_id)} is already booked at that time "
                        f"({clash.id}). Cancel this booking and book again, or pick another time."
                    )

            booking.pickup = candidate.pickup
            booking.dropoff = candidate.dropoff
            booking.date = candidate.date
            booking.time = candidate.time
            booking.updated_at = now_iso()
            self._save_bookings()
        return booking

    def cancel_booking(self, actor: User, booking_id: str) -> Booking:
        """Cancel a booking (customer: own bookings only, admin: any)."""
        with self._lock:
            booking = self._get_booking(booking_id)
            is_admin = getattr(actor, "role", "") == "admin"
            if booking.status == CANCELLED:
                raise BookingError("That booking is already cancelled.")
            if is_admin:
                if booking.status == COMPLETED:
                    raise BookingError("A completed trip cannot be cancelled.")
            else:
                self._require_customer(actor)
                self._require_owner(booking, actor)
                if booking.status == COMPLETED:
                    raise BookingError("A completed trip cannot be cancelled.")
                cutoff = booking.start() - timedelta(minutes=config.CANCEL_CUTOFF_MINUTES)
                if self._now() > cutoff:
                    raise BookingError(
                        f"Bookings cannot be cancelled within "
                        f"{config.CANCEL_CUTOFF_MINUTES} minutes of the pickup time. "
                        "Please contact the office."
                    )
            booking.status = CANCELLED
            booking.updated_at = now_iso()
            self._save_bookings()
        return booking

    def list_bookings_for_customer(self, customer: User) -> list[Booking]:
        self._require_customer(customer)
        with self._lock:
            return self._sorted(
                b for b in self._bookings.values() if b.customer_id == customer.id
            )

    def list_trips_for_driver(self, driver: User) -> list[Booking]:
        if getattr(driver, "role", "") != "driver":
            raise AccessDenied("Only drivers can view assigned trips.")
        with self._lock:
            return self._sorted(
                b
                for b in self._bookings.values()
                if b.driver_id == driver.id and b.status in ACTIVE_STATUSES
            )

    def list_all_bookings(self, actor: User) -> list[Booking]:
        self._require_admin(actor)
        with self._lock:
            return self._sorted(self._bookings.values())

    def available_drivers(self, actor: User, booking_id: str) -> list[Driver]:
        """Drivers with no overlapping trip for the given booking."""
        self._require_admin(actor)
        with self._lock:
            booking = self._get_booking(booking_id)
            if not booking.is_active:
                raise BookingError("Only pending or assigned bookings can be assigned.")
            result = [
                driver
                for driver in self._drivers.values()
                if driver.is_active
                and self._conflicting_booking(driver.id, booking, ignore_id=booking.id) is None
            ]
            return sorted(result, key=lambda d: d.name.lower())

    def assign_driver(self, actor: User, booking_id: str, driver_id: str) -> Booking:
        """Assign a driver, refusing any overlapping schedule."""
        self._require_admin(actor)
        with self._lock:
            booking = self._get_booking(booking_id)
            if booking.status == CANCELLED:
                raise BookingError("A cancelled booking cannot be assigned.")
            if booking.status == COMPLETED:
                raise BookingError("A completed trip cannot be reassigned.")
            driver = self._drivers.get((driver_id or "").strip())
            if driver is None:
                raise BookingError("Choose a driver from the list.")
            if not driver.is_active:
                raise BookingError(f"{driver.name} is not currently available for work.")
            clash = self._conflicting_booking(driver.id, booking, ignore_id=booking.id)
            if clash is not None:
                raise BookingError(
                    f"{driver.name} already has booking {clash.id} "
                    f"({clash.date} {clash.time} - {clash.end().strftime(config.TIME_FORMAT)}). "
                    "Choose another driver."
                )
            booking.driver_id = driver.id
            booking.status = ASSIGNED
            booking.updated_at = now_iso()
            self._save_bookings()
        return booking

    def set_trip_status(self, driver: User, booking_id: str, status: str) -> Booking:
        """Driver marks an assigned trip as completed."""
        if getattr(driver, "role", "") != "driver":
            raise AccessDenied("Only drivers can update trip status.")
        if status != COMPLETED:
            raise BookingError("Drivers can only mark a trip as completed.")
        with self._lock:
            booking = self._get_booking(booking_id)
            if booking.driver_id != driver.id:
                raise AccessDenied("That trip is not assigned to you.")
            if booking.status != ASSIGNED:
                raise BookingError("Only an assigned trip can be completed.")
            if self._now() < booking.start():
                raise BookingError("This trip has not started yet.")
            booking.status = COMPLETED
            booking.updated_at = now_iso()
            self._save_bookings()
        return booking

    # ------------------------------------------------------------- helpers
    def booking_view(self, booking: Booking) -> dict:
        return {
            "id": booking.id,
            "customer": self.customer_name(booking.customer_id),
            "pickup": booking.pickup,
            "dropoff": booking.dropoff,
            "date": booking.date,
            "time": booking.time,
            "driver": self.driver_name(booking.driver_id),
            "status": booking.status,
        }

    @staticmethod
    def _sorted(bookings) -> list[Booking]:
        return sorted(bookings, key=lambda b: (b.date, b.time, b.id))

    def _conflicting_booking(
        self, driver_id: str, candidate: Booking, *, ignore_id: str | None = None
    ) -> Booking | None:
        for other in self._bookings.values():
            if other.id == ignore_id or not other.is_active:
                continue
            if other.driver_id == driver_id and other.overlaps(candidate):
                return other
        return None

    def _validate_trip(self, pickup: str, dropoff: str, date: str, time: str) -> dict:
        validated_pickup = validators.clean_text(
            pickup, "Pickup location", min_length=3, max_length=120
        )
        validated_dropoff = validators.clean_text(
            dropoff, "Drop-off location", min_length=3, max_length=120
        )
        if validated_pickup.casefold() == validated_dropoff.casefold():
            raise ValidationError("Pickup and drop-off locations must be different.")
        day = validators.validate_date(date)
        moment = validators.validate_time(time)
        start = datetime.combine(day, moment)
        if start <= self._now():
            raise ValidationError("Choose a pickup date and time in the future.")
        return {
            "pickup": validated_pickup,
            "dropoff": validated_dropoff,
            "date": day.strftime(config.DATE_FORMAT),
            "time": moment.strftime(config.TIME_FORMAT),
            "start": start,
        }

    @staticmethod
    def _require_admin(actor: User) -> None:
        if getattr(actor, "role", None) != "admin":
            raise AccessDenied("Administrator access is required.")

    @staticmethod
    def _require_customer(actor: User) -> None:
        if getattr(actor, "role", None) != "customer":
            raise AccessDenied("Customer access is required.")

    @staticmethod
    def _require_owner(booking: Booking, customer: User) -> None:
        if booking.customer_id != customer.id:
            raise AccessDenied("That booking belongs to another customer.")
