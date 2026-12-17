"""Taxi Booking System - Python GUI application (Tkinter + text-file storage).

Layers
------
config      : paths and tunable rules
errors      : exception hierarchy
validators  : input validation / sanitising
security    : password hashing (PBKDF2) and login throttling
models      : User, Customer, Driver, Admin, Booking (see class diagram)
storage     : FileManager - atomic text-file persistence (RecordStore interface)
mysql_storage: MySQLManager - same interface backed by MySQL/MariaDB
services    : TaxiService - all business rules and permission checks
gui         : Tkinter user interface
"""

from .models import Admin, Booking, Customer, Driver, User
from .services import TaxiService
from .mysql_storage import MySQLManager
from .storage import FileManager

__all__ = [
    "Admin",
    "Booking",
    "Customer",
    "Driver",
    "FileManager",
    "MySQLManager",
    "TaxiService",
    "User",
]
__version__ = "1.0.0"
