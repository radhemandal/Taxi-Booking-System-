"""Password hashing and login throttling."""

from __future__ import annotations

import unittest

from taxi_booking.security import LoginThrottle, hash_password, verify_password


class PasswordTests(unittest.TestCase):
    def test_hash_is_salted_and_verifies(self):
        first = hash_password("Str0ng!Passw0rd")
        second = hash_password("Str0ng!Passw0rd")
        self.assertNotEqual(first, second, "each hash must use a fresh salt")
        self.assertNotIn("Str0ng!Passw0rd", first)
        self.assertTrue(first.startswith("pbkdf2_sha256$"))
        self.assertTrue(verify_password("Str0ng!Passw0rd", first))
        self.assertTrue(verify_password("Str0ng!Passw0rd", second))

    def test_wrong_password_rejected(self):
        stored = hash_password("Str0ng!Passw0rd")
        self.assertFalse(verify_password("str0ng!passw0rd", stored))
        self.assertFalse(verify_password("", stored))

    def test_tampered_or_malformed_hash_rejected(self):
        stored = hash_password("Str0ng!Passw0rd")
        scheme, iterations, salt, digest = stored.split("$")
        flipped = digest[:-1] + ("0" if digest[-1] != "0" else "1")
        self.assertFalse(verify_password("Str0ng!Passw0rd", f"{scheme}${iterations}${salt}${flipped}"))
        for bad in ("", "plain", "md5$1$aa$bb", "pbkdf2_sha256$1$zz$zz", "pbkdf2_sha256$99999999$aa$bb"):
            self.assertFalse(verify_password("Str0ng!Passw0rd", bad), bad)

    def test_empty_password_cannot_be_hashed(self):
        with self.assertRaises(ValueError):
            hash_password("")


class ThrottleTests(unittest.TestCase):
    def setUp(self):
        self.time = [1000.0]
        self.throttle = LoginThrottle(max_attempts=3, lockout_seconds=60, clock=lambda: self.time[0])

    def test_locks_after_max_attempts_and_expires(self):
        self.assertFalse(self.throttle.is_locked("a@b.com")[0])
        for _ in range(3):
            self.throttle.register_failure("a@b.com")
        locked, remaining = self.throttle.is_locked("a@b.com")
        self.assertTrue(locked)
        self.assertGreater(remaining, 0)

        self.time[0] += 61
        self.assertFalse(self.throttle.is_locked("a@b.com")[0])

    def test_successful_login_clears_failures(self):
        for _ in range(2):
            self.throttle.register_failure("a@b.com")
        self.throttle.reset("a@b.com")
        self.throttle.register_failure("a@b.com")
        self.assertFalse(self.throttle.is_locked("a@b.com")[0])

    def test_identifier_is_case_insensitive(self):
        for _ in range(3):
            self.throttle.register_failure("Admin@Example.com")
        self.assertTrue(self.throttle.is_locked("admin@example.com")[0])


if __name__ == "__main__":
    unittest.main()
