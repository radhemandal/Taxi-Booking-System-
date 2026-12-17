-- =====================================================================
--  Taxi Booking System - manual database setup
--  Paste this whole file into MySQL Workbench and run it (Ctrl+Shift+Enter
--  runs the whole script; the lightning bolt on one statement runs just that).
--  It is safe to run more than once: everything uses IF NOT EXISTS.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS taxi_booking
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE taxi_booking;

-- ---------------------------------------------------------------------
-- Accounts: one table per role, same shape as the app's record model.
-- Passwords are stored as PBKDF2 hashes by the app, never as plain text.
-- ---------------------------------------------------------------------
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------------------------------------------------------------------
-- Bookings. DATE and TIME are reserved words, hence trip_date/trip_time.
-- driver_id stays NULL until an administrator assigns a driver.
-- ---------------------------------------------------------------------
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------------------------------------------------------------------
-- Reporting view: every account from the three role tables in one place.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW users AS
    SELECT id, name, email, phone, address, role, created_at FROM customers
    UNION ALL
    SELECT id, name, email, phone, address, role, created_at FROM drivers
    UNION ALL
    SELECT id, name, email, phone, address, role, created_at FROM admins;

-- =====================================================================
--  Optional: create a dedicated login for the app (run once, change the
--  password). Then start the app with --mysql-user taxi_app --mysql-password.
-- =====================================================================
-- CREATE USER IF NOT EXISTS 'taxi_app'@'localhost' IDENTIFIED BY 'ChangeMe!12345';
-- GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, ALTER, REFERENCES
--     ON taxi_booking.* TO 'taxi_app'@'localhost';
-- FLUSH PRIVILEGES;

-- =====================================================================
--  Handy queries once the app has created some data
-- =====================================================================
-- SELECT * FROM users;
-- SELECT b.id, c.name AS customer, d.name AS driver,
--        b.pickup, b.dropoff, b.trip_date, b.trip_time, b.status
--   FROM bookings b
--   JOIN customers c ON c.id = b.customer_id
--   LEFT JOIN drivers d ON d.id = b.driver_id
--  ORDER BY b.trip_date, b.trip_time;
-- SELECT d.name, COUNT(b.id) AS trips
--   FROM drivers d LEFT JOIN bookings b ON b.driver_id = d.id
--  GROUP BY d.name ORDER BY trips DESC;
