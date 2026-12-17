"""Persistence: the RecordStore contract and the text-file backend.

``RecordStore`` is the small interface ``TaxiService`` depends on, so the same
application logic runs on text files (``FileManager``) or on a MySQL/MariaDB
database (``MySQLManager`` in ``mysql_storage.py``)::

    store.load("customers")          -> list[dict]
    store.save("bookings", records)  -> None

``FileManager`` keeps one JSON-object-per-line file per entity inside the data
directory. Writing is atomic (temp file + ``os.replace``) so a crash mid-save
cannot truncate an existing file, and files are created owner-read/write only.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path

from . import config
from .errors import StorageError

#: Entity names used by ``RecordStore.load`` / ``RecordStore.save``.
ENTITIES = ("customers", "drivers", "admins", "bookings")


class RecordStore:
    """Minimal persistence interface used by :class:`taxi_booking.services.TaxiService`."""

    def load(self, entity: str) -> list[dict]:
        """Return every stored record of *entity* (empty list when none)."""
        raise NotImplementedError

    def save(self, entity: str, records: list[dict]) -> None:
        """Store *records* as the complete contents of *entity*."""
        raise NotImplementedError

    @staticmethod
    def _check_entity(entity: str) -> str:
        if entity not in ENTITIES:
            raise StorageError(f"Unknown data set '{entity}'.")
        return entity


class FileManager(RecordStore):
    """Reads and writes the system's text data files."""

    def __init__(self, data_dir: Path | str | None = None) -> None:
        self.data_dir = Path(data_dir or config.DATA_DIR).expanduser()
        self.customers_file = self.data_dir / config.CUSTOMERS_FILE
        self.drivers_file = self.data_dir / config.DRIVERS_FILE
        self.admins_file = self.data_dir / config.ADMINS_FILE
        self.bookings_file = self.data_dir / config.BOOKINGS_FILE
        self._io_lock = threading.RLock()
        self.ensure_data_dir()

    # -- directory handling -------------------------------------------------
    def ensure_data_dir(self) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(self.data_dir, 0o700)
        except OSError as exc:
            raise StorageError(
                f"Cannot create the data folder '{self.data_dir}': {exc.strerror or exc}"
            ) from exc

    # -- entity <-> file mapping --------------------------------------------
    def path_for(self, entity: str) -> Path:
        """Return the file that holds *entity*."""
        paths = {
            "customers": self.customers_file,
            "drivers": self.drivers_file,
            "admins": self.admins_file,
            "bookings": self.bookings_file,
        }
        key = self._check_entity(entity)
        return paths[key]

    def load(self, entity: str) -> list[dict]:
        return self.load_records(self.path_for(entity))

    def save(self, entity: str, records: list[dict]) -> None:
        self.write_records(self.path_for(entity), records)

    # -- reading ------------------------------------------------------------
    def load_records(self, path: Path) -> list[dict]:
        """Return every record stored in *path* (empty list when absent)."""
        path = Path(path)
        with self._io_lock:
            if not path.exists():
                return []
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as exc:
                raise StorageError(f"Cannot read '{path.name}': {exc.strerror or exc}") from exc
        records: list[dict] = []
        for number, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise StorageError(
                    f"'{path.name}' is corrupt on line {number}: {exc.msg}."
                ) from exc
            if not isinstance(record, dict):
                raise StorageError(f"'{path.name}' line {number} is not a valid record.")
            records.append(record)
        return records

    # -- writing ------------------------------------------------------------
    def write_records(self, path: Path, records: list[dict]) -> None:
        """Atomically replace *path* with *records*."""
        path = Path(path)
        self.ensure_data_dir()
        payload = "".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records
        )
        temporary: str | None = None
        try:
            with self._io_lock:
                descriptor, temporary = tempfile.mkstemp(
                    dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
                )
                with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(temporary, 0o600)
                os.replace(temporary, path)
                temporary = None
        except OSError as exc:
            raise StorageError(f"Cannot save '{path.name}': {exc.strerror or exc}") from exc
        finally:
            if temporary and os.path.exists(temporary):
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def file_paths(self) -> dict[str, Path]:
        return {
            "customers": self.customers_file,
            "drivers": self.drivers_file,
            "admins": self.admins_file,
            "bookings": self.bookings_file,
        }
