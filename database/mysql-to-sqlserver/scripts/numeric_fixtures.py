"""Versioned Phase 2A source fixtures and candidate SQL Server contracts."""

from dataclasses import dataclass
from decimal import Decimal
import math
import re
import struct


ColumnMetadata = tuple[str, int | None, int | None, int | None, bool]
NumericValue = int | Decimal | float
INTEGER_RANGES = {
    "tinyint": (0, 255),
    "smallint": (-(2**15), 2**15 - 1),
    "int": (-(2**31), 2**31 - 1),
    "bigint": (-(2**63), 2**63 - 1),
}
FLOAT_MAX = {
    "real": float.fromhex("0x1.fffffep+127"),
    "float": float.fromhex("0x1.fffffffffffffp+1023"),
}
FLOAT_RELATIVE_TOLERANCES = {"real": 2**-24, "float": 2**-52}
EXACT_TEXT_WIDTH = 80


def sql_number(kind, precision, scale=0):
    return kind, None, precision, scale, False


@dataclass(frozen=True)
class NumericColumn:
    name: str
    declaration: str
    destination: ColumnMetadata


@dataclass(frozen=True)
class NumericFixture:
    table: str
    columns: tuple[NumericColumn, ...]
    rows: tuple[tuple[NumericValue, ...], ...]
    predicted_rejection: str | None = None
    row_id: str = "id"

    @property
    def comment(self):
        return f"mysql-to-sqlserver {self.table} fixture"

    @property
    def destination_columns(self):
        return {column.name: column.destination for column in self.columns}

    def row_dicts(self, rows):
        names = tuple(column.name for column in self.columns)
        return [dict(zip(names, row, strict=True)) for row in rows]


ID = NumericColumn("id", "int", sql_number("int", 10))
INTEGER_WIDTHS = (
    ("tinyint", 8, sql_number("smallint", 5), sql_number("tinyint", 3)),
    ("smallint", 16, sql_number("smallint", 5), sql_number("int", 10)),
    ("mediumint", 24, sql_number("int", 10), sql_number("int", 10)),
    ("int", 32, sql_number("int", 10), sql_number("bigint", 19)),
    ("bigint", 64, sql_number("bigint", 19), sql_number("decimal", 20)),
)
MYSQL_INTEGER_BITS = {name: bits for name, bits, _, _ in INTEGER_WIDTHS}


def integer_fixture():
    columns = [ID]
    values = [(10, 20, 30, 40, 50)]
    for name, bits, signed_target, unsigned_target in INTEGER_WIDTHS:
        sign_bit = 1 << (bits - 1)
        columns.extend((NumericColumn(f"signed_{name}", name, signed_target),
                        NumericColumn(f"unsigned_{name}", f"{name} unsigned", unsigned_target)))
        values.extend(((-sign_bit, -1, 0, 1, sign_bit - 1),
                       (0, sign_bit - 2, sign_bit - 1, sign_bit, (1 << bits) - 1)))
    return NumericFixture("numeric_integers_v1", tuple(columns), tuple(zip(*values, strict=True)))


DECIMALS = NumericFixture(
    "numeric_decimals_v1",
    (ID,
     NumericColumn("control", "decimal(15,4)", sql_number("decimal", 15, 4)),
     NumericColumn("whole", "decimal(38,0)", sql_number("decimal", 38)),
     NumericColumn("fractional", "decimal(38,30)", sql_number("decimal", 38, 30))),
    (
        (10, Decimal("123456789.1234"), Decimal("9" * 38), Decimal("99999999." + "9" * 30)),
        (20, Decimal("-123456789.1234"), Decimal("-" + "9" * 38), Decimal("-99999999." + "9" * 30)),
        (30, Decimal("0.0001"), Decimal("0"), Decimal("0." + "0" * 29 + "1")),
        (40, Decimal("-0.0001"), Decimal("-1"), Decimal("-0." + "0" * 29 + "1")),
    ),
)


