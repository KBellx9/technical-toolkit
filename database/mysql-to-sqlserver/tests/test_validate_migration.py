"""Offline validator checks. Run with py -3 -B -m unittest discover -s tests."""

from contextlib import redirect_stdout
from dataclasses import replace
from datetime import datetime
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
        for connect in ("connect_mysql", "connect_sqlserver"):
            self.enterContext(patch.object(
                validator, connect, side_effect=AssertionError("Live connections are disabled in this suite.")
            ))
        self.source = {name: value for name, _, value in COLUMNS}
        self.columns = dict(validator.EXPECTED)
        self.target = dict(self.source)
        for name in validator.TEMPORAL_COLUMNS:
            self.target[name] = self.source[name].isoformat() + "0"
        self.target["test_float"] = 12.345000267028809
        self.target["test_char"] += " "
        self.target["test_blob"] = memoryview(self.target["test_blob"])

    def validate(self, rows, *, case=validator.STANDARD_TYPES, columns=None, target_count=None):
        if columns is None:
            columns = self.columns
        if target_count is None:
            target_count = len(rows)
        output = io.StringIO()
        with redirect_stdout(output):
            checks = validator.Checks()
            validator.compare_case(checks, case, columns, target_count, rows)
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

    def test_standard_cli_validates_the_requested_destination(self):
        conn, _ = self.source_connection()
        output = io.StringIO()
        with (
            patch.object(validator, "connect_mysql", return_value=conn),
            patch.object(
                validator, "read_destination", return_value=(self.columns, 1, [self.target])
            ) as read_destination,
            patch.object(sys, "argv", ["validate_migration.py", "--table", "reviewed"]),
            redirect_stdout(output),
        ):
            self.assertEqual(validator.main(), 0)
        read_destination.assert_called_once_with("dbo", "reviewed")
        self.assertIn("Values: 22 passed, 0 failed", output.getvalue())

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

    def test_recorded_temporal_regressions(self):
        snapshots = (
            ("12:30:45.123000", "07:30:45.123000", 2),
            ("12:30:45.123456", "07:30:45.123456", 1),
        )
        for datetime_value, timestamp_value, failures in snapshots:
            with self.subTest(value_checks_failed=failures):
                target = {
                    **self.target,
                    "test_datetime": f"2026-11-25T{datetime_value}",
                    "test_timestamp": f"2026-11-25T{timestamp_value}",
                }
                result, output = self.validate([target])
                self.assertEqual(result, 1)
                self.assertIn(f"Values: {22 - failures} passed, {failures} failed", output)
                self.assertIn("test_timestamp: temporal value or fractional precision mismatch", output)
                self.assertNotIn(timestamp_value, output)
                self.assertEqual(
                    "test_datetime: temporal value or fractional precision mismatch" in output,
                    failures == 2,
                )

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

    def test_missing_and_extra_rows(self):
        for rows, diagnostic in (
            ([], "Missing row IDs: 1. Extra row IDs: 0."),
            ([self.target, {**self.target, "id": 8675309}], "Missing row IDs: 0. Extra row IDs: 1."),
        ):
            with self.subTest(diagnostic=diagnostic):
                result, output = self.validate(rows)
                self.assertEqual(result, 1)
                self.assertIn(diagnostic, output)
                self.assertNotIn("8675309", output)

    def test_duplicate_row_identifiers(self):
        result, output = self.validate([self.target, self.target.copy()])
        self.assertEqual(result, 1)
        self.assertIn("SQL Server has duplicate, NULL, or non-integer row IDs", output)

    def test_wrong_precision_and_scale(self):
        self.columns["test_decimal"] = ("decimal", None, 14, 3, False)
        self.columns["test_datetime"] = ("datetime2", None, None, 3, False)
        result, output = self.validate([self.target])
        self.assertEqual(result, 1)
        self.assertIn("test_decimal precision: expected 15, found 14.", output)
        self.assertIn("test_decimal scale: expected 4, found 3.", output)
        self.assertIn("test_datetime scale: expected 6, found 3.", output)

    def test_truncated_text_and_binary(self):
        target = {
            **self.target,
            "test_varchar": self.target["test_varchar"][:-1],
            "test_varbinary": self.target["test_varbinary"][:-1],
        }
        result, output = self.validate([target])
        self.assertEqual(result, 1)
        self.assertIn("test_varchar: text discrepancy or truncation", output)
        self.assertIn("test_varbinary: binary discrepancy or truncation", output)

    def test_missing_snapshot_value_is_a_failure(self):
        del self.target["test_text"]
        result, output = self.validate([self.target])
        self.assertEqual(result, 1)
        self.assertIn("test_text: missing value in SQL Server row.", output)

    def test_undeclared_row_field_is_a_failure(self):
        target = {**self.target, "private_field_label": "private field contents"}
        result, output = self.validate([target])
        self.assertEqual(result, 1)
        self.assertIn("1 undeclared field(s)", output)
        self.assertNotIn("private_field_label", output)
        self.assertNotIn("private field contents", output)

    def test_row_count_requires_an_integer(self):
        for count in (True, 1.0):
            with self.subTest(count_type=type(count)):
                result, output = self.validate([self.target], target_count=count)
                self.assertEqual(result, 1)
                self.assertIn("row count must be a non-negative integer", output)

        result, output = self.validate([self.target], target_count=2)
        self.assertEqual(result, 1)
        self.assertIn("row count disagrees with the supplied rows", output)

    def test_schema_metadata_rejects_equal_values_with_wrong_types(self):
        malformed_columns = (
            ("test_char", ("nchar", 10.0, None, None, False), "length"),
            ("test_decimal", ("decimal", None, 15.0, 4, False), "precision"),
            ("test_decimal", ("decimal", None, 15, Decimal(4), False), "scale"),
            ("test_text", ("nvarchar", -1, None, None, 0), "nullability"),
        )
        for name, metadata, attribute in malformed_columns:
            with self.subTest(attribute=attribute):
                result, output = self.validate([self.target], columns={**self.columns, name: metadata})
                self.assertEqual(result, 1)
                self.assertIn(f"{name}: invalid column metadata", output)

    def test_numeric_values_reject_equal_values_with_wrong_types(self):
        malformed_values = (
            ("test_year", 2026, 2026.0, "integer representation mismatch"),
            ("test_year", 1, True, "integer representation mismatch"),
            ("test_decimal", Decimal("1.2500"), 1.25, "decimal representation mismatch"),
            ("test_float", 1.0, True, "floating-point representation mismatch"),
        )
        for name, expected, actual, diagnostic in malformed_values:
            with self.subTest(column=name, actual_type=type(actual)):
                case = replace(validator.STANDARD_TYPES, expected_rows=({**self.source, name: expected},))
                result, output = self.validate([{**self.target, name: actual}], case=case)
                self.assertEqual(result, 1)
                self.assertIn(f"{name}: {diagnostic}", output)

    def test_legitimate_exact_and_provider_value_representations(self):
        expected = {**self.source, "test_decimal": Decimal("12.0000"), "test_double": 42.0}
        case = replace(validator.STANDARD_TYPES, expected_rows=(expected,))
        target = {
            **self.target,
            "test_decimal": 12,
            "test_double": 42,
            "test_float": Decimal("12.345"),
            "test_varbinary": bytearray(self.target["test_varbinary"]),
        }
        result, output = self.validate([target], case=case)
        self.assertEqual(result, 0)
        self.assertIn("Values: 22 passed, 0 failed", output)

        largest_exact_decimal = Decimal("9" * 38)
        columns = {**self.columns, "test_decimal": ("decimal", None, 38, 0, False)}
        wide_case = replace(case, columns=columns, expected_rows=(
            {**expected, "test_decimal": largest_exact_decimal},
        ))
        result, output = self.validate(
            [{**target, "test_decimal": largest_exact_decimal}], case=wide_case, columns=columns
        )
        self.assertEqual(result, 0)
        self.assertIn("Values: 22 passed, 0 failed", output)

    def test_null_values_respect_destination_nullability(self):
        source = {**self.source, "test_text": None}
        target = {**self.target, "test_text": None}
        case = replace(validator.STANDARD_TYPES, expected_rows=(source,))
        result, output = self.validate([target], case=case)
        self.assertEqual(result, 1)
        self.assertIn("test_text: NULL in non-nullable destination column", output)

        columns = {**self.columns, "test_text": ("nvarchar", -1, None, None, True)}
        nullable_case = replace(case, columns=columns)
        result, _ = self.validate([target], case=nullable_case, columns=columns)
        self.assertEqual(result, 0)

    def test_temporal_text_requires_a_fraction_after_the_separator(self):
        source = {**self.source, "test_datetime": datetime(2026, 11, 25, 12, 30, 45)}
        case = replace(validator.STANDARD_TYPES, expected_rows=(source,))
        whole_second = "2026-11-25T12:30:45"
        for text in (whole_second, whole_second + ".000000", whole_second + ".0000000"):
            with self.subTest(valid_text=text):
                result, _ = self.validate([{**self.target, "test_datetime": text}], case=case)
                self.assertEqual(result, 0)

        for text in (whole_second + ".", whole_second + ".00000000", "2026-02-30T12:30:45"):
            with self.subTest(malformed_text=text):
                result, output = self.validate([{**self.target, "test_datetime": text}], case=case)
                self.assertEqual(result, 1)
                self.assertIn("test_datetime: invalid temporal representation", output)

    def test_malformed_snapshot_shapes_fail_without_an_exception(self):
        result, output = self.validate([self.target], columns=[])
        self.assertEqual(result, 1)
        self.assertIn("columns must be a mapping", output)

        result, output = self.validate([self.target], columns={**self.columns, "test_decimal": ("decimal",)})
        self.assertEqual(result, 1)
        self.assertIn("test_decimal: invalid column metadata", output)

        result, output = self.validate([("private malformed row",)])
        self.assertEqual(result, 1)
        self.assertIn("SQL Server row 1: expected a mapping", output)
        self.assertNotIn("private malformed row", output)

    def test_value_diagnostics_omit_contents_and_row_ids(self):
        row_id = 8675309
        source = {**self.source, "id": row_id, "test_text": "private source sample"}
        target = {**self.target, "id": row_id, "test_text": "private destination sample"}
        case = replace(validator.STANDARD_TYPES, expected_rows=(source,))
        result, output = self.validate([target], case=case)
        self.assertEqual(result, 1)
        self.assertIn("test_text: text discrepancy or truncation", output)
        for value in (str(row_id), "private source sample", "private destination sample"):
            self.assertNotIn(value, output)

        columns = {**self.columns, "test_text": ("private metadata value", -1, None, None, False)}
        result, output = self.validate([self.target], columns=columns)
        self.assertEqual(result, 1)
        self.assertIn("test_text type: expected 'nvarchar'", output)
        self.assertNotIn("private metadata value", output)

    def test_alternate_case_uses_its_own_schema_rows_and_rules(self):
        columns = {
            "sequence": ("int", None, 10, 0, False),
            "recorded_at": ("datetime2", None, None, 6, False),
            "reading": ("real", None, 24, None, False),
        }
        expected = {
            "sequence": 7,
            "recorded_at": datetime(2026, 11, 25, 12, 30, 45, 123456),
            "reading": 1.0,
        }
        case = validator.ValidationCase(
            fixture="sample v1",
            columns=columns,
            expected_rows=(expected,),
            temporal_columns=frozenset({"recorded_at"}),
            float_relative_tolerances={"real": 0.001},
            row_id="sequence",
        )
        target = {**expected, "recorded_at": "2026-11-25T12:30:45.1234560", "reading": 1.0005}
        result, output = self.validate([target], case=case, columns=columns)
        self.assertEqual(result, 0)
        self.assertIn("Values: 3 passed, 0 failed", output)

        result, output = self.validate([{**target, "reading": 1.002}], case=case, columns=columns)
        self.assertEqual(result, 1)
        self.assertIn("SQL Server row 1 reading: floating-point discrepancy or overflow", output)

        with self.assertRaisesRegex(ValueError, "expected schema has no id row ID column"):
            replace(case, row_id="id")

    def test_sqlstate_is_sanitized(self):
        error = RuntimeError("28000", "server details and password")
        message = validator.safe_error("SQL Server destination", error)
        self.assertIn("SQLSTATE 28000", message)
        self.assertNotIn("password", message)
        invalid = validator.safe_error("SQL Server destination", RuntimeError("28000 secret"))
        self.assertNotIn("SQLSTATE", invalid)


if __name__ == "__main__":
    unittest.main()
