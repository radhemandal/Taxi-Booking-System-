"""Entry point.

Text files (default):
    python3 main.py [--data-dir PATH]

MySQL / MariaDB:
    python3 main.py --mysql --mysql-user root --mysql-database taxi_booking
    python3 main.py --mysql --mysql-no-ssl    # local server, self-signed TLS
    TAXI_MYSQL_PASSWORD=... python3 main.py --mysql

The MySQL password is best supplied through TAXI_MYSQL_PASSWORD so it does not
end up in the shell history; --mysql-password is accepted for convenience.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Taxi Booking System (Tkinter GUI)")
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Folder for the text data files (default: ./data)",
    )
    parser.add_argument(
        "--mysql",
        action="store_true",
        help="Store everything in a MySQL/MariaDB database instead of text files",
    )
    parser.add_argument(
        "--mysql-host",
        default=None,
        help="Database host (default: TAXI_MYSQL_HOST or 127.0.0.1)",
    )
    parser.add_argument(
        "--mysql-port",
        type=int,
        default=None,
        help="Database port (default: TAXI_MYSQL_PORT or 3306)",
    )
    parser.add_argument(
        "--mysql-user",
        default=None,
        help="Database user (default: TAXI_MYSQL_USER or root)",
    )
    parser.add_argument(
        "--mysql-password",
        default=None,
        help="Database password (prefer the TAXI_MYSQL_PASSWORD environment variable)",
    )
    parser.add_argument(
        "--mysql-database",
        default=None,
        help="Database name, created when missing (default: taxi_booking)",
    )
    parser.add_argument(
        "--mysql-no-ssl",
        action="store_true",
        help="Connect without TLS (needed for a local server with a self-signed certificate)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        import tkinter  # noqa: F401
    except ImportError:
        print(
            "Tkinter is not available in this Python installation.\n"
            "On Debian/Ubuntu install it with: sudo apt install python3-tk",
            file=sys.stderr,
        )
        return 1

    from taxi_booking import config
    from taxi_booking.errors import TaxiError
    from taxi_booking.gui import run

    storage = None
    if args.mysql:
        from taxi_booking.mysql_storage import MySQLManager

        try:
            storage = MySQLManager(
                host=args.mysql_host or config.MYSQL_HOST,
                port=args.mysql_port or config.MYSQL_PORT,
                user=args.mysql_user or config.MYSQL_USER,
                password=(
                    config.MYSQL_PASSWORD
                    if args.mysql_password is None
                    else args.mysql_password
                ),
                database=args.mysql_database or config.MYSQL_DATABASE,
                ssl_disabled=args.mysql_no_ssl or config.MYSQL_SSL_DISABLED,
            )
        except TaxiError as exc:
            print(f"Cannot start: {exc}", file=sys.stderr)
            return 1
        print(
            f"Using MySQL database '{storage.database}' on "
            f"{storage.host}:{storage.port} (driver: {storage.driver_name})"
        )

    try:
        run(args.data_dir, storage)
    except TaxiError as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 1
    except tkinter.TclError as exc:  # no display / windowing system
        print(f"Cannot open the window: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
