"""Offline Phase 2A fixture and validator checks with mocked database access."""

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from decimal import Decimal, FloatOperation, localcontext
from io import StringIO
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, PropertyMock, patch

from mysql.connector import DataError, OperationalError, ProgrammingError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import create_test_fixture as fixtures
import validate_migration as validator
from numeric_fixtures import NUMERIC_FIXTURES, mysql_insert_value, mysql_seed_parameter, parse_exact_text


INTEGERS = "numeric_integers_v1"
DECIMALS = "numeric_decimals_v1"
FLOATS = "numeric_floats_v1"


def catalog(fixture):
    return [
        (column.name, column.declaration, "NO", "PRI" if column.name == fixture.row_id else "", None, "")
        for column in fixture.columns
    ]


class NumericValidationTests(unittest.TestCase):
    def setUp(self):
        for module, name in ((fixtures, "connect_mysql"), (validator, "connect_mysql"),
                             (validator, "connect_sqlserver")):
            self.enterContext(patch.object(
                module, name, side_effect=AssertionError("Offline tests cannot open database connections.")
            ))

    def compare(self, name, rows=None, *, columns=None, source=None):
        case = validator.NUMERIC_CASES[name]
        columns = case.columns if columns is None else columns
        if rows is None:
            rows = [dict(row) for row in case.expected_rows]
        output = StringIO()
        with redirect_stdout(output):
            checks = validator.Checks()
            validator.compare_case(checks, case, columns, len(rows), rows, verified_source_rows=source)
            status = checks.finish()
        return status, output.getvalue()

    def test_versioned_integer_fixture_contains_every_requested_boundary(self):
        fixture = NUMERIC_FIXTURES[INTEGERS]
        rows = fixture.row_dicts(fixture.rows)
        self.assertEqual([row["id"] for row in rows], [10, 20, 30, 40, 50])
        for name, width in (("tinyint", 8), ("smallint", 16), ("mediumint", 24), ("int", 32), ("bigint", 64)):
            with self.subTest(name=name):
                signed = 1 << (width - 1)
                self.assertEqual([row[f"signed_{name}"] for row in rows], [-signed, -1, 0, 1, signed - 1])
                self.assertEqual(
                    [row[f"unsigned_{name}"] for row in rows],
                    [0, signed - 2, signed - 1, signed, (1 << width) - 1],
                )
        self.assertEqual(fixture.destination_columns["unsigned_bigint"], ("decimal", None, 20, 0, False))

    def test_matching_numeric_snapshots(self):
        for name in (INTEGERS, DECIMALS, FLOATS):
            with self.subTest(name=name):
                self.assertEqual(self.compare(name)[0], 0)
        case = validator.NUMERIC_CASES[INTEGERS]
        rows = [{**row, "unsigned_bigint": Decimal(row["unsigned_bigint"])} for row in case.expected_rows]
        self.assertEqual(self.compare(INTEGERS, rows)[0], 0)

    def test_exact_text_round_trips_under_low_decimal_precision(self):
        with localcontext() as context:
            context.prec = 3
            context.traps[FloatOperation] = True
            for value in (-(2**63), 2**64 - 1, Decimal("9" * 65),
                          Decimal("-" + "9" * 38), Decimal("0." + "0" * 29 + "1")):
                with self.subTest(kind=type(value)):
                    encoded = mysql_insert_value(value)
                    self.assertIs(type(encoded), str)
                    self.assertNotIn("e", encoded.lower())
                    decoded = parse_exact_text(encoded, decimal=type(value) is Decimal)
                    self.assertIs(type(decoded), type(value))
                    self.assertEqual(decoded, value)
                    self.assertEqual(parse_exact_text(encoded.encode("ascii"), decimal=type(value) is Decimal), value)
            self.assertEqual(self.compare(DECIMALS)[0], 0)
            self.assertEqual(self.compare(INTEGERS)[0], 0)

    def test_exact_reader_rejects_inexact_or_malformed_representations(self):
        for value in (True, 10.0, Decimal("1"), "1e2", "NaN", "Infinity", " 10", "１２", b"\xff", "9" * 81):
            for decimal in (False, True):
                with self.subTest(kind=type(value), decimal=decimal):
                    with self.assertRaisesRegex(ValueError, "Invalid exact numeric readback representation"):
                        parse_exact_text(value, decimal=decimal)
        with self.assertRaises(ValueError):
            parse_exact_text("1.0", decimal=False)

    def test_exact_comparison_rejects_approximate_values_without_coercion(self):
        case = validator.NUMERIC_CASES[INTEGERS]
        actual = [dict(row) for row in case.expected_rows]
        actual[0]["id"] = 10.0
        status, output = self.compare(INTEGERS, actual)
        self.assertEqual(status, 1)
        self.assertIn("non-integer row IDs", output)
        actual = [dict(row) for row in case.expected_rows]
        actual[0]["unsigned_bigint"] = 0.0
        status, output = self.compare(INTEGERS, actual)
        self.assertEqual(status, 1)
        self.assertIn("decimal representation mismatch", output)
        reference = [dict(row) for row in case.expected_rows]
        reference[0]["unsigned_bigint"] = 0.0
        status, output = self.compare(INTEGERS, source=reference)
        self.assertEqual(status, 1)
        self.assertIn("stored value mismatch", output)

    def test_matching_source_and_destination_discrepancies_are_rejected(self):
        case = validator.NUMERIC_CASES[INTEGERS]
        original = [dict(row) for row in case.expected_rows]
        corrupted = [dict(row) for row in original]
        corrupted[-1]["unsigned_bigint"] = 2**63 - 1
        scenarios = (
            ("corrupted value", corrupted, "stored value mismatch"),
            ("missing row", original[:-1], "Unexpected row count"),
            ("extra row", [*original, {**original[0], "id": 875923}], "Unexpected row count"),
            ("duplicate row", [*original[:-1], original[0]], "duplicate source row ID"),
            ("replaced ID", [*original[:-1], {**original[-1], "id": 875923}], "unexpected or duplicate source row ID"),
        )
        for scenario, rows, reason in scenarios:
            with self.subTest(scenario=scenario):
                status, output = self.compare(INTEGERS, rows, source=[dict(row) for row in rows])
                self.assertEqual(status, 1)
                self.assertIn("FAIL [source fixture]", output)
                self.assertIn(reason, output)
                self.assertNotIn("875923", output)
                self.assertNotIn(str(2**63 - 1), output)

    def test_verified_float_source_accepts_native_values_but_rejects_drift_within_target_tolerance(self):
        case = validator.NUMERIC_CASES[FLOATS]
        rows = [dict(row) for row in case.expected_rows]
        reference = [dict(row) for row in reversed(rows)]
        reference[-1]["single_value"] = -0.0
        self.assertEqual(self.compare(FLOATS, rows, source=reference)[0], 0)
        nearby = math.nextafter(rows[1]["double_value"], math.inf)
        rows[1]["double_value"] = nearby
        self.assertEqual(self.compare(FLOATS, rows)[0], 0)
        status, output = self.compare(FLOATS, rows, source=rows)
        self.assertEqual(status, 1)
        self.assertIn("FAIL [source fixture]", output)
        self.assertIn("stored value mismatch", output)

    def test_integer_overflow_and_wraparound_have_distinct_diagnostics(self):
        case = validator.NUMERIC_CASES[INTEGERS]
        columns = {**case.columns, "unsigned_bigint": ("bigint", None, 19, 0, False)}
        rows = [dict(row) for row in case.expected_rows]
        rows[3]["unsigned_bigint"] = -(2**63)
        rows[4]["unsigned_bigint"] = 2**63 - 1
        status, output = self.compare(INTEGERS, rows, columns=columns)
        self.assertEqual(status, 1)
        self.assertIn("integer wraparound consistent with SQL Server bigint overflow", output)
        self.assertIn("integer overflow for SQL Server bigint", output)
        self.assertNotIn(str(2**63), output)
        self.assertNotIn(str(2**64 - 1), output)

    def test_integer_wraparound_patterns_with_sufficient_destination_capacity(self):
        case = validator.NUMERIC_CASES[INTEGERS]
        examples = (
            (1, "signed_tinyint", 255, "8-bit unsigned conversion"),
            (4, "unsigned_tinyint", 127, "exact integer value mismatch"),
            (3, "unsigned_int", -(2**31), "32-bit signed conversion"),
            (4, "unsigned_bigint", Decimal("-1"), "64-bit signed conversion"),
            (0, "signed_bigint", 0, "32-bit signed or unsigned conversion"),
        )
        for position, column, wrapped, diagnostic in examples:
            with self.subTest(column=column):
                rows = [dict(row) for row in case.expected_rows]
                rows[position][column] = wrapped
                status, output = self.compare(INTEGERS, rows)
                self.assertEqual(status, 1)
                self.assertIn(diagnostic, output)
                self.assertNotIn("FAIL [schema]", output)
                if "conversion" in diagnostic:
                    self.assertIn("integer wraparound pattern consistent with", output)

    def test_decimal_precision_loss_and_scale_loss_are_distinct(self):
        case = validator.NUMERIC_CASES[DECIMALS]
        rows = [dict(row) for row in case.expected_rows]
        rows[0]["whole"] = Decimal("9" * 37 + "8")
        rows[0]["control"] = Decimal("123456789.123")
        rows[1]["control"] = Decimal("-123456789.123")
        rows[2]["control"] = Decimal("0")
        rows[3]["control"] = Decimal("0")
        columns = {**case.columns, "control": ("decimal", None, 15, 3, False)}
        with localcontext() as context:
            context.prec = 3
            context.traps[FloatOperation] = True
            status, output = self.compare(DECIMALS, rows, columns=columns)
        self.assertEqual(status, 1)
        self.assertIn("exact decimal value mismatch (possible rounding or precision loss)", output)
        self.assertIn("decimal scale loss", output)
        self.assertIn("control scale: expected 4, found 3", output)
        self.assertNotIn("123456789.123", output)
        self.assertNotIn("9" * 37, output)

    def test_rejection_probes_are_isolated_predicted_outcomes(self):
        probes = {name: fixture for name, fixture in NUMERIC_FIXTURES.items() if fixture.predicted_rejection}
        self.assertEqual(len(probes), 5)
        for name, fixture in probes.items():
            with self.subTest(name=name):
                self.assertEqual([column.name for column in fixture.columns], ["id", "probe_value"])
                rows = [{"id": row[0], "probe_value": 0} for row in fixture.rows]
                status, output = self.compare(name, rows)
                self.assertEqual(status, 1)
                self.assertIn(fixture.predicted_rejection, output)

    def check_float_mismatch(self, column, position, target, reason):
        case = validator.NUMERIC_CASES[FLOATS]
        rows = [dict(row) for row in case.expected_rows]
        rows[position][column] = target
        status, output = self.compare(FLOATS, rows)
        self.assertEqual(status, 1)
        self.assertIn(f"{column}: {reason}", output)
        return output

    def test_floating_overflow_with_finite_value(self):
        self.check_float_mismatch("single_value", 4, math.ldexp(1.0, 128), "floating-point overflow")

    def test_floating_underflow_to_zero(self):
        self.check_float_mismatch("double_value", 2, 0.0, "floating-point underflow to zero")

    def test_floating_unexpected_sign_change(self):
        self.check_float_mismatch("double_value", 4, -math.ldexp(1.0, 1023), "floating-point sign change")

    def test_floating_nonfinite_results(self):
        for value in (math.nan, math.inf, -math.inf):
            self.check_float_mismatch("single_value", 1, value, "non-finite floating-point value")

    def test_floating_out_of_tolerance(self):
        output = self.check_float_mismatch("double_value", 1, 12346.0, "floating-point discrepancy")
        self.assertIn("relative error", output)
        self.assertNotIn("12346.0", output)

    def test_floating_destination_reads_native_values_and_accepts_declared_tolerance(self):
        case = validator.NUMERIC_CASES[FLOATS]
        cursor = Mock()
        raw = [(str(row["id"]), row["single_value"], row["double_value"]) for row in case.expected_rows]
        row_id, single, double = raw[1]
        raw[1] = (row_id, single, math.nextafter(double, math.inf))
        cursor.fetchall.return_value = raw
        columns, _, rows = validator.read_numeric_destination(cursor, "[dbo].[reviewed]", case.columns, case)
        self.assertIn("CONVERT(varchar(80), [id]), [single_value], [double_value]", cursor.execute.call_args.args[0])
        self.assertEqual(self.compare(FLOATS, rows, columns=columns)[0], 0)

    def test_floating_source_zero_is_preserved(self):
        self.check_float_mismatch("single_value", 0, math.ldexp(1.0, -126), "floating-point zero changed")

    def test_numeric_rows_detect_missing_duplicate_and_unexpected_ids(self):
        case = validator.NUMERIC_CASES[INTEGERS]
        rows = list(case.expected_rows)
        scenarios = (
            (rows[1:], "Missing row IDs: 1."),
            (rows[:-1] + rows[:1], "duplicate, NULL, or non-integer row IDs"),
            (rows + [{**rows[0], "id": 897526}], "more rows than the numeric fixture"),
        )
        for altered, expected in scenarios:
            with self.subTest(diagnostic=expected):
                status, output = self.compare(INTEGERS, altered)
                self.assertEqual(status, 1)
                self.assertIn(expected, output)
                self.assertNotIn("897526", output)

    def mysql_connection(self, name, raw_rows, *, metadata=None, existing=True, owner=None,
                         trigger_state=(1, 0), options="", constraints=None, indexes=None, autocommit=0,
                         settings=("8.0.43", "STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION", 1),
                         create_error=None, diagnostics=0):
        fixture = NUMERIC_FIXTURES[name]
        scope = ("migration_test", "migration_agent@localhost")
        ownership = ("BASE TABLE", "InnoDB", fixture.comment if owner is None else owner)
        constraints = [("PRIMARY", "PRIMARY KEY")] if constraints is None else constraints
        indexes = [("PRIMARY", 0, 1, fixture.row_id, None, None, "YES")] if indexes is None else indexes
        rows = iter(raw_rows)
        cursor = Mock()
        present = existing
        answer = None

        def answer_query(statement, params=None):
            nonlocal present, answer
            statement = statement.strip()
            if statement.startswith("SELECT DATABASE()"):
                answer = scope
            elif statement == "SELECT @@SESSION.autocommit":
                answer = (autocommit,)
            elif statement == "SELECT VERSION(), @@SESSION.sql_mode, @@SESSION.sql_notes":
                answer = settings
            elif statement.startswith("SELECT TABLE_TYPE"):
                answer = None
                if present:
                    answer = (*ownership, options) if "CREATE_OPTIONS" in statement else ownership
            elif statement.startswith("SELECT COLUMN_NAME"):
                answer = catalog(fixture) if metadata is None else metadata
            elif statement.startswith("SELECT CONSTRAINT_NAME"):
                answer = constraints
            elif statement.startswith("SELECT INDEX_NAME"):
                answer = indexes
            elif "information_schema.TRIGGERS" in statement:
                answer = trigger_state
            elif statement.startswith(f"SELECT 1 FROM `{name}` LIMIT 0"):
                answer = []
            elif statement.startswith("CREATE TABLE"):
                if create_error is not None:
                    raise create_error
                present = True
            elif f"FROM `{name}` ORDER BY" in statement:
                answer = next(rows)
            else:
                raise AssertionError("Unexpected fixture query.")

        cursor.execute.side_effect = answer_query
        cursor.fetchall.side_effect = lambda: answer
        cursor.fetchone.side_effect = lambda: answer
        cursor.warning_count = diagnostics
        conn = Mock()
        conn.get_warnings = False
        conn.raise_on_warnings = False
        conn.cursor.return_value = cursor
        return conn, cursor

    def test_mysql_numeric_source_only_uses_case_metadata_and_read_only_queries(self):
        name = "numeric_decimal65_overflow_v1"
        conn, cursor = self.mysql_connection(name, [[("10", "9" * 65)]])
        with patch.object(validator, "connect_mysql", return_value=conn):
            rows = validator.read_numeric_source(NUMERIC_FIXTURES[name])
        self.assertEqual(rows, [{"id": 10, "probe_value": Decimal("9" * 65)}])
        conn.start_transaction.assert_called_once_with(readonly=True)
        conn.cursor.assert_called_once_with(prepared=True)
        conn.close.assert_called_once()
        cursor.close.assert_called_once()
        for call in cursor.execute.call_args_list:
            self.assertTrue(call.args[0].lstrip().startswith("SELECT"))
            self.assertNotIn("FOR UPDATE", call.args[0])
        self.assertIn("CAST(`probe_value` AS CHAR CHARACTER SET ascii)", cursor.execute.call_args.args[0])
        self.assertIn(f"FROM `{name}` ORDER BY `id` LIMIT 2", cursor.execute.call_args.args[0])

    def test_mysql_float_reader_keeps_float_columns_native(self):
        fixture = NUMERIC_FIXTURES[FLOATS]
        returned = [(str(row[0]), *row[1:]) for row in fixture.rows]
        conn, cursor = self.mysql_connection(FLOATS, [returned])
        with patch.object(validator, "connect_mysql", return_value=conn):
            self.assertEqual(validator.read_numeric_source(fixture), fixture.row_dicts(fixture.rows))
        query = cursor.execute.call_args.args[0]
        self.assertIn("CAST(`id` AS CHAR CHARACTER SET ascii), `single_value`, `double_value`", query)

    def test_numeric_source_schema_drift_stops_before_row_or_destination_reads(self):
        fixture = NUMERIC_FIXTURES[INTEGERS]
        columns = catalog(fixture)
        columns[2] = ("unsigned_tinyint", "tinyint", "NO", "", None, "")
        conn, cursor = self.mysql_connection(INTEGERS, [], metadata=columns)
        output = StringIO()
        with (
            patch.object(validator, "connect_mysql", return_value=conn),
            patch.object(validator, "read_destination") as destination,
            patch.object(sys, "argv", ["validate_migration.py", "--case", INTEGERS, "--table", "reviewed"]),
            redirect_stdout(output),
        ):
            self.assertEqual(validator.main(), 1)
        self.assertIn("Unexpected schema", output.getvalue())
        self.assertFalse(any(f"FROM `{INTEGERS}` ORDER BY" in call.args[0]
                             for call in cursor.execute.call_args_list))
        destination.assert_not_called()
        conn.close.assert_called_once()

    def test_numeric_source_row_drift_stops_before_destination_reads(self):
        name = "numeric_decimal65_overflow_v1"
        for actual, expected in (("8" * 65, "stored value mismatch"), (10.0, "Invalid exact numeric readback")):
            with self.subTest(diagnostic=expected):
                conn, cursor = self.mysql_connection(name, [[("10", actual)]])
                output = StringIO()
                with (
                    patch.object(validator, "connect_mysql", return_value=conn),
                    patch.object(validator, "read_destination") as destination,
                    patch.object(sys, "argv", ["validate_migration.py", "--case", name, "--table", "reviewed"]),
                    redirect_stdout(output),
                ):
                    self.assertEqual(validator.main(), 1)
                self.assertIn(expected, output.getvalue())
                self.assertNotIn(str(actual), output.getvalue())
                destination.assert_not_called()
                conn.close.assert_called_once()
                cursor.close.assert_called_once()

    def test_sql_server_catalog_and_exact_projection_are_case_specific(self):
        case = validator.NUMERIC_CASES[DECIMALS]
        cursor = Mock()
        cursor.fetchone.return_value = ("migration_test", "migration_agent")
        cursor.fetchall.side_effect = [
            [("id", "int", 4, 10, 0, False), ("control", "numeric", 9, 15, 4, False),
             ("whole", "decimal", 17, 38, 0, False), ("fractional", "decimal", 17, 38, 30, False)],
            [tuple(mysql_insert_value(value) for value in row.values()) for row in case.expected_rows],
        ]
        conn = Mock()
        conn.cursor.return_value = cursor
        with patch.object(validator, "connect_sqlserver", return_value=conn):
            columns, count, rows = validator.read_destination("dbo", "reviewed", case=case)
        self.assertEqual(columns, case.columns)
        self.assertEqual(count, 4)
        self.assertEqual(rows, case.expected_rows)
        for call in cursor.execute.call_args_list:
            self.assertTrue(call.args[0].lstrip().startswith("SELECT"))
        self.assertIn("TOP (5)", cursor.execute.call_args.args[0])
        self.assertIn("CONVERT(varchar(80), [whole])", cursor.execute.call_args.args[0])
        self.assertIn("FROM [dbo].[reviewed] ORDER BY [id]", cursor.execute.call_args.args[0])
        conn.close.assert_called_once()
        cursor.close.assert_called_once()

    def test_sql_server_reader_skips_approximate_column_for_exact_contract(self):
        case = validator.NUMERIC_CASES["numeric_int64_overflow_v1"]
        cursor = Mock()
        columns = {**case.columns, "probe_value": ("float", None, 53, 0, False)}
        cursor.fetchall.return_value = [("10",)]
        actual, count, rows = validator.read_numeric_destination(cursor, "[dbo].[reviewed]", columns, case)
        self.assertEqual(actual, columns)
        self.assertEqual(count, 1)
        self.assertEqual(rows, [{"id": 10}])
        self.assertNotIn("probe_value", cursor.execute.call_args.args[0])
        self.assertEqual(self.compare(case.numeric_fixture.table, rows, columns=columns)[0], 1)

    def test_sql_server_refuses_driver_float_for_exact_projection(self):
        case = validator.NUMERIC_CASES["numeric_int64_overflow_v1"]
        cursor = Mock()
        cursor.fetchall.return_value = [("10", 42.0)]
        with self.assertRaisesRegex(validator.ValidationError, "Invalid exact numeric readback"):
            validator.read_numeric_destination(cursor, "[dbo].[reviewed]", case.columns, case)

    def test_numeric_cli_source_only_describes_prediction_without_empirical_result(self):
        name = "numeric_int64_overflow_v1"
        conn, _ = self.mysql_connection(name, [[("10", str(2**63))]])
        output = StringIO()
        with (
            patch.object(validator, "connect_mysql", return_value=conn),
            patch.object(validator, "read_destination") as destination,
            patch.object(sys, "argv", ["validate_migration.py", "--case", name, "--source-only"]),
            redirect_stdout(output),
        ):
            self.assertEqual(validator.main(), 0)
        destination.assert_not_called()
        self.assertIn("Predicted rejection probe: integer overflow.", output.getvalue())
        self.assertIn("Empirical rejection requires a reviewed live trial.", output.getvalue())

    def test_numeric_cli_validates_selected_case_and_explicit_target(self):
        fixture = NUMERIC_FIXTURES[INTEGERS]
        case = validator.NUMERIC_CASES[INTEGERS]
        raw = [tuple(mysql_insert_value(value) for value in row) for row in fixture.rows]
        conn, _ = self.mysql_connection(INTEGERS, [raw])
        output = StringIO()
        destination = case.columns, len(case.expected_rows), case.expected_rows
        with (
            patch.object(validator, "connect_mysql", return_value=conn),
            patch.object(validator, "read_destination", return_value=destination) as reader,
            patch.object(sys, "argv", ["validate_migration.py", "--case", INTEGERS, "--table", "reviewed"]),
            redirect_stdout(output),
        ):
            self.assertEqual(validator.main(), 0)
        reader.assert_called_once_with("dbo", "reviewed", case=case)
        self.assertIn("Values: 55 passed, 0 failed", output.getvalue())

    def test_numeric_cli_requires_explicit_dbo_destination(self):
        for flags in ([], ["--schema", "other", "--table", "reviewed"]):
            with (
                patch.object(sys, "argv", ["validate_migration.py", "--case", INTEGERS, *flags]),
                redirect_stderr(StringIO()),
                self.assertRaises(SystemExit) as result,
            ):
                validator.main()
            self.assertEqual(result.exception.code, 2)
            validator.connect_mysql.assert_not_called()

    def test_atomic_statement_preserves_every_registered_definition_and_branch_type(self):
        for fixture in NUMERIC_FIXTURES.values():
            with self.subTest(fixture=fixture.table), localcontext() as context:
                context.prec = 2
                context.traps[FloatOperation] = True
                statement, params = fixtures.build_atomic_numeric_create(fixture)
                self.assertTrue(statement.startswith(f"CREATE TABLE `migration_test`.`{fixture.table}`"))
                declaration, source = statement.split("\nAS ", 1)
                columns = [f"`{column.name}` {column.declaration} NOT NULL" for column in fixture.columns]
                for earlier, later in zip(columns, columns[1:]):
                    self.assertLess(declaration.index(earlier), declaration.index(later))
                self.assertIn(f"PRIMARY KEY (`{fixture.row_id}`)", declaration)
                self.assertTrue(declaration.endswith(f"ENGINE=InnoDB COMMENT='{fixture.comment}'"))
                branches = source.split("\nUNION ALL\n")
                expected_casts = []
                for column in fixture.columns:
                    if column.declaration in {"float", "double"}:
                        sql_cast = column.declaration.upper()
                    elif column.declaration.startswith("decimal("):
                        sql_cast = column.declaration.upper()
                    else:
                        sql_cast = "DECIMAL(20,0)"
                    expected_casts.append(f"CAST(%s AS {sql_cast}) AS `{column.name}`")
                self.assertEqual(branches, ["SELECT " + ", ".join(expected_casts)] * len(fixture.rows))
                exact_values = (value for row in fixture.rows for value in row)
                for value, parameter in zip(exact_values, params, strict=True):
                    if type(value) is float:
                        self.assertIs(type(parameter), float)
                        self.assertEqual(parameter, value)
                    else:
                        self.assertIs(type(parameter), str)
                        self.assertNotIn("e", parameter.lower())
                        self.assertEqual(parse_exact_text(parameter, decimal=type(value) is Decimal), value)
                for forbidden in ("IF NOT EXISTS", "IGNORE", "REPLACE", "FROM", "INSERT", "DROP", "ALTER"):
                    self.assertNotIn(forbidden, statement)
        self.assertIn(str(2**64 - 1), fixtures.build_atomic_numeric_create(NUMERIC_FIXTURES[INTEGERS])[1])
        wide = NUMERIC_FIXTURES["numeric_decimal65_overflow_v1"]
        self.assertIn("9" * 65, fixtures.build_atomic_numeric_create(wide)[1])

    def test_seed_parameter_rejects_values_requiring_coercion(self):
        for declaration, value in (
            ("bigint unsigned", -1), ("bigint unsigned", 2**64), ("int", 1.0),
            ("decimal(15,4)", Decimal("1.00001")), ("decimal(38,0)", Decimal("9" * 39)),
            ("decimal(65,0)", float("inf")), ("double", math.nan),
        ):
            with self.subTest(declaration=declaration):
                with self.assertRaisesRegex(ValueError, "incompatible with its MySQL declaration"):
                    mysql_seed_parameter(declaration, value)

    def test_atomic_fixture_rejects_unregistered_or_substituted_definitions(self):
        fixture = NUMERIC_FIXTURES[INTEGERS]
        for unregistered in (replace(fixture, table="unregistered"), replace(fixture)):
            conn = Mock()
            with self.assertRaisesRegex(fixtures.FixtureError, "requires a registered numeric fixture"):
                fixtures.create_numeric_fixture(conn, unregistered)
            conn.cursor.assert_not_called()

    def test_numeric_fixture_captures_diagnostics_then_verifies_in_new_read_only_transaction(self):
        name = "numeric_decimal65_overflow_v1"
        value = "9" * 65
        conn, cursor = self.mysql_connection(name, [[("10", value)]], existing=False, trigger_state=(0, 0))
        calls = Mock()
        calls.attach_mock(cursor.execute, "query")
        calls.attach_mock(conn.start_transaction, "start")
        calls.attach_mock(conn.rollback, "end")
        calls.diagnostics.return_value = 0
        with patch.object(type(cursor), "warning_count", new_callable=PropertyMock, create=True) as warnings:
            warnings.side_effect = calls.diagnostics
            fixtures.create_numeric_fixture(conn, NUMERIC_FIXTURES[name])
        create_at = next(i for i, event in enumerate(calls.mock_calls)
                         if event[0] == "query" and event.args[0].startswith("CREATE TABLE"))
        statement, params = calls.mock_calls[create_at].args
        self.assertIn(f"CREATE TABLE `migration_test`.`{name}`", statement)
        self.assertIn("CAST(%s AS DECIMAL(65,0)) AS `probe_value`", statement)
        self.assertEqual(params, ("10", value))
        self.assertEqual([event[0] for event in calls.mock_calls[create_at + 1:create_at + 4]],
                         ["diagnostics", "start", "query"])
        conn.start_transaction.assert_called_once_with(readonly=True)
        self.assertEqual(calls.mock_calls[-1][0], "end")
        conn.commit.assert_not_called()
        cursor.executemany.assert_not_called()
        self.assertFalse(any("information_schema.TRIGGERS" in call.args[0] for call in cursor.execute.call_args_list))

    def test_failed_post_commit_readback_retains_new_fixture(self):
        name = "numeric_decimal65_overflow_v1"
        fixture = NUMERIC_FIXTURES[name]
        for rows, reason in (
            ([("10", "8" * 65)], "stored value mismatch"),
            ([], "Unexpected row count"),
            ([("20", "9" * 65)], "unexpected or duplicate source row ID"),
        ):
            with self.subTest(reason=reason):
                conn, cursor = self.mysql_connection(name, [rows], existing=False)
                with self.assertRaisesRegex(fixtures.FixtureError, "Post-commit verification failed.*" + reason):
                    fixtures.create_numeric_fixture(conn, fixture)
                conn.rollback.assert_called_once()
                conn.commit.assert_not_called()
                cursor.close.assert_called_once()
                self.assertEqual([call.args[0].split()[0] for call in cursor.execute.call_args_list
                                  if not call.args[0].lstrip().startswith("SELECT")], ["CREATE"])

    def test_failed_post_commit_definition_stops_before_stored_rows_and_retains_fixture(self):
        name = "numeric_int64_overflow_v1"
        fixture = NUMERIC_FIXTURES[name]
        incorrect = catalog(fixture)
        incorrect[1] = ("probe_value", "bigint", "NO", "", None, "")
        conn, cursor = self.mysql_connection(name, [], existing=False, metadata=incorrect)
        with self.assertRaisesRegex(fixtures.FixtureError, "Post-commit verification failed.*Unexpected schema"):
            fixtures.create_numeric_fixture(conn, fixture)
        self.assertFalse(any(f"FROM `{name}` ORDER BY" in call.args[0] for call in cursor.execute.call_args_list))
        self.assertEqual([call.args[0].split()[0] for call in cursor.execute.call_args_list
                          if not call.args[0].lstrip().startswith("SELECT")], ["CREATE"])
        conn.rollback.assert_called_once()

    def test_numeric_fixture_refuses_all_preexisting_objects_without_writes(self):
        name = "numeric_int64_overflow_v1"
        for owner in (None, "foreign"):
            with self.subTest(owner=owner):
                conn, cursor = self.mysql_connection(name, [], owner=owner)
                with self.assertRaisesRegex(fixtures.FixtureError, "Name collision"):
                    fixtures.create_numeric_fixture(conn, NUMERIC_FIXTURES[name])
                cursor.executemany.assert_not_called()
                conn.start_transaction.assert_not_called()
                self.assertTrue(all(call.args[0].lstrip().startswith("SELECT") for call in cursor.execute.call_args_list))

    def test_existing_insert_safety_check_refuses_unsafe_or_unverifiable_metadata(self):
        name = "numeric_int64_overflow_v1"
        fixture = NUMERIC_FIXTURES[name]
        cases = (
            ("trigger", {"trigger_state": (1, 1)}, "Unexpected or unreadable trigger metadata"),
            ("hidden triggers", {"trigger_state": (0, 0)}, "Cannot establish trigger metadata visibility"),
            ("unknown trigger metadata", {"trigger_state": (1, None)}, "Unexpected or unreadable trigger metadata"),
            ("foreign key", {"constraints": [("PRIMARY", "PRIMARY KEY"), ("fk", "FOREIGN KEY")]}, "constraints"),
            ("check", {"constraints": [("PRIMARY", "PRIMARY KEY"), ("ck", "CHECK")]}, "constraints"),
            ("unreadable constraints", {"constraints": []}, "constraints"),
            ("wrong key", {"indexes": [("PRIMARY", 0, 1, "probe_value", None, None, "YES")]}, "indexes"),
            ("secondary index", {"indexes": [
                ("PRIMARY", 0, 1, "id", None, None, "YES"),
                ("extra_idx", 1, 1, "probe_value", None, None, "YES"),
            ]}, "indexes"),
            ("unreadable indexes", {"indexes": []}, "indexes"),
            ("table options", {"options": "partitioned"}, "table definition or options"),
        )
        for label, metadata, diagnostic in cases:
            with self.subTest(label=label):
                conn, cursor = self.mysql_connection(name, [[]], **metadata)
                with self.assertRaisesRegex(fixtures.FixtureError, diagnostic):
                    fixtures.verify_numeric_schema(cursor, fixture)
                cursor.executemany.assert_not_called()
                for call in cursor.execute.call_args_list:
                    self.assertTrue(call.args[0].lstrip().startswith("SELECT"))
                conn.commit.assert_not_called()

    def test_atomic_create_refuses_unsafe_session_settings_before_writing(self):
        name = "numeric_int64_overflow_v1"
        cases = (
            ({"autocommit": 1}, "autocommit"),
            ({"settings": None}, "settings are unavailable"),
            ({"settings": ("8.0.20", "STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION", 1)}, "requires MySQL"),
            ({"settings": ("8.0.43", "STRICT_TRANS_TABLES", 1)}, "NO_ENGINE_SUBSTITUTION"),
            ({"settings": ("8.0.43", "NO_ENGINE_SUBSTITUTION", 1)}, "strict SQL mode"),
            ({"settings": ("8.0.43", "STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION", 0)}, "SQL notes"),
        )
        for settings, reason in cases:
            with self.subTest(reason=reason):
                conn, cursor = self.mysql_connection(name, [], existing=False, **settings)
                with self.assertRaisesRegex(fixtures.FixtureError, reason):
                    fixtures.create_numeric_fixture(conn, NUMERIC_FIXTURES[name])
                self.assertTrue(all(call.args[0].lstrip().startswith("SELECT") for call in cursor.execute.call_args_list))
        conn, cursor = self.mysql_connection(name, [], existing=False)
        conn.raise_on_warnings = True
        with self.assertRaisesRegex(fixtures.FixtureError, "direct capture"):
            fixtures.create_numeric_fixture(conn, NUMERIC_FIXTURES[name])
        self.assertTrue(all(call.args[0].lstrip().startswith("SELECT") for call in cursor.execute.call_args_list))

    def test_atomic_create_rejects_nonzero_or_unavailable_diagnostics_before_verification(self):
        name = "numeric_int64_overflow_v1"
        for count in (1, 5, None, -1, False, "0"):
            with self.subTest(count=count):
                conn, cursor = self.mysql_connection(name, [], existing=False, diagnostics=count)
                with self.assertRaisesRegex(fixtures.FixtureError, "acknowledged creation.*diagnostic"):
                    fixtures.create_numeric_fixture(conn, NUMERIC_FIXTURES[name])
                self.assertTrue(cursor.execute.call_args.args[0].startswith("CREATE TABLE"))
                conn.start_transaction.assert_not_called()
                conn.commit.assert_not_called()
        conn, cursor = self.mysql_connection(name, [], existing=False)
        with patch.object(type(cursor), "warning_count", new_callable=PropertyMock, create=True) as warnings:
            warnings.side_effect = RuntimeError("private diagnostic")
            with self.assertRaisesRegex(fixtures.FixtureError, "diagnostic count is unavailable") as error:
                fixtures.create_numeric_fixture(conn, NUMERIC_FIXTURES[name])
        self.assertNotIn("private diagnostic", str(error.exception))
        conn.start_transaction.assert_not_called()

    def test_atomic_create_distinguishes_collision_rejection_and_unknown_outcome(self):
        name = "numeric_int64_overflow_v1"
        scenarios = (
            (ProgrammingError("private diagnostic", errno=1050, sqlstate="42S01"), "Name collision"),
            (DataError("private diagnostic", errno=1264, sqlstate="22003"), "rejected atomic creation"),
            (OperationalError("private diagnostic", errno=2013, sqlstate="HY000"), "outcome unknown"),
            (TimeoutError("private diagnostic"), "outcome unknown"),
            (KeyboardInterrupt(), "outcome unknown"),
        )
        for failure, reason in scenarios:
            with self.subTest(reason=reason):
                conn, cursor = self.mysql_connection(name, [], existing=False, create_error=failure)
                with self.assertRaisesRegex(fixtures.FixtureError, reason) as error:
                    fixtures.create_numeric_fixture(conn, NUMERIC_FIXTURES[name])
                self.assertNotIn("private diagnostic", str(error.exception))
                self.assertEqual(sum(call.args[0].startswith("CREATE TABLE")
                                     for call in cursor.execute.call_args_list), 1)
                self.assertTrue(cursor.execute.call_args.args[0].startswith("CREATE TABLE"))
                conn.start_transaction.assert_not_called()
                conn.commit.assert_not_called()

    def test_unknown_outcome_survives_cursor_and_connection_close_errors(self):
        name = "numeric_int64_overflow_v1"
        conn, cursor = self.mysql_connection(name, [], existing=False, create_error=TimeoutError("private failure"))
        cursor.close.side_effect = RuntimeError("private cursor detail")
        conn.close.side_effect = RuntimeError("private connection detail")
        output = StringIO()
        with (
            patch.object(fixtures, "connect_mysql", return_value=conn),
            patch.object(sys, "argv", ["create_test_fixture.py", "--case", name]),
            redirect_stdout(output),
        ):
            self.assertEqual(fixtures.main(), 1)
        self.assertIn("Atomic creation outcome unknown", output.getvalue())
        self.assertNotIn("private", output.getvalue())
        cursor.close.assert_called_once()
        conn.close.assert_called_once()

    def test_existing_trigger_gate_uses_literal_escaped_schema_grant_and_checks_for_competitors(self):
        name = "numeric_int64_overflow_v1"
        conn, cursor = self.mysql_connection(name, [], trigger_state=(0, 0))
        with self.assertRaisesRegex(fixtures.FixtureError, "Cannot establish trigger metadata visibility"):
            fixtures.verify_numeric_triggers(cursor, NUMERIC_FIXTURES[name])
        query, params = cursor.execute.call_args.args
        for metadata in ("TABLE_PRIVILEGES", "SCHEMA_PRIVILEGES", "USER_PRIVILEGES", "TRIGGERS"):
            self.assertIn(f"information_schema.{metadata}", query)
        self.assertIn("CURRENT_USER()", query)
        self.assertIn("@@GLOBAL.partial_revokes = 0", query)
        self.assertIn("NOT EXISTS", query)
        self.assertIn("IF(@@GLOBAL.partial_revokes = 0, %s, %s)", query)
        self.assertIn("ESCAPE X'5C'", query)
        self.assertEqual(params, ("migration_test", name, r"migration\_test", "migration_test",
                                  r"migration\_test", "migration_test", "migration_test", name))
        self.assertTrue(all(call.args[0].lstrip().startswith("SELECT") for call in cursor.execute.call_args_list))

    def test_fixture_cli_redacts_metadata_query_errors_and_closes_connection(self):
        name = "numeric_int64_overflow_v1"
        conn, cursor = self.mysql_connection(name, [], existing=False)
        execute = cursor.execute.side_effect

        def denied_metadata(statement, params=None):
            if "information_schema.TABLE_CONSTRAINTS" in statement:
                raise RuntimeError("private connection details")
            execute(statement, params)

        cursor.execute.side_effect = denied_metadata
        output = StringIO()
        with (
            patch.object(fixtures, "connect_mysql", return_value=conn),
            patch.object(sys, "argv", ["create_test_fixture.py", "--case", name]),
            redirect_stdout(output),
        ):
            self.assertEqual(fixtures.main(), 1)
        self.assertIn("RuntimeError", output.getvalue())
        self.assertNotIn("private connection details", output.getvalue())
        cursor.executemany.assert_not_called()
        conn.rollback.assert_called_once()
        conn.close.assert_called_once()

    def test_default_fixture_command_selects_standard_types(self):
        conn = Mock()
        with (
            patch.object(fixtures, "connect_mysql", return_value=conn),
            patch.object(fixtures, "create_fixture", return_value=False) as standard,
            patch.object(fixtures, "create_numeric_fixture") as numeric,
            patch.object(sys, "argv", ["create_test_fixture.py"]),
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(fixtures.main(), 0)
        standard.assert_called_once_with(conn)
        numeric.assert_not_called()
        conn.close.assert_called_once()

    def test_standard_source_rejects_approximate_integer_readback(self):
        row = {name: value for name, _, value in fixtures.COLUMNS}
        row["test_tinyint"] = -128.0
        with self.assertRaisesRegex(fixtures.FixtureError, "Fixture value differs in test_tinyint"):
            fixtures.verify_rows([tuple(row.values())])


if __name__ == "__main__":
    unittest.main()