def binary32(value):
    return struct.unpack("!f", struct.pack("!f", value))[0]


FLOATS = NumericFixture(
    "numeric_floats_v1",
    (ID,
     NumericColumn("single_value", "float", sql_number("real", 24)),
     NumericColumn("double_value", "double", sql_number("float", 53))),
    (
        (10, 0.0, 0.0),
        (20, binary32(12.345), 12345.678901234),
        (30, math.ldexp(1.0, -126), math.ldexp(1.0, -1022)),
        (40, -math.ldexp(1.0, -126), -math.ldexp(1.0, -1022)),
        (50, math.ldexp(1.0, 127), math.ldexp(1.0, 1023)),
        (60, -math.ldexp(1.0, 127), -math.ldexp(1.0, 1023)),
    ),
)


def rejection_probe(table, declaration, target, values, reason):
    return NumericFixture(
        table, (ID, NumericColumn("probe_value", declaration, target)),
        tuple((10 * index, value) for index, value in enumerate(values, 1)), reason,
    )


NUMERIC_FIXTURES = {fixture.table: fixture for fixture in (
    integer_fixture(), DECIMALS, FLOATS,
    rejection_probe("numeric_int32_overflow_v1", "int unsigned", sql_number("int", 10),
                    (2**31,), "integer overflow"),
    rejection_probe("numeric_int64_overflow_v1", "bigint unsigned", sql_number("bigint", 19),
                    (2**63,), "integer overflow"),
    rejection_probe("numeric_decimal39_overflow_v1", "decimal(39,0)", sql_number("decimal", 38),
                    (Decimal("1" + "0" * 38), Decimal("-1" + "0" * 38)), "decimal overflow"),
    rejection_probe("numeric_decimal65_overflow_v1", "decimal(65,0)", sql_number("decimal", 38),
                    (Decimal("9" * 65),), "decimal overflow"),
    rejection_probe("numeric_decimal_scale_loss_v1", "decimal(15,4)", sql_number("decimal", 15, 3),
                    (Decimal("1.0001"),), "decimal scale loss"),
)}


def mysql_insert_value(value):
    """Send exact inputs as plain base-ten text to the typed MySQL columns."""
    if type(value) is int:
        return str(value)
    if type(value) is Decimal:
        return format(value, "f")
    if type(value) is float:
        return value
    raise TypeError("Unsupported fixture value representation.")


def mysql_seed_parameter(declaration, value):
    """Return an explicit SELECT cast and its bound parameter for a registered value."""
    kind, _, modifier = declaration.partition(" ")
    if kind in MYSQL_INTEGER_BITS:
        bits = MYSQL_INTEGER_BITS[kind]
        if modifier == "unsigned":
            low, high = 0, (1 << bits) - 1
        else:
            sign_bit = 1 << (bits - 1)
            low, high = -sign_bit, sign_bit - 1
        if type(value) is int and low <= value <= high:
            return "DECIMAL(20,0)", mysql_insert_value(value)
    elif decimal := re.fullmatch(r"decimal\(([0-9]+),([0-9]+)\)", declaration):
        precision, scale = map(int, decimal.groups())
        if (type(value) is Decimal and value.is_finite()
                and value.copy_abs() < Decimal(f"1e{precision - scale}") and not requires_more_scale(value, scale)):
            return f"DECIMAL({precision},{scale})", mysql_insert_value(value)
    elif declaration in ("float", "double") and type(value) is float and math.isfinite(value):
        if declaration == "double" or (abs(value) <= FLOAT_MAX["real"] and binary32(value) == value):
            return declaration.upper(), value
    raise ValueError("Registered seed value is incompatible with its MySQL declaration.")


