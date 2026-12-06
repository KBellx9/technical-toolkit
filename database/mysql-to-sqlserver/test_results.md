# MySQL to SQL Server - Test Results

## Overview

This document records the testing and validation of the
custom MySQL-to-SSIS and MySQL-to-SQL Server XML data
type mapping files.

**Mapping Version:** 1.1

**Initial Test Date:** November 25, 2026

## Current authorized resources and regression environment

[AGENTS.md](AGENTS.md) authorizes the `migration_test` database in both
MySQL and SQL Server, the `migration_agent` account, and the
`agent-development` branch. The December 4, 2026 regression used
MySQL `migration_test.standard_types` and separate SQL Server targets in
`migration_test.dbo`. The baseline came from the interactive SSMS 21 Wizard.
The original baseline and both derived packages ran through registered
x64 ManagedDTS 160.
The runner used Connector/NET `26.7.0.0` and Microsoft OLE DB Driver 18
(`18.7.4.0`). The Python validator used ODBC Driver 17 for SQL Server.
[December 4 environment inventory](.agents/skills/migration-testing/references/environment.md)

## Historical testing environment - November 25, 2026

- Windows 10 (64-bit)
- MySQL Server 8.0.43
- MySQL Connector/NET 26.7
- Microsoft SQL Server 2022
- SQL Server Management Studio 21
- SSIS Import and Export Wizard bundled with SSMS 21
- Microsoft OLE DB Driver for SQL Server
- SQL Server Execute Package Utility 16.0.1000.6
- Windows PowerShell

## Initial Database Migration

Five tables from an existing MySQL database were
successfully imported into SQL Server.

Validation included:

- Inspection of destination column definitions using
  `sp_help`
- Preservation of fixed-length and variable-length
  character distinctions
- Preservation of decimal precision and scale
- Execution of multi-table joins and window functions

During decimal column conversion, Connector/NET exposed
the numeric type identifier `246` rather than the
conventional DECIMAL type name.

Adding this identifier to both XML mapping files
resolved the unrecognized destination type.

## Phase 1 - Standard Data Types

### Historical test configuration

The November 25 standard-types fixture used `ssis_mapping_test` in both
MySQL and SQL Server. Its name describes the historical setup.
The current authorized databases are listed above.

The source table, `standard_types`, contained 22 columns
representing common numeric, character, temporal, and
binary data types.

### Initial Mapping Results

Four columns initially returned unrecognized destination
data types.

| Source Column | MySQL Type | Reported Identifier |
| --- | --- | --- |
| test_text | TEXT | 752 |
| test_mediumtext | MEDIUMTEXT | 752 |
| test_longtext | LONGTEXT | 752 |
| test_varbinary | VARBINARY | 753 |

Both XML mapping files were updated to accommodate
these identifiers.

| Identifier | SSIS Type | SQL Server Type |
| --- | --- | --- |
| 752 | DT_NTEXT | NVARCHAR(MAX) |
| 753 | DT_BYTES | VARBINARY(n) |

Following these modifications, all 22 columns were
successfully mapped without manual column type adjustments.

### Destination Schema Validation

| MySQL Type | SQL Server Type | Result |
| --- | --- | --- |
| INT (test identifier) | INT | Pass |
| TINYINT | SMALLINT | Pass |
| SMALLINT | SMALLINT | Pass |
| MEDIUMINT | INT | Pass |
| INT | INT | Pass |
| BIGINT | BIGINT | Pass |
| FLOAT | REAL | Pass |
| DOUBLE | FLOAT(53) | Pass |
| DECIMAL(15,4) | DECIMAL(15,4) | Pass |
| CHAR(10) | NCHAR(10) | Pass |
| VARCHAR(100) | NVARCHAR(100) | Pass |
| TINYTEXT | NVARCHAR(MAX) | Pass |
| TEXT | NVARCHAR(MAX) | Pass |
| MEDIUMTEXT | NVARCHAR(MAX) | Pass |
| LONGTEXT | NVARCHAR(MAX) | Pass |
| DATE | DATE | Pass |
| DATETIME(6) | DATETIME2(6) | Pass |
| TIMESTAMP(6) | DATETIME2(6) | Pass |
| YEAR | SMALLINT | Pass |
| BINARY(4) | BINARY(4) | Pass |
| VARBINARY(100) | VARBINARY(100) | Pass |
| BLOB | VARBINARY(MAX) | Pass |

