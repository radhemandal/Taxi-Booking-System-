"""MySQL / MariaDB persistence backend.

``MySQLManager`` implements the same :class:`~taxi_booking.storage.RecordStore`
interface as ``FileManager``, so ``TaxiService``, the GUI and every business
rule work unchanged. Tables are created automatically on first connection.

Driver: ``PyMySQL`` is used when installed, otherwise ``mysql-connector-python``.
Install one of them, for example::

    pip install PyMySQL

Configuration (environment variables, or the ``--mysql-*`` command-line flags)::

    TAXI_MYSQL_HOST       default 127.0.0.1
    TAXI_MYSQL_PORT       default 3306
    TAXI_MYSQL_USER       default root
    TAXI_MYSQL_PASSWORD   default 1234 (prefer this over a command-line flag)
    TAXI_MYSQL_DATABASE   default taxi_booking (created when missing)
"""

from __future__ import annotations

import datetime as dt
import re
import threading
from typing import Any, Callable

from . import config
from .errors import StorageError
from .storage import RecordStore

_DATABASE_RE = re.compile(r"[A-Za-z0-9_]{1,64}")

# Column layout per entity. Text files store bookings' date/time as
# "date"/"time"; the database uses trip_date/trip_time because DATE and TIME
# are reserved words in MySQL.
_COMMON_COLUMNS = (
    "id",
    "name",
    "email",
    "phone",
    "address",
    "password_hash",
    "created_at",
    "role",
)
_ENTITIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "customers": ("customers", _COMMON_COLUMNS),
    "drivers": ("drivers", _COMMON_COLUMNS + ("license_number", "status")),
    "admins": ("admins", _COMMON_COLUMNS),
    "bookings": (
        "bookings",
        (
            "id",
            "customer_id",
            "driver_id",
            "pickup",
            "dropoff",
            "trip_date",
            "trip_time",
            "status",
            "created_at",
            "updated_at",
        ),
    ),
}

# Record key -> column name, per entity, where the two differ.
_COLUMN_ALIASES: dict[str, dict[str, str]] = {
    "bookings": {"date": "trip_date", "time": "trip_time"},
}

SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS customers (
        id            VARCHAR(32)  NOT NULL PRIMARY KEY,
        name          VARCHAR(80)  NOT NULL,
        email         VARCHAR(254) NOT NULL,
        phone         VARCHAR(32)  NOT NULL DEFAULT '',
        address       VARCHAR(255) NOT NULL DEFAULT '',
        password_hash VARCHAR(255) NOT NULL,
        created_at    VARCHAR(32)  NOT NULL,
        role          VARCHAR(16)  NOT NULL DEFAULT 'customer',
        UNIQUE KEY uq_customers_email (email)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS drivers (
        id             VARCHAR(32)  NOT NULL PRIMARY KEY,
        name           VARCHAR(80)  NOT NULL,
        email          VARCHAR(254) NOT NULL,
        phone          VARCHAR(32)  NOT NULL DEFAULT '',
        address        VARCHAR(255) NOT NULL DEFAULT '',
        password_hash  VARCHAR(255) NOT NULL,
        created_at     VARCHAR(32)  NOT NULL,
        role           VARCHAR(16)  NOT NULL DEFAULT 'driver',
        license_number VARCHAR(40)  NOT NULL,
        status         VARCHAR(16)  NOT NULL DEFAULT 'active',
        UNIQUE KEY uq_drivers_email (email)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS admins (
        id            VARCHAR(32)  NOT NULL PRIMARY KEY,
        name          VARCHAR(80)  NOT NULL,
        email         VARCHAR(254) NOT NULL,
        phone         VARCHAR(32)  NOT NULL DEFAULT '',
        address       VARCHAR(255) NOT NULL DEFAULT '',
        password_hash VARCHAR(255) NOT NULL,
        created_at    VARCHAR(32)  NOT NULL,
        role          VARCHAR(16)  NOT NULL DEFAULT 'admin',
        UNIQUE KEY uq_admins_email (email)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS bookings (
        id          VARCHAR(32)  NOT NULL PRIMARY KEY,
        customer_id VARCHAR(32)  NOT NULL,
        driver_id   VARCHAR(32)  NULL,
        pickup      VARCHAR(120) NOT NULL,
        dropoff     VARCHAR(120) NOT NULL,
        trip_date   DATE         NOT NULL,
        trip_time   TIME         NOT NULL,
        status      VARCHAR(16)  NOT NULL DEFAULT 'Pending',
        created_at  VARCHAR(32)  NOT NULL,
        updated_at  VARCHAR(32)  NOT NULL,
        KEY idx_bookings_customer (customer_id, trip_date, trip_time),
        KEY idx_bookings_driver (driver_id, trip_date, trip_time),
        CONSTRAINT fk_bookings_customer FOREIGN KEY (customer_id)
            REFERENCES customers (id) ON DELETE CASCADE,
        CONSTRAINT fk_bookings_driver FOREIGN KEY (driver_id)
            REFERENCES drivers (id) ON DELETE SET NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    # Convenience view for ad-hoc reporting across all three account roles.
    """
    CREATE OR REPLACE VIEW users AS
        SELECT id, name, email, phone, address, role, created_at FROM customers
        UNION ALL
        SELECT id, name, email, phone, address, role, created_at FROM drivers
        UNION ALL
        SELECT id, name, email, phone, address, role, created_at FROM admins
    """,
)


def _load_driver() -> tuple[str, Callable[..., Any]]:
    """Return (name, connect) for the first installed MySQL driver."""
    try:
        import pymysql  # type: ignore

        def connect(**kwargs):
            return pymysql.connect(charset="utf8mb4", **kwargs)

        return "pymysql", connect
    except ImportError:
        pass
    try:
        import mysql.connector  # type: ignore

        def connect(**kwargs):
            return mysql.connector.connect(charset="utf8mb4", **kwargs)

        return "mysql.connector", connect
    except ImportError:
        pass
    raise StorageError(
        "MySQL support needs a driver module. Install one with:\n"
        "    pip install PyMySQL\n"
        "or:\n"
        "    pip install mysql-connector-python"
    )


def _as_text(value: Any) -> str:
    """Normalise a database value (DATE, TIME, timedelta...) to a plain string."""
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, dt.date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, dt.time):
        return value.strftime("%H:%M")
    if isinstance(value, dt.timedelta):
        total = int(value.total_seconds())
        return f"{total // 3600:02d}:{total % 3600 // 60:02d}"
    return str(value)


class MySQLManager(RecordStore):
    """Stores customers, drivers, admins and bookings in MySQL/MariaDB."""

    def __init__(
        self,
        host: str | None = None,
        port: int | None = None,
        user: str | None = None,
        password: str | None = None,
        database: str | None = None,
        ssl_disabled: bool = False,
        connect: Callable[..., Any] | None = None,
    ) -> None:
        self.host = host or config.MYSQL_HOST
        self.port = int(port or config.MYSQL_PORT)
        self.user = user or config.MYSQL_USER
        self.password = config.MYSQL_PASSWORD if password is None else password
        self.database = database or config.MYSQL_DATABASE
        self.ssl_disabled = bool(ssl_disabled)
        if not _DATABASE_RE.fullmatch(self.database):
            raise StorageError(
                f"'{self.database}' is not a valid database name "
                "(letters, digits and underscores only)."
            )
        self.driver_name, self._connect = _load_driver() if connect is None else ("custom", connect)
        self._lock = threading.RLock()
        self._conn: Any = None
        self._ensure_database()
        self._create_schema()

    # ------------------------------------------------------------ connection
    def _connect_to(self, database: str | None) -> Any:
        target = self.database if database is None else database
        options = {
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "password": self.password,
            "database": target,
            "connect_timeout": 10,
        }
        if self.ssl_disabled:
            options["ssl_disabled"] = True
        try:
            return self._connect(**options)
        except Exception as exc:  # driver specific exceptions
            hint = ""
            message = str(exc).lower()
            if not self.ssl_disabled and ("ssl" in message or "tls" in message):
                hint = (
                    "\nThe server's TLS certificate was rejected. For a local server with a "
                    "self-signed certificate, add --mysql-no-ssl "
                    "(or set TAXI_MYSQL_SSL_DISABLED=1)."
                )
            raise StorageError(
                f"Cannot connect to MySQL at {self.host}:{self.port} "
                f"(database '{target}', user '{self.user}'): {exc}{hint}"
            ) from exc

    def _ensure_database(self) -> None:
        """Connect, creating the database first when it does not exist yet."""
        try:
            self._conn = self._connect_to(None)
            return
        except StorageError as exc:
            message = str(exc).lower()
            missing = "1049" in message or "unknown database" in message
            if not missing:
                raise
        admin = self._connect_to("")
        with admin.cursor() as cursor:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{self.database}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        admin.commit()
        try:
            admin.close()
        except Exception:
            pass
        self._conn = self._connect_to(None)

    def _connection(self) -> Any:
        """Return a live connection, reconnecting when the server dropped it."""
        with self._lock:
            if self._conn is None:
                self._conn = self._connect_to(None)
            else:
                try:
                    self._conn.ping(reconnect=False)
                except Exception:
                    try:
                        self._conn.close()
                    except Exception:
                        pass
                    self._conn = self._connect_to(None)
            return self._conn

    def _create_schema(self) -> None:
        with self._lock:
            connection = self._connection()
            try:
                with connection.cursor() as cursor:
                    for statement in SCHEMA_STATEMENTS:
                        try:
                            cursor.execute(statement)
                        except Exception as exc:
                            # Only the reporting view is optional; tables are not.
                            if "VIEW" in statement.upper():
                                continue
                            raise StorageError(f"Cannot create the database tables: {exc}") from exc
                connection.commit()
            except StorageError:
                raise
            except Exception as exc:
                raise StorageError(f"Cannot create the database tables: {exc}") from exc

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    # ------------------------------------------------------------ querying
    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        """Run a read-only query and return the rows as dictionaries."""
        with self._lock:
            connection = self._connection()
            try:
                with connection.cursor() as cursor:
                    cursor.execute(sql, params)
                    columns = [column[0] for column in cursor.description or ()]
                    rows = cursor.fetchall() or []
            except Exception as exc:
                raise StorageError(f"Query failed: {exc}") from exc
        return [dict(zip(columns, row)) for row in rows]

    # ------------------------------------------------------- RecordStore API
    def load(self, entity: str) -> list[dict]:
        table, columns = _ENTITIES[self._check_entity(entity)]
        rows = self.query(f"SELECT {', '.join(columns)} FROM {table}")
        return [self._to_record(entity, row) for row in rows]

    def save(self, entity: str, records: list[dict]) -> None:
        table, columns = _ENTITIES[self._check_entity(entity)]
        if not records:
            return
        placeholders = ", ".join(["%s"] * len(columns))
        updates = ", ".join(f"{c} = VALUES({c})" for c in columns if c != "id")
        sql = (
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) "
            f"ON DUPLICATE KEY UPDATE {updates}"
        )
        rows = [self._to_row(entity, record, columns) for record in records]
        with self._lock:
            connection = self._connection()
            try:
                with connection.cursor() as cursor:
                    cursor.executemany(sql, rows)
                connection.commit()
            except Exception as exc:
                try:
                    connection.rollback()
                except Exception:
                    pass
                raise StorageError(f"Cannot save to MySQL: {exc}") from exc

    # ------------------------------------------------------------- mapping
    @staticmethod
    def _record_key(entity: str, column: str) -> str:
        for record_key, column_name in _COLUMN_ALIASES.get(entity, {}).items():
            if column_name == column:
                return record_key
        return column

    def _to_record(self, entity: str, row: dict) -> dict:
        return {
            self._record_key(entity, column): _as_text(value) for column, value in row.items()
        }

    @staticmethod
    def _to_row(entity: str, record: dict, columns: tuple[str, ...]) -> tuple:
        values: list[Any] = []
        for column in columns:
            key = MySQLManager._record_key(entity, column)
            value = record.get(key, "")
            if column == "driver_id":
                values.append(value or None)
            elif isinstance(value, (int, float)) or value is None:
                values.append(value)
            else:
                values.append(str(value))
        return tuple(values)

    # -- convenience for reporting -----------------------------------------
    def count(self, entity: str) -> int:
        table, _ = _ENTITIES[self._check_entity(entity)]
        rows = self.query(f"SELECT COUNT(*) AS total FROM {table}")
        return int(rows[0]["total"]) if rows else 0