def parse_exact_text(value, *, decimal):
    """Parse an exact SQL projection without relying on a driver numeric conversion."""
    if value is None:
        return None
    pattern = r"-?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)" if decimal else r"-?[0-9]+"
    if type(value) in (bytes, bytearray):
        try:
            value = value.decode("ascii")
        except UnicodeDecodeError:
            raise ValueError("Invalid exact numeric readback representation.") from None
    if type(value) is not str or len(value) > EXACT_TEXT_WIDTH or not re.fullmatch(pattern, value):
        raise ValueError("Invalid exact numeric readback representation.")
    return Decimal(value) if decimal else int(value)


def wraparound_pattern(source, target, source_bits):
    if source_bits is None or type(source) is not int or source == target:
        return None
    if isinstance(target, Decimal) and requires_more_scale(target, 0):
        return None
    for width in reversed(MYSQL_INTEGER_BITS.values()):
        if width > source_bits:
            continue
        modulus = 1 << width
        unsigned = source % modulus
        signed = unsigned - modulus if unsigned >= modulus // 2 else unsigned
        if target == unsigned and unsigned != signed:
            return f"integer wraparound pattern consistent with {width}-bit unsigned conversion"
        if target == signed:
            signedness = "signed" if signed < 0 else "signed or unsigned"
            return f"integer wraparound pattern consistent with {width}-bit {signedness} conversion"
    return None


def integer_difference(source, target, kind, *, source_bits=None):
    if type(target) is not int:
        return "integer representation mismatch"
    lo, hi = INTEGER_RANGES[kind]
    if not lo <= source <= hi or not lo <= target <= hi:
        if type(source) is int:
            width = hi - lo + 1
            if source != target and (source - lo) % width + lo == target:
                return f"integer wraparound consistent with SQL Server {kind} overflow"
        return f"integer overflow for SQL Server {kind}"
    if type(source) is Decimal and requires_more_scale(source, 0):
        return "decimal scale loss for integer destination"
    if source != target:
        if pattern := wraparound_pattern(source, target, source_bits):
            return pattern
        if source and target and (source < 0) != (target < 0):
            return "integer sign change"
        return "exact integer value mismatch"
    return None


def requires_more_scale(value, scale):
    """Inspect digits directly so the active Decimal precision cannot affect the check."""
    _, digits, exponent = value.as_tuple()
    extra_places = -exponent - scale
    return extra_places > 0 and any(digits[-extra_places:])


def decimal_difference(source, target, precision, scale, *, source_bits=None):
    if type(target) not in (int, Decimal) or not Decimal(target).is_finite():
        return "decimal representation mismatch"
    if precision > 38:
        return "invalid SQL Server decimal precision"
    source_value, target = Decimal(source), Decimal(target)
    ceiling = Decimal(f"1e{precision - scale}")
    if source_value.copy_abs() >= ceiling or target.copy_abs() >= ceiling:
        return f"decimal overflow for SQL Server decimal({precision},{scale})"
    if requires_more_scale(source_value, scale) or requires_more_scale(target, scale):
        return f"decimal scale loss for SQL Server decimal({precision},{scale})"
    if source_value != target:
        if pattern := wraparound_pattern(source, target, source_bits):
            return pattern
        return "exact decimal value mismatch (possible rounding or precision loss)"
    return None


def floating_difference(source, target, kind, tolerance):
    if type(source) is not float or type(target) is not float:
        return "floating-point representation mismatch"
    if not math.isfinite(source) or not math.isfinite(target):
        return "non-finite floating-point value"
    if max(abs(source), abs(target)) > FLOAT_MAX[kind]:
        return f"floating-point overflow for SQL Server {kind}"
    if source and not target:
        return "floating-point underflow to zero"
    if not source and target:
        return "floating-point zero changed"
    if (source < 0) != (target < 0):
        return "floating-point sign change"
    if not math.isclose(source, target, rel_tol=tolerance, abs_tol=0.0):
        error = abs(source - target) / max(abs(source), abs(target))
        return f"floating-point discrepancy (relative error {error:.6g}, tolerance {tolerance:.6g})"
    return None
