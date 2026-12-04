"""Offline validator checks. Run with py -3 -B -m unittest discover -s tests."""

from contextlib import redirect_stdout
from decimal import Decimal
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import validate_migration as validator
from create_test_fixture import COLUMNS


class MigrationValidationTests(unittest.TestCase):
    def setUp(self):
        self.source = {name: value for name, _, value in COLUMNS}
        self.columns = dict(validator.EXPECTED)
        self.target = dict(self.source)
        for name in validator.TEMPORAL_COLUMNS:
            self.target[name] = self.source[name].isoformat() + "0"
        self.target["test_float"] = 12.345000267028809
        self.target["test_char"] += " "
        self.target["test_blob"] = memoryview(self.target["test_blob"])

    def validate(self, rows):
        output = io.StringIO()
        with redirect_stdout(output):
            checks = validator.Checks()
            validator.compare_schema(checks, self.columns)
            validator.compare_rows(checks, [self.source], len(rows), rows, self.columns)
            result = checks.finish()
        return result, output.getvalue()

    def test_successful_validation_and_summary_order(self):
        result, output = self.validate([self.target])
        self.assertEqual(result, 0)
        self.assertEqual(output.splitlines(), [
            "Rows: 5 passed, 0 failed",
            "Schema: 111 passed, 0 failed",
            "Values: 22 passed, 0 failed",
        ])

    def source_connection(self, **changes):
        schema = [
            (name, data_type, "NO", "PRI" if name == "id" else "", None, "")
            for name, data_type, _ in COLUMNS
        ]
        row = {**self.source, "test_timestamp": Decimal("1795609845.123456"), **changes}
        cursor = Mock()
        cursor.fetchone.return_value = ("migration_test", "migration_agent@localhost")
        cursor.fetchall.side_effect = [schema, [tuple(row.values())]]
        conn = Mock()
        conn.cursor.return_value = cursor
        return conn, cursor

    def test_read_source_preserves_exact_utc_fraction(self):
        conn, _ = self.source_connection()
        with patch.object(validator, "connect_mysql", return_value=conn):
            self.assertEqual(validator.read_source(), [self.source])

    def test_corrupted_source_stops_before_destination(self):
        conn, cursor = self.source_connection(test_int=self.source["test_int"] + 1)
        output = io.StringIO()
        with (
            patch.object(validator, "connect_mysql", return_value=conn),
            patch.object(validator, "read_destination") as read_destination,
            patch.object(sys, "argv", ["validate_migration.py"]),
            redirect_stdout(output),
        ):
            self.assertEqual(validator.main(), 1)
        self.assertIn("test_int", output.getvalue())
        read_destination.assert_not_called()
        conn.close.assert_called_once()
        cursor.close.assert_called_once()
        statements = [call.args[0].strip().upper() for call in cursor.execute.call_args_list]
        self.assertIn("UNIX_TIMESTAMP", statements[-1])
        for statement in statements:
            self.assertTrue(statement.startswith("SELECT"))
            self.assertNotIn("FOR UPDATE", statement)

    def test_corrupted_source_schema_stops_before_reading_values(self):
        cursor = Mock()
        cursor.fetchone.return_value = ("migration_test", "migration_agent@localhost")
        cursor.fetchall.return_value = []
        conn = Mock()
        conn.cursor.return_value = cursor
        with patch.object(validator, "connect_mysql", return_value=conn):
            with self.assertRaisesRegex(validator.FixtureError, "Unexpected schema"):
                validator.read_source()
        self.assertEqual(cursor.execute.call_count, 2)
        conn.close.assert_called_once()

    def test_temporal_precision_loss_and_seventh_digit(self):
        self.target["test_datetime"] = "2026-11-25T12:30:45.123000"
        self.target["test_timestamp"] = "2026-11-25T12:30:45.1234561"
        result, output = self.validate([self.target])
        self.assertEqual(result, 1)
        self.assertIn("test_datetime: temporal value or fractional precision mismatch", output)
        self.assertIn("test_timestamp: temporal value or fractional precision mismatch", output)

    def test_numerical_discrepancies(self):
        self.columns["test_bigint"] = self.columns["test_int"]
        self.target["test_bigint"] = -(2**31)
        self.target["test_decimal"] -= Decimal("0.0004")
        result, output = self.validate([self.target])
        self.assertEqual(result, 1)
        self.assertIn("test_bigint: numeric overflow", output)
        self.assertIn("test_decimal: value mismatch", output)

    def test_missing_column(self):
        del self.columns["test_text"]
        del self.target["test_text"]
        result, output = self.validate([self.target])
        self.assertEqual(result, 1)
        self.assertIn("Missing columns: ['test_text']", output)

    def test_duplicate_row_identifiers(self):
        result, output = self.validate([self.target, self.target.copy()])
        self.assertEqual(result, 1)
        self.assertIn("SQL Server has duplicate, NULL, or non-integer row IDs", output)

    def test_sqlstate_is_sanitized(self):
        error = RuntimeError("28000", "server details and password")
        message = validator.safe_error("SQL Server destination", error)
        self.assertIn("SQLSTATE 28000", message)
        self.assertNotIn("password", message)
        invalid = validator.safe_error("SQL Server destination", RuntimeError("28000 secret"))
        self.assertNotIn("SQLSTATE", invalid)


if __name__ == "__main__":
    unittest.main()
