"""Input validation and sanitising.

Every value that reaches the service layer passes through these helpers, so a
GUI bug (or a future API) cannot inject control characters, oversized strings
or malformed dates into the data files.
"""

from __future__ import annotations

import re
from datetime import date as date_cls, datetime

from . import config
from .errors import ValidationError

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]*$")
_PHONE_RE = re.compile(r"^\+?[0-9][0-9 ()\-]{5,18}$")
_LICENSE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 \-]{2,19}$")
# strptime is lenient ("7:5" would parse), so the exact shape is checked first.
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_TIME_RE = re.compile(r"^[0-9]{2}:[0-9]{2}$")

_PASSWORD_SPECIALS = set("!@#$%^&*()-_=+[]{};:,.?/\\|~`'\"<>")


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def clean_text(
    value: object,
    field: str,
    *,
    min_length: int = 1,
    max_length: int = 120,
    allowed_chars: re.Pattern[str] | None = None,
) -> str:
    """Trim, length-check and character-check a free-text field."""
    if value is None:
        raise ValidationError(f"{field} is required.")
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    text = value.strip()
    if _has_control_chars(text):
        raise ValidationError(f"{field} contains invalid characters.")
    if len(text) < min_length:
        raise ValidationError(f"{field} must be at least {min_length} characters.")
    if len(text) > max_length:
        raise ValidationError(f"{field} must be at most {max_length} characters.")
    if allowed_chars is not None and text and not allowed_chars.fullmatch(text):
        raise ValidationError(f"{field} contains characters that are not allowed.")
    return text


def validate_name(value: object, field: str = "Full name") -> str:
    name = clean_text(
        value,
        field,
        min_length=2,
        max_length=config.MAX_NAME_LENGTH,
        allowed_chars=_NAME_RE,
    )
    if not any(ch.isalpha() for ch in name):
        raise ValidationError(f"{field} must contain letters.")
    return name


def validate_address(value: object) -> str:
    address = clean_text(
        value,
        "Address",
        min_length=5,
        max_length=config.MAX_ADDRESS_LENGTH,
    )
    if address.count(" ") < 1 and len(address) < 8:
        raise ValidationError("Address looks incomplete. Add a street and a town or city.")
    return address


def validate_phone(value: object) -> str:
    if value is None or not str(value).strip():
        raise ValidationError("Phone number is required.")
    phone = str(value).strip()
    if not _PHONE_RE.match(phone):
        raise ValidationError("Phone number may only contain digits, spaces, +, - and brackets.")
    digits = sum(ch.isdigit() for ch in phone)
    if digits < 7 or digits > 15:
        raise ValidationError("Phone number must contain between 7 and 15 digits.")
    return phone


def validate_email(value: object) -> str:
    email = clean_text(
        value,
        "Email",
        min_length=5,
        max_length=config.MAX_EMAIL_LENGTH,
    ).lower()
    if not _EMAIL_RE.match(email):
        raise ValidationError("Enter a valid email address, for example name@example.com.")
    local_part = email.split("@", 1)[0]
    if len(local_part) > 64:
        raise ValidationError("The part of the email before @ is too long.")
    return email


def validate_license(value: object) -> str:
    licence = clean_text(
        value,
        "Licence number",
        min_length=3,
        max_length=20,
        allowed_chars=_LICENSE_RE,
    )
    return licence.upper()


def validate_password(value: object, *, email: str = "", name: str = "") -> str:
    if not isinstance(value, str) or not value:
        raise ValidationError("Password is required.")
    if value != value.strip():
        raise ValidationError("Password must not start or end with a space.")
    if len(value) < config.MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"Password must be at least {config.MIN_PASSWORD_LENGTH} characters long."
        )
    if len(value) > config.MAX_PASSWORD_LENGTH:
        raise ValidationError(
            f"Password must be at most {config.MAX_PASSWORD_LENGTH} characters long."
        )
    if not any(ch.islower() for ch in value):
        raise ValidationError("Password must contain a lower-case letter.")
    if not any(ch.isupper() for ch in value):
        raise ValidationError("Password must contain an upper-case letter.")
    if not any(ch.isdigit() for ch in value):
        raise ValidationError("Password must contain a digit.")
    if not any(ch in _PASSWORD_SPECIALS for ch in value):
        raise ValidationError("Password must contain a symbol, for example ! or #.")
    lowered = value.lower()
    if email and lowered == email.lower():
        raise ValidationError("Password must not be the same as your email address.")
    if name and lowered == name.lower():
        raise ValidationError("Password must not be the same as your name.")
    if len(set(value)) < 4:
        raise ValidationError("Password is too repetitive. Choose a stronger password.")
    return value


def validate_date(value: object, *, allow_past: bool = False, today: date_cls | None = None) -> date_cls:
    if value is None or not str(value).strip():
        raise ValidationError("Date is required.")
    text = str(value).strip()
    if not _DATE_RE.match(text):
        raise ValidationError("Enter the date as YYYY-MM-DD, for example 2026-05-14.")
    try:
        parsed = datetime.strptime(text, config.DATE_FORMAT).date()
    except ValueError as exc:
        raise ValidationError("Enter the date as YYYY-MM-DD, for example 2026-05-14.") from exc
    reference = today or date_cls.today()
    if not allow_past and parsed < reference:
        raise ValidationError("The date cannot be in the past.")
    return parsed


def validate_time(value: object) -> "datetime.time":
    if value is None or not str(value).strip():
        raise ValidationError("Time is required.")
    text = str(value).strip()
    if not _TIME_RE.match(text):
        raise ValidationError("Enter the time as HH:MM in 24-hour format, for example 14:30.")
    try:
        return datetime.strptime(text, config.TIME_FORMAT).time()
    except ValueError as exc:
        raise ValidationError("Enter the time as HH:MM in 24-hour format, for example 14:30.") from exc


def combine_date_time(day: date_cls, moment: "datetime.time") -> datetime:
    return datetime.combine(day, moment)
