"""Input validation rules."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from taxi_booking import validators
from taxi_booking.errors import ValidationError


class NameTests(unittest.TestCase):
    def test_accepts_normal_names(self):
        for name in ("John Doe", "Mary-Jane O'Neil", "A. Bello"):
            self.assertEqual(validators.validate_name(name), name)
        self.assertEqual(validators.validate_name("  John Doe  "), "John Doe")

    def test_rejects_bad_names(self):
        for name in ("", " ", "J", "12345", "<script>", "John\nDoe", "John" + "x" * 90):
            with self.assertRaises(ValidationError, msg=name):
                validators.validate_name(name)


class EmailTests(unittest.TestCase):
    def test_accepts_and_normalises(self):
        self.assertEqual(
            validators.validate_email("  John.Doe@Example.COM "), "john.doe@example.com"
        )
        self.assertEqual(validators.validate_email("a@b.co"), "a@b.co")

    def test_rejects_invalid(self):
        for value in ("", "john", "john@", "@example.com", "john@example", "john doe@x.com",
                      "john@exa mple.com", "john@@example.com"):
            with self.assertRaises(ValidationError, msg=value):
                validators.validate_email(value)


class PhoneTests(unittest.TestCase):
    def test_accepts(self):
        for value in ("0712345678", "+254712345678", "+1 (555) 010-9999", "020 7946 0018"):
            self.assertEqual(validators.validate_phone(value), value.strip())

    def test_rejects(self):
        for value in ("", "12", "abcdefgh", "0712345678; DROP TABLE", "1" * 16):
            with self.assertRaises(ValidationError, msg=value):
                validators.validate_phone(value)


class PasswordTests(unittest.TestCase):
    def test_accepts_strong(self):
        self.assertEqual(validators.validate_password("Str0ng!Passw0rd"), "Str0ng!Passw0rd")

    def test_rejects_weak(self):
        cases = [
            "Short1!",  # too short
            "alllowercase1!",  # no upper
            "ALLUPPERCASE1!",  # no lower
            "NoDigits!!!!!",  # no digit
            "NoSymbols12345",  # no symbol
            " Admin@12345",  # surrounding space
            "aaaaaaaaaa1!",  # too repetitive / no upper
        ]
        for value in cases:
            with self.assertRaises(ValidationError, msg=value):
                validators.validate_password(value)

    def test_rejects_password_equal_to_identity(self):
        with self.assertRaises(ValidationError):
            validators.validate_password("John@Doe12345", email="john@doe12345")


class DateAndTimeTests(unittest.TestCase):
    def test_date_parsing(self):
        tomorrow = date.today() + timedelta(days=1)
        self.assertEqual(
            validators.validate_date(tomorrow.strftime("%Y-%m-%d")), tomorrow
        )

    def test_rejects_past_and_bad_dates(self):
        yesterday = date.today() - timedelta(days=1)
        with self.assertRaises(ValidationError):
            validators.validate_date(yesterday.strftime("%Y-%m-%d"))
        for value in ("", "2026-13-01", "14/05/2026", "tomorrow", "2026-02-30"):
            with self.assertRaises(ValidationError, msg=value):
                validators.validate_date(value)

    def test_time_parsing(self):
        self.assertEqual(validators.validate_time("07:05").strftime("%H:%M"), "07:05")
        for value in ("", "24:00", "7:5", "7pm", "12:60"):
            with self.assertRaises(ValidationError, msg=value):
                validators.validate_time(value)


class AddressAndTextTests(unittest.TestCase):
    def test_address_needs_substance(self):
        self.assertTrue(validators.validate_address("12 Main Street, Nairobi"))
        with self.assertRaises(ValidationError):
            validators.validate_address("Nairobi")
        with self.assertRaises(ValidationError):
            validators.validate_address("ab")

    def test_control_characters_rejected(self):
        with self.assertRaises(ValidationError):
            validators.clean_text("Main\x00Street", "Pickup location")
        with self.assertRaises(ValidationError):
            validators.clean_text("Main\x07Street", "Pickup location")

    def test_licence_normalised(self):
        self.assertEqual(validators.validate_license(" ab-123 "), "AB-123")
        with self.assertRaises(ValidationError):
            validators.validate_license("!!")


if __name__ == "__main__":
    unittest.main()
