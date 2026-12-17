"""Domain model: User, Customer, Driver, Admin and Booking.

Mirrors the UMC class diagram used in the design document.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date as date_cls, datetime, time as time_cls, timedelta

from . import config
from .errors import StorageError

# Booking life-cycle.
PENDING = "Pending"
ASSIGNED = "Assigned"
COMPLETED = "Completed"
CANCELLED = "Cancelled"

ACTIVE_STATUSES = frozenset({PENDING, ASSIGNED})
ALL_STATUSES = (PENDING, ASSIGNED, COMPLETED, CANCELLED)


def new_id(prefix: str) -> str:
    """Generate a short, unique, human friendly identifier."""
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


@dataclass
class User:
    """Abstract base for every account (abstraction / pattern recognition)."""

    id: str
    name: str
    email: str
    phone: str
    address: str
    password_hash: str
    created_at: str = field(default_factory=now_iso)

    role: str = "user"

    def __post_init__(self) -> None:
        for attribute in ("id", "name", "email", "password_hash"):
            if not getattr(self, attribute):
                raise StorageError(f"Account record is missing '{attribute}'.")

    def to_record(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "address": self.address,
            "password_hash": self.password_hash,
            "created_at": self.created_at,
            "role": self.role,
        }

    @classmethod
    def _base_kwargs(cls, data: dict) -> dict:
        try:
            return {
                "id": str(data["id"]),
                "name": str(data["name"]),
                "email": str(data["email"]),
                "phone": str(data.get("phone", "")),
                "address": str(data.get("address", "")),
                "password_hash": str(data["password_hash"]),
                "created_at": str(data.get("created_at", now_iso())),
            }
        except KeyError as exc:
            raise StorageError(f"Account record is missing '{exc.args[0]}'.") from exc


@dataclass
class Customer(User):
    """A person who books taxis."""

    role: str = "customer"

    @classmethod
    def from_record(cls, data: dict) -> "Customer":
        return cls(**cls._base_kwargs(data))

    def to_record(self) -> dict:
        record = super().to_record()
        record["role"] = "customer"
        return record


@dataclass
class Driver(User):
    """A driver who receives assigned trips."""

    license_number: str = ""
    status: str = "active"

    role: str = "driver"

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.license_number:
            raise StorageError("Driver record is missing 'license_number'.")

    @classmethod
    def from_record(cls, data: dict) -> "Driver":
        try:
            return cls(
                **cls._base_kwargs(data),
                license_number=str(data["license_number"]),
                status=str(data.get("status", "active")),
            )
        except KeyError as exc:
            raise StorageError(f"Driver record is missing '{exc.args[0]}'.") from exc

    def to_record(self) -> dict:
        record = super().to_record()
        record.update(
            {
                "role": "driver",
                "license_number": self.license_number,
                "status": self.status,
            }
        )
        return record

    @property
    def is_active(self) -> bool:
        return self.status == "active"


@dataclass
class Admin(User):
    """A person who assigns drivers and monitors bookings."""

    role: str = "admin"

    @classmethod
    def from_record(cls, data: dict) -> "Admin":
        return cls(**cls._base_kwargs(data))

    def to_record(self) -> dict:
        record = super().to_record()
        record["role"] = "admin"
        return record


@dataclass
class Booking:
    """One trip request."""

    id: str
    customer_id: str
    pickup: str
    dropoff: str
    date: str
    time: str
    status: str = PENDING
    driver_id: str | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)

    def __post_init__(self) -> None:
        if not self.id:
            raise StorageError("Booking record is missing 'id'.")
        if not self.customer_id:
            raise StorageError(f"Booking {self.id} is missing 'customer_id'.")
        if self.status not in ALL_STATUSES:
            self.status = PENDING

    # -- scheduling helpers -------------------------------------------------
    def start(self) -> datetime:
        try:
            day = datetime.strptime(self.date, config.DATE_FORMAT).date()
            moment = datetime.strptime(self.time, config.TIME_FORMAT).time()
        except ValueError as exc:
            raise StorageError(f"Booking {self.id} has an invalid date or time.") from exc
        return datetime.combine(day, moment)

    def end(self) -> datetime:
        return self.start() + timedelta(minutes=config.TRIP_DURATION_MINUTES)

    def overlaps(self, other: "Booking") -> bool:
        """True when both trips share a driver-sized time slot on the same day."""
        if self.date != other.date:
            return False
        return self.start() < other.end() and other.start() < self.end()

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    # -- serialisation ------------------------------------------------------
    def to_record(self) -> dict:
        return {
            "id": self.id,
            "customer_id": self.customer_id,
            "driver_id": self.driver_id or "",
            "pickup": self.pickup,
            "dropoff": self.dropoff,
            "date": self.date,
            "time": self.time,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_record(cls, data: dict) -> "Booking":
        try:
            return cls(
                id=str(data["id"]),
                customer_id=str(data["customer_id"]),
                pickup=str(data.get("pickup", "")),
                dropoff=str(data.get("dropoff", "")),
                date=str(data["date"]),
                time=str(data["time"]),
                status=str(data.get("status", PENDING)),
                driver_id=(str(data["driver_id"]) or None) if data.get("driver_id") else None,
                created_at=str(data.get("created_at", now_iso())),
                updated_at=str(data.get("updated_at", now_iso())),
            )
        except KeyError as exc:
            raise StorageError(f"Booking record is missing '{exc.args[0]}'.") from exc
