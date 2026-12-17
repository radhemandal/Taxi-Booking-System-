"""Central configuration: file locations and business rules."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("TAXI_DATA_DIR", str(BASE_DIR / "data"))).expanduser()

# Text-file storage (one file per entity, JSON-lines inside a .txt file so that
# free-text values such as addresses cannot break the record separator).
CUSTOMERS_FILE = "customers.txt"
DRIVERS_FILE = "drivers.txt"
ADMINS_FILE = "admins.txt"
BOOKINGS_FILE = "bookings.txt"

# Optional MySQL/MariaDB storage (used with `python3 main.py --mysql`).
MYSQL_HOST = os.environ.get("TAXI_MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.environ.get("TAXI_MYSQL_PORT", "3306") or 3306)
MYSQL_USER = os.environ.get("TAXI_MYSQL_USER", "root")
MYSQL_PASSWORD = os.environ.get("TAXI_MYSQL_PASSWORD", "1234")
MYSQL_DATABASE = os.environ.get("TAXI_MYSQL_DATABASE", "taxi_booking")
MYSQL_SSL_DISABLED = os.environ.get("TAXI_MYSQL_SSL_DISABLED", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

DATE_FORMAT = "%Y-%m-%d"
TIME_FORMAT = "%H:%M"

# A booked trip occupies this many minutes; used for the driver overlap check.
TRIP_DURATION_MINUTES = 60

# A customer may not cancel closer than this to the pickup time.
CANCEL_CUTOFF_MINUTES = 30

# Login protection.
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 300

# Password hashing.
PBKDF2_ITERATIONS = 210_000
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128

# Validation limits.
MAX_NAME_LENGTH = 80
MAX_ADDRESS_LENGTH = 160
MAX_EMAIL_LENGTH = 254