### Numeric Data Validation

| MySQL Type | Source Value | Destination Value | Result |
| --- | --- | --- | --- |
| TINYINT | -128 | -128 | Pass |
| SMALLINT | -32768 | -32768 | Pass |
| MEDIUMINT | -8388608 | -8388608 | Pass |
| INT | -2147483648 | -2147483648 | Pass |
| BIGINT | -9223372036854775808 | -9223372036854775808 | Pass |
| FLOAT | 12.345 | 12.345 | Pass |
| DOUBLE | 12345.678901234 | 12345.678901234 | Pass |
| DECIMAL(15,4) | 123456789.1234 | 123456789.1234 | Pass |

Floating-point values were verified at displayed precision.
Exact binary floating-point representation was not tested.

### Binary Data Validation

| MySQL Type | Source Value | Destination Value | Result |
| --- | --- | --- | --- |
| BINARY(4) | 0x01020304 | 0x01020304 | Pass |
| VARBINARY(100) | 0x0102030405 | 0x0102030405 | Pass |
| BLOB | 0x48656C6C6F | 0x48656C6C6F | Pass |

### Initial Temporal Data Validation

| MySQL Type | Source Value | Destination Value | Result |
| --- | --- | --- | --- |
| DATETIME(6) | 12:30:45.123456 | 12:30:45.123000 | Fail |
| TIMESTAMP(6) | 12:30:45.123456 | 12:30:45.123000 | Fail |

Although the destination columns were correctly defined
as DATETIME2(6), fractional-second precision was lost
during the transfer.

## Temporal Precision Investigation

### Component Isolation

Independent Connector/NET testing was performed through
Windows PowerShell using the MySQL data reader.

The `GetDateTime()` method successfully returned all six
fractional-second digits.

A second import was performed using the .NET Framework
Data Provider for SQL Server instead of the Microsoft
OLE DB Driver for SQL Server.

The same precision loss occurred.

| Test | Fractional Seconds | Result |
| --- | --- | --- |
| MySQL source database | .123456 | Pass |
| Direct Connector/NET retrieval | .123456 | Pass |
| SSIS with OLE DB destination | .123000 | Fail |
| SSIS with .NET destination | .123000 | Fail |

These results isolated the issue to the SSIS transfer
process in the tested configuration.

### Root Cause

Inspection of the generated SSIS package revealed that
the wizard assigned DT_DBTIMESTAMP to the internal
temporal data flow columns.

| SSIS Type | Maximum Fractional-Second Digits |
| --- | --- |
| DT_DBTIMESTAMP | 3 |
| DT_DBTIMESTAMP2 | 7 |

The lower-precision internal representation resulted in
the loss of microsecond precision before the values were
stored in the destination columns.

### Package-Level Correction

A copy of the generated SSIS package was modified to
replace the affected temporal metadata.

Original XML attribute:

`dataType="dbTimeStamp"`

Corrected XML attributes:

`dataType="dbTimeStamp2" scale="6"`

The corresponding source, data flow, and destination
metadata references were updated consistently.

The modified package was executed through Windows
PowerShell using `DTExec.exe`.

Execution returned:

`DTSER_SUCCESS (0)`

### Corrected Temporal Data Validation

| MySQL Type | Source Value | Destination Value | Result |
| --- | --- | --- | --- |
| DATETIME(6) | 12:30:45.123456 | 12:30:45.123456 | Pass |
| TIMESTAMP(6) | 12:30:45.123456 | 12:30:45.123456 | Pass |

The package-level correction successfully preserved
all six fractional-second digits.

### Conclusion

The custom XML mapping files correctly define the
destination temporal data types but do not independently
prevent the wizard from assigning a lower-precision
internal data flow type.

A separate package-level correction is required in the
tested configuration.

Automation of this correction through a reusable
PowerShell script was planned. The December 4 runner executes reviewed
packages. Automated generation of the correction remains unverified.

## Coverage status

