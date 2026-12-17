# Taxi Booking System

A desktop taxi-booking application built with Python and Tkinter. It supports
customer, driver, and administrator accounts, and can store data in local text
files or in MySQL/MariaDB.

## Features

- Customers can register, book trips, edit or cancel eligible bookings, and view
  their booking status.
- Administrators can manage bookings, assign available drivers, and add driver
  accounts.
- Drivers can view assigned trips and mark trips completed.
- Booking rules prevent overlapping driver assignments and restrict late
  cancellations.
- Passwords are stored as salted PBKDF2 hashes.

## Demo accounts

These are the accounts shown in the current demo database. They are not
automatically inserted by the application or `database_setup.sql`.

| Role | Name | Email |
| --- | --- | --- |
| Customer | Mukesh | mukesh123@gmail.com |
| Customer | John | john@gmail.com |
| Driver | Sunny | sunny123@gmail.com |
| Administrator | Manish Mandal | manish123@gmail.com |

Administrator demo login:

- **Email:** `manish123@gmail.com`
- **Password:** `Manish1818#`

This password is for the local demo account only. Change it before using the
account outside a demo environment. Customers can register from the sign-in
screen; administrators can add drivers from the **Drivers** tab.

## Requirements

- Python 3.10 or newer
- Tkinter (on Debian/Ubuntu, install it with `sudo apt install python3-tk`)
- For MySQL/MariaDB storage, install a Python driver:

  ```bash
  python3 -m pip install PyMySQL
  ```

The application also supports `mysql-connector-python` if PyMySQL is not
installed.

## Run with local file storage

From the project directory:

```bash
python3 main.py
```

By default, the application stores JSON-lines records in `data/`. To use another
directory:

```bash
python3 main.py --data-dir /path/to/taxi-data
```

## Run with MySQL or MariaDB

Start a local MySQL/MariaDB server, then create the database and an application
account. For MariaDB, open a SQL prompt:

```bash
sudo mariadb
```

Run:

```sql
CREATE DATABASE IF NOT EXISTS taxi_booking
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'taxi_app'@'127.0.0.1' IDENTIFIED BY '1234';
ALTER USER 'taxi_app'@'127.0.0.1' IDENTIFIED BY '1234';
GRANT ALL PRIVILEGES ON taxi_booking.* TO 'taxi_app'@'127.0.0.1';
FLUSH PRIVILEGES;
```

Then start the application with the same connection details:

```bash
export TAXI_MYSQL_HOST=127.0.0.1
export TAXI_MYSQL_PORT=3306
export TAXI_MYSQL_USER=taxi_app
export TAXI_MYSQL_PASSWORD=1234
export TAXI_MYSQL_DATABASE=taxi_booking
python3 main.py --mysql
```

The application creates its tables when it connects. Alternatively, you can
run [`database_setup.sql`](./database_setup.sql) in MySQL Workbench to create
the database and schema manually.

The default connection settings are host `127.0.0.1`, port `3306`, user
`root`, password `1234`, and database `taxi_booking`. Environment variables
override these settings. You can also pass connection options on the command
line; run `python3 main.py --help` to see them. The default password is for
local development only—use a strong password for any shared or deployed
database.

## Tests

Run the unit tests:

```bash
python3 -m unittest discover -v
```

The Tkinter GUI tests need a display. On a headless Linux machine with
`xvfb-run` installed:

```bash
xvfb-run -a python3 -m unittest tests.test_gui_smoke -v
```

MySQL/MariaDB integration tests are skipped unless `TAXI_MYSQL_TEST_PORT` is
set. They create and drop a temporary database, so the test account needs
those privileges:

```bash
TAXI_MYSQL_TEST_HOST=127.0.0.1 \
TAXI_MYSQL_TEST_PORT=3306 \
TAXI_MYSQL_TEST_USER=root \
TAXI_MYSQL_TEST_PASSWORD=1234 \
python3 -m unittest tests.test_mysql_storage -v
```

## Project layout

```text
main.py                    Application entry point
database_setup.sql         Manual MySQL/MariaDB schema setup
taxi_booking/
  config.py                Application and database configuration
  gui.py                   Tkinter user interface
  services.py              Booking rules and account workflows
  storage.py               Local text-file storage
  mysql_storage.py         MySQL/MariaDB storage backend
  models.py                Account and booking models
  security.py              Password hashing and login throttling
  validators.py            Input validation
tests/                     Unit, GUI, and optional database tests
```
