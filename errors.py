"""Exception hierarchy used across the application."""

from __future__ import annotations


class TaxiError(Exception):
    """Base class for every expected application error."""


class ValidationError(TaxiError):
    """User input is missing, malformed or violates a business rule."""


class AuthError(TaxiError):
    """Login failed or an account may not perform this action."""


class AccessDenied(TaxiError):
    """The signed-in user does not own the requested object."""


class BookingError(TaxiError):
    """A booking operation is not allowed."""


class StorageError(TaxiError):
    """A data file is missing, unreadable or corrupt."""