The historical temporal correction verified six fractional digits for the
sample values. The [December 4 UTC 001 run](#utc-001-execution---december-4-2026)
additionally verified the expected UTC `TIMESTAMP` value for one fixture row.

| Test Category | Status |
| --- | --- |
| Initial five-table migration | Pass |
| Standard destination data type mappings | 22/22 Pass |
| Minimum signed integer values | Pass |
| Decimal sample precision and scale | Pass |
| Floating-point sample values | Pass |
| Fixed-length and variable-length character definitions | Pass |
| Binary sample values | Pass |
| Temporal destination column definitions | Pass |
| Unmodified temporal data transfer | Fail |
| Corrected temporal data transfer | Pass |
| Comprehensive text and Unicode validation | Pending |
| NULL value testing | Pending |
| Unsigned integer testing | Pending |
| Specialized data type testing | Pending |
| Maximum-length value testing | Pending |
| Automated temporal precision correction | Pending |
| Schema object migration | Pending |
| Additional SSIS version compatibility | Pending |

## Planned Testing

### Phase 2 - Unsigned Integers

- TINYINT UNSIGNED
- SMALLINT UNSIGNED
- MEDIUMINT UNSIGNED
- INT UNSIGNED
- BIGINT UNSIGNED
- Maximum values and overflow prevention

### Phase 3 - Specialized Data Types

- BIT and BOOLEAN
- ENUM and SET
- JSON
- TIME and extended duration values
- Spatial data types

### Phase 4 - Boundary Conditions

- NULL values
- Minimum and maximum numeric values
- High-precision decimal values
- Unicode and supplementary characters
- Maximum-length character and binary values
- Temporal range and time zone behavior

### Phase 5 - Schema Migration

- Primary keys
- Foreign keys
- Indexes
- Default values
- Auto-increment and identity properties
- Check constraints

### Phase 6 - Compatibility Testing

- Additional Import and Export Wizard versions
- Additional Connector/NET versions
- Automated SSIS package correction

## Baseline 001 - December 4, 2026

The original `standard_types_baseline_001.dtsx` package ran once through
registered x64 ManagedDTS 160 using in-memory credential injection.
The runner verified the destination was absent before execution.
SSIS returned `Success` with zero error events, and the runner exited
with code `0`. The package SHA-256 matched the reviewed baseline before
and after execution.

The validator checked the MySQL `migration_test.standard_types` fixture
and SQL Server `migration_test.dbo.standard_types_baseline_001`.
There was one destination row with ID `1`. All 111 schema checks,
all 5 row checks, and 20 of 22 value checks passed. The validator
exited with code `1` for the two temporal discrepancies below.

| Column | MySQL fixture value | SQL Server value |
| --- | --- | --- |
| `test_datetime` | `2026-11-25 12:30:45.123456` | `2026-11-25 12:30:45.123000` |
| `test_timestamp` | `2026-11-25 12:30:45.123456` (UTC) | `2026-11-25 07:30:45.123000` |

Both destination columns were `datetime2(6)`, and both values lost
microseconds. The five-hour `TIMESTAMP` difference is consistent with
the previously observed MySQL default-session wall time. SQL Server
`datetime2` carries no time-zone offset. The destination was left in
place for inspection.

## Precision 001 - Package preparation

`standard_types_precision_001.dtsx` was derived from the reviewed
Baseline 001 package. It has a new package ID
`{EE78A36D-87E9-4EE3-BAAD-FB18A1C6E86F}` and original SHA-256
`CA19A44527FE8540C77F7F42241B1FBCD6E23EDBDE96B1002C8A04A2BE6FAF74`.
The preparation SQL task and the OLE DB destination `OpenRowset`
both target `[dbo].[standard_types_precision_001]`. The destination
component name and its internal references were renamed together.

For **each** of `test_datetime` and `test_timestamp`:

| Metadata location | XML change |
| --- | --- |
| ADO.NET source regular output, external metadata, and error output | Changed `dataType="dbTimeStamp"` to `dataType="dbTimeStamp2"` and added `scale="6"` at all three locations. |
| OLE DB destination input | Changed `cachedDataType="dbTimeStamp"` to `cachedDataType="dbTimeStamp2"` and added `cachedScale="6"`. |
| OLE DB destination external metadata | Changed `dataType="dbTimeStamp"` to `dataType="dbTimeStamp2"` and retained its existing `scale="6"`. |

An offline comparison verified all ten metadata changes, the unchanged
source query, connection managers, package protection, and baseline hash.
The SQL declarations remain `datetime2(6)` and `test_date` keeps its
baseline metadata. Registered x64 ManagedDTS 160 loaded the copy
without execution. No database objects were changed.

The pre-execution expectation was `12:30:45.123456` for `DATETIME` and
`07:30:45.123456` for `TIMESTAMP` if the baseline session offset repeated.
The execution record below confirms both values for the fixture and records
the remaining UTC discrepancy. At preparation time the runner accepted
Baseline 001 only. The [current allowlist](#publication-package-hashes)
includes the Precision 001 publication copy.

### Precision 001 execution - December 4, 2026

The MySQL fixture schema and its single row passed verification. The
registered x64 ManagedDTS 160 runner authenticated both connection
managers using in-memory credentials and verified that
`migration_test.dbo.standard_types_precision_001` was absent. The
precision package ran once. SSIS returned `Success` with zero error
events, and the runner exited with code `0`.

| Column | MySQL fixture | Baseline 001 | Precision 001 |
| --- | --- | --- | --- |
| `test_datetime` | `2026-11-25 12:30:45.123456` | `2026-11-25 12:30:45.123000` | `2026-11-25 12:30:45.123456` |
| `test_timestamp` | `2026-11-25 12:30:45.123456` (UTC) | `2026-11-25 07:30:45.123000` | `2026-11-25 07:30:45.123456` |

Both destination columns preserved all six fractional-second digits.
The validator passed all 111 schema checks, all five row checks, and
21 of 22 value checks. It returned code `1` for the existing five-hour
`TIMESTAMP` displacement against UTC. Baseline 001 passed 20 of 22
value checks. The precision run introduced no additional discrepancies
within this fixture.

Both package SHA-256 hashes matched their reviewed values before and
after execution. The baseline destination was left in place, and the
`TIMESTAMP` time-zone behavior was left unresolved.

## UTC 001 - Package preparation

`standard_types_utc_001.dtsx` was derived from Precision 001 and targets
`migration_test.dbo.standard_types_utc_001`. Its original reviewed SHA-256 was
`C0081742C9BEBD88ADD3BB1EE412D86DF9B9F2C7B201A32041F103F230DF2D40`.
The [current allowlist](#publication-package-hashes) binds the UTC 001
publication copy to the same destination using its publication hash.

The source query explicitly lists all 22 columns in the original
order with the original names. The only transformed projection is:

```sql
TIMESTAMPADD(
    MICROSECOND,
    CAST(UNIX_TIMESTAMP(test_timestamp) * 1000000 AS SIGNED),
    CAST('1970-01-01 00:00:00.000000' AS DATETIME(6))
) AS test_timestamp
```

Connector/NET 26.7 returned this expression as `DATETIME` at scale 6,
with the fixture value `2026-11-25 12:30:45.123456` UTC. The copy retains
all ten Precision 001 `DT_DBTIMESTAMP2` scale-6 entries. Reversing the
query, destination and package identity edits reproduces Precision 001
byte-for-byte. The end-to-end result for the original UTC 001 package
is recorded below.

### UTC 001 execution - December 4, 2026

The MySQL fixture schema and its single row passed verification.
The registered x64 ManagedDTS 160 runner authenticated both connection
managers using in-memory credentials and verified that
`migration_test.dbo.standard_types_utc_001` was absent. The package
ran once. SSIS returned `Success` with zero error events, and the
runner exited with code `0`.

| SQL Server value for row 1 | Baseline 001 | Precision 001 | UTC 001 |
| --- | --- | --- | --- |
| `test_datetime` | `2026-11-25 12:30:45.123000` | `2026-11-25 12:30:45.123456` | `2026-11-25 12:30:45.123456` |
| `test_timestamp` | `2026-11-25 07:30:45.123000` | `2026-11-25 07:30:45.123456` | `2026-11-25 12:30:45.123456` |

The UTC query projection preserved the source `TIMESTAMP` value in UTC
with all six fractional-second digits. SQL Server stores the result
as `datetime2(6)` without a time-zone offset. `DATETIME` and all other
fixture values matched. The validator exited with code `0`, passing
111 schema checks, five row checks, and all 22 value checks, compared
with 20 of 22 for Baseline 001 and 21 of 22 for Precision 001.

All three package SHA-256 hashes matched their reviewed values before
and after execution. Both prior destinations remained in place, and the
runner did not retry the migration.

## Phase 1A offline validation

Phase 1A introduced a reusable `ValidationCase` and in-memory snapshot
comparison. The standard case derives its expected row from the original
`standard_types` v1 fixture definition. The live CLI still compares
against verified MySQL values. A second synthetic case uses its own
schema, row key, temporal column, and floating-point tolerance. The offline
suite guards both live validator connection functions and uses mocks
for the CLI and source-reader checks.

| Offline snapshot or check | Expected and observed result |
| --- | --- |
| UTC 001 values | 111 schema, five row, and 22 value checks passed. |
| Baseline 001 values | 20 of 22 value checks passed. The two failures identified microsecond loss and the shifted `TIMESTAMP`. |
| Precision 001 values | 21 of 22 value checks passed. The sole failure identified the shifted `TIMESTAMP` even with all six fractional digits present. |
| Seeded discrepancies | Missing, extra, and duplicate row IDs, missing columns and snapshot values, incorrect precision or scale, and text or binary truncation produced the expected failures. |
| Alternate case and standard CLI | The alternate row key and comparison rules were applied. The standard command still selected the requested target and passed all value checks for the mocked matching destination. |

The following ledger records the offline suite invocations. Each row counts one
testing iteration, including the launcher failure.

| Operation | Attempt | Retry | Iteration | Hypothesis | Expected outcome | Observed outcome | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Original offline suite via `py -3` | 1 | 0 | 1 | The launcher can locate Python in the current session. | Run nine existing tests. | The launcher reported `No installed Python found!`. | No test ran. Locate the executable without changing installation or registration. |
| Original offline suite via the discovered executable | 2 | 1 | 2 | The installed interpreter can run the suite directly. | Nine tests pass. | Nine tests passed with Python 3.13.5. | Baseline confirmed. |
| Expanded offline suite via the discovered executable | 1 | 0 | 3 | The reusable case preserves the standard checks and catches each seeded mismatch. | All 16 tests pass, including the recorded failure controls. | All 16 tests passed. | Phase 1A complete. |

Reproduce from the project directory with
`py -3 -B -m unittest discover -s tests -v`. This session used
`& 'C:\Program Files\Python313\python.exe' -B -m unittest discover -s tests -v`
after finding the installed interpreter. The snapshot results verify the
validator only. The state of the live fixture and fresh SSIS package results
remain for [Phase 1B](ROADMAP.md#phase-1b).

## Phase 1A snapshot validation hardening

The Phase 1A review identified malformed snapshots that could pass value
comparison and diagnostics that exposed row data. The regression run against
the original comparator reproduced false passes for undeclared fields,
non-integer row counts, type-coerced metadata and numeric values, NULLs in
non-nullable columns, and a bare temporal fractional separator. Malformed
decimal precision also raised an exception. The diagnostic checks detected
raw row IDs and cell values in the original output.

The corrected comparator checks the supplied row shape, count, metadata
types, SQL value representations, nullability, and ISO temporal syntax.
Diagnostics use row positions, expected column names, counts, and failure
reasons. The regression suite verifies that row IDs, raw values, undeclared
field names, and unexpected type text stay out of diagnostics. Positive
controls cover nullable NULLs, equivalent fractional forms, exact decimal
and integer representations, approximate numeric comparisons, and
byte-for-byte comparison across supported binary representations. A
38-digit decimal snapshot comparison passed offline with exact arithmetic.
The original UTC case still passes all 138 checks and the recorded Baseline
and Precision snapshots still fail two and one value checks, respectively.

| Operation | Attempt | Retry | Iteration | Hypothesis | Expected outcome | Observed outcome | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- |
| New regressions against the original comparator | 1 | 0 | 1 | The reviewed malformed inputs can pass and mismatch output exposes row data. | The new regressions distinguish the faulty behavior; the original controls pass. | 23 tests ran, with 13 failed subtests or assertions and one malformed-metadata exception. The original controls passed. | False passes and unsafe diagnostics reproduced. |
| Expanded suite against the corrected comparator | 1 | 0 | 2 | Structural and value checks reject the malformed inputs and preserve valid cases. | All 25 tests pass. | An indentation error in the validator prevented test collection. | Corrected the indentation at the reported line. |
| Expanded suite after the indentation correction | 2 | 1 | 3 | The corrected validator imports and runs the expanded suite. | All 25 tests pass. | All 25 tests passed, including the malformed-input, redaction, and valid-representation controls. | Hardening verified offline. |

The reproduction command above was run directly with Python 3.13.5.
This work used synthetic snapshots and mocked connections. The historical
execution records and Phase 1B live verification status remain unchanged.

## References

- [Integration Services Data Types](https://learn.microsoft.com/en-us/sql/integration-services/data-flow/integration-services-data-types)
- [DTExec Utility](https://learn.microsoft.com/en-us/sql/integration-services/packages/dtexec-utility)
- [MySQL Connector/NET Documentation](https://dev.mysql.com/doc/connector-net/en/)

## Publication package hashes

The execution records above refer to the original package bytes. For public
publication, the `DTS:CreatorName` and `DTS:CreatorComputerName` values in
each reviewed package were cleared. Reinstating those two values reproduced
the original bytes exactly. No functional metadata changed, and none of the
publication copies was executed. The current
[runner allowlist](scripts/BaselineMigrationRunner.cs) pins each
publication filename and SHA-256 to its exact SQL Server destination.

| Package | SQL Server destination | Publication SHA-256 |
| --- | --- | --- |
| `standard_types_baseline_001.dtsx` | `migration_test.dbo.standard_types_baseline_001` | `BDA8147A895BBB94976969DE4F6072B462C69545F455E269199A79C24CF61A7C` |
| `standard_types_precision_001.dtsx` | `migration_test.dbo.standard_types_precision_001` | `BD4BEEE5DF97E2B97CAE716D921BFDEF5FBE7BCCE7F86DD232F13C7782996234` |
| `standard_types_utc_001.dtsx` | `migration_test.dbo.standard_types_utc_001` | `89EB630C7974010C835BA1373696B0DC1657791115E9CB7EAC89F9C76B00E0E6` |

## Phase 1B live baseline reproduction

Phase 1B completed on December 6, 2026 for the unchanged
`migration_test.standard_types` v1 fixture. It contains one row (`id=1`)
and 22 columns, including `DATETIME(6)` and `TIMESTAMP(6)` controls with
six fractional digits. The directly observed source-session result is
from Session 002.

### Environment and fixture controls

The source was MySQL `8.0.43` and the destination was SQL Server
`16.0.1220.3`. Package generation used the interactive SSMS 21 Wizard
`17.0.817.0`, Connector/NET `26.7.0.0`, and OLE DB Driver 18
(`18.7.4.0`). Execution used registered x64 ManagedDTS `16.0.0.0`.
The Python validator used ODBC Driver 17. Both installed 31-entry
mapping files matched the parsed repository XML after whitespace
normalization, and their installed hashes remained unchanged throughout
the phase. [Environment inventory](.agents/skills/migration-testing/references/environment.md)

The fixture's `DATETIME` wall time and stored UTC `TIMESTAMP` were both
`2026-11-25 12:30:45.123456`. The Python source control reported
`SYSTEM`, `Eastern Standard Time`, and the session-rendered
`TIMESTAMP` of `2026-11-25 07:30:45.123456`.

The runner's Python launcher depends on the Python 3.13 registration in
the Windows account that holds the existing Credential Manager entries.
In the command sandbox's separate Windows account, the same launcher
could not find that per-user registration and `py.exe -3` exited `112`.
The redirected launcher resolved Python 3.13.5 under the usual Windows
account. The launcher code remained unchanged.

### Completed live trials

Each case used one explicitly approved launch of its reviewed original
bytes into an absent SQL Server target. The runner verified the package
hash before and after execution. All three executions returned SSIS
`Success`, zero error events, and runner exit `0`. All three targets
were retained. All approved launches were consumed.

| Case | Exact SQL Server destination | Schema checks | Row checks | Original value checks against MySQL | Validation |
| --- | --- | --- | --- | --- | --- |
| Baseline 002 | `migration_test.dbo.standard_types_baseline_002` | 111/111 | 5/5 | 20/22 | Exit `1` for the expected temporal mismatches. |
| UTC 002 | `migration_test.dbo.standard_types_utc_002` | 111/111 | 5/5 | 22/22 | Exit `0`. |
| Session 002 | `migration_test.dbo.standard_types_session_002` | 111/111 | 5/5 | 20/22 | Diagnostic exit `0`. The original columns reproduced both expected baseline mismatches. |

| SQL Server value for row 1 | Baseline 002 | UTC 002 | Session 002 |
| --- | --- | --- | --- |
| `test_datetime` | `2026-11-25 12:30:45.123000` | `2026-11-25 12:30:45.123456` | `2026-11-25 12:30:45.123000` |
| `test_timestamp` | `2026-11-25 07:30:45.123000` | `2026-11-25 12:30:45.123456` | `2026-11-25 07:30:45.123000` |

Baseline 002 used the Wizard's `DT_DBTIMESTAMP` data flow and declared
both destination columns as `datetime2(6)`. Both values lost 456
microseconds. The landed `TIMESTAMP` clock time was five hours behind
the source UTC clock. UTC 002 changed the ten affected metadata entries
to `DT_DBTIMESTAMP2` at scale 6 and projected the stored `TIMESTAMP`
epoch to UTC. It preserved `DATETIME` wall time and reproduced the
[UTC 001 result](#utc-001-execution---december-4-2026).
[Precision 001](#precision-001-execution---december-4-2026) remains the
historical precision-only control.

### Session 002 execution and Phase 1B closeout

The [diagnostic source query](scripts/inspect_source_session.sql) leaves
the original 22 projections unchanged and writes same-query session
evidence into one `nvarchar(256) NOT NULL` JSON field. Read-only
validation verified the captured connection ID and the one fixture row.
All 22 original column definitions, their order, and all 22 landed
values matched Baseline 002 exactly.

| Data-flow capture | Observed |
| --- | --- |
| MySQL connection ID | `189` |
| Session time zone | `SYSTEM` |
| System time zone | `Eastern Standard Time` |
| Effective fixture offset | `-18000` seconds |

This direct capture from a comparable run verifies the five-hour
fixture offset. The exact setting on the earlier Baseline 002
connection remains unrecorded. The initial Session 002 preflight returned
a MySQL connection-manager error (`MySqlException`, HRESULT
`0x80004005`, exit `5`). The isolated login checks, subsequent
preflight, and approved execution passed. The cause remains unverified.

Phase 1B is complete for this one-row fixture, two scale-6 temporal
controls, and the recorded tool stack. Other fixture values, session
settings, and runtime combinations require their own evidence.
[Phase 2 numeric fixture design](ROADMAP.md#phase-2) is next.

### Phase 1B publication package hashes

The execution SHA-256 identifies the original bytes used for each live
trial. Those packages and the full working execution record are
retained locally under Git ignore rules. The publication copies clear
`DTS:CreatorName` and `DTS:CreatorComputerName`. Restoring those two
fields reproduced each execution artifact byte-for-byte. No publication
copy was executed.

| Case | Local execution package | Execution SHA-256 |
| --- | --- | --- |
| Baseline 002 | `standard_types_baseline_002_driver18.dtsx` | `FFAF8B553592C2BA89516E3CEE91DFDA72B447F4A3BB24E0A657CEFF8ECB7B50` |
| UTC 002 | `standard_types_utc_002.dtsx` | `ED84F11007A9C6328D7748BFC62DD728A629B93C5C89B8025C8B1D9CA72E687C` |
| Session 002 | `standard_types_session_002.dtsx` | `A9CBA5175C210D3096A2F2943313637F689EBDF8F56F7B6819816418DA1F9DEE` |

| Publication package | Exact bound SQL Server destination | Publication SHA-256 |
| --- | --- | --- |
| [standard_types_baseline_002_driver18_publication.dtsx](standard_types_baseline_002_driver18_publication.dtsx) | `migration_test.dbo.standard_types_baseline_002` | `E7C735D651CB63D220B4A43A425F7C1C49323EE97CA71C5F4927FED1D12FFD7F` |
| [standard_types_utc_002_publication.dtsx](standard_types_utc_002_publication.dtsx) | `migration_test.dbo.standard_types_utc_002` | `03053E44450F5F514C81A80F8C2A6710E47AC354B6C6D3B03E48588555C52A5A` |
| [standard_types_session_002_publication.dtsx](standard_types_session_002_publication.dtsx) | `migration_test.dbo.standard_types_session_002` | `534D6C290717AC5E7365AE796A46ADF631A21ABEC7CE67A67CF0D7EF44A46B4C` |

The runner binds these publication filenames and hashes to the retained
targets, and Git preserves their exact bytes. The targets contain the
original execution results. Any replay requires a fresh destination, a
new reviewed package binding, and explicit launch approval.

Publication preparation verified all six historical and Phase 1B
publication bindings against the saved package hashes and XML targets.
The x64 runner compiled offline and all 25 validator regression tests
passed with Python 3.13.5. No package preflight or execution was launched
for publication verification.
