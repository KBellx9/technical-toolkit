# MySQL to SQL Server - Custom SSIS Data Type Mappings

## Overview

Custom XML data type mapping files that facilitate the
transfer of MySQL tables into Microsoft SQL Server using
the SQL Server Import and Export Wizard.

## Background

Two issues were initially encountered when attempting to
import MySQL tables into SQL Server:

- The MySQL ODBC driver returned inconsistent and
  corrupted data type metadata
- The SQL Server Import and Export Wizard lacked native
  MySQL data type mapping files

The ODBC connection was replaced with MySQL Connector/NET,
and custom XML mapping files were developed using existing
Microsoft SSIS mapping files as structural templates.

## Files

| File | Description |
| --- | --- |
| [MySqlToSSIS.xml](MySqlToSSIS.xml) | Maps MySQL source data types to intermediate SSIS data types. |
| [MySqlToMSSql.xml](MySqlToMSSql.xml) | Defines corresponding SQL Server destination data types. |
| [test_results.md](test_results.md) | Historical migration notes and the three standard-types regression runs. |
| [create_test_fixture.py](scripts/create_test_fixture.py) | Creates or verifies the project-owned MySQL fixture. |
| [run_baseline_migration.ps1](scripts/run_baseline_migration.ps1) | Compiles and launches the reviewed-package SSIS runner. |
| [validate_migration.py](scripts/validate_migration.py) | Checks the MySQL source and SQL Server destination without writing to either. |

Both XML files contain 31 data type mapping entries.

## Tested Environment

- Windows 10 (64-bit)
- MySQL Server 8.0.43
- MySQL Connector/NET 26.7
- Microsoft SQL Server 2022
- SQL Server Management Studio (SSMS) 21
- SQL Server Import and Export Wizard bundled with SSMS 21
- Microsoft OLE DB Driver for SQL Server

Package generation uses the SSMS 21 Wizard. The tested execution path uses
registered **x64 SQL Server 2022 ManagedDTS 160** (assembly version
`16.0.0.0`), 64-bit Windows PowerShell, and the Windows .NET Framework C#
compiler. The Wizard and SSIS connection managers use Connector/NET
`26.7.0.0` and Microsoft OLE DB Driver 18 (`18.7.4.0`).

The fixture, credential helper, and validator use the Windows Python launcher
with Python 3.13 and the `keyring`, `mysql-connector-python`, and `pyodbc`
packages. The validator uses ODBC Driver 17 for SQL Server. Provision the
existing `MySQL` and `SQLServer` Windows Credential Manager entries for
`migration_agent` under the account that runs the tools.
[Environment inventory](.agents/skills/migration-testing/references/environment.md)

## Installation

The Wizard workflow requires [MySQL Connector/NET](https://dev.mysql.com/downloads/connector/net/).

Copy both XML mapping files into the SSIS `MappingFiles` directory after
obtaining explicit user approval for the specific installed files and
changes. Follow the [off-project exception rules](AGENTS.md#operational-restrictions).

### Verified Installation Directory (SSMS 21)

`C:\Program Files\Microsoft SQL Server Management Studio 21\Release\Common7\IDE\CommonExtensions\Microsoft\SSIS\170\MappingFiles`

**Note:** The installation directory may vary depending on
the SSMS or SSIS version. If the Import and Export Wizard
is already running, restart it to load the new mapping files.

## Migration testing workflow

Use only the designated MySQL and SQL Server `migration_test` databases
with `migration_agent`. Run commands from this project directory.

1. Create or verify the MySQL fixture with
   `py -3 -B scripts/create_test_fixture.py`. The fixture has 22 columns and
   one row keyed by `id=1`. The script verifies an existing fixture and
   refuses unrelated or incompatible tables.
2. In SSMS 21, select **Tasks > Import Data** on the SQL Server test database.
   Use **.NET Framework Data Provider for MySQL** as the source and
   **Microsoft OLE DB Driver for SQL Server** as the destination. Review the
   query, target table, and column mappings. On **Save and Run Package**,
   clear **Run immediately** and save a local `.dtsx` with **Do not save
   sensitive data** (`DontSaveSensitive`).
3. Keep the unmodified Wizard package as the baseline. Apply corrections in
   a separate copy. For each fresh run, review the source query, preparation
   SQL, destination rowset, connection settings, and package protection, then
   bind the filename, SHA-256, and exact fresh `dbo` destination in the
   runner allowlist. The three retained packages have already populated
   their destinations. The runner refuses existing targets.
4. Run preflight and review the result. Use `Execute` mode only within the
   [explicit user approval and launch limit](AGENTS.md#ssis-execution-approval)
   for the reviewed package and destination. After SSIS succeeds, validate
   the exact target table and record the results.

```powershell
$package = 'your-reviewed-package.dtsx'
$destination = 'your_reviewed_destination'

powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\run_baseline_migration.ps1 -Mode Preflight -Package $package
# After successful preflight and explicit approval for this execution launch:
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\run_baseline_migration.ps1 -Mode Execute -Package $package
# After successful execution:
py -3 -B scripts/validate_migration.py --schema dbo --table $destination
```

The validator exits `0` on a match, `1` for a validation failure such as
an absent destination or mismatched values, and `2` for an operational error.
Run the offline validator suite with `py -3 -B -m unittest discover -s tests -v`.

### Security controls and limits

- The runner checks package SHA-256 before and after each operation and
  checks the declared destination, local endpoints, database names, and
  account. Preflight authenticates both SSIS connection managers and checks
  destination absence with read-only queries.
- Credentials travel through redirected private pipes to in-memory connection
  managers. The runner disables package logging, reports sanitized diagnostics,
  and sets `Persist Security Info=False` for SQL Server. Passwords remain
  present in process memory during authentication. The pipe guard does not
  authenticate callers, and these controls do not protect against process
  inspection or a compromised Windows account.
- The reviewed destination connections use `Trust Server Certificate=True`
  on localhost. Outside this test setup, review TLS certificate validation.
  Destination absence can change between the check and table creation, and
  a failed execution can leave a partial table. Inspect the result before
  authorizing another run.

## Verified Destination Data Type Mappings

| MySQL | SQL Server |
| --- | --- |
| TINYINT (signed) | SMALLINT |
| SMALLINT (signed) | SMALLINT |
| MEDIUMINT (signed) | INT |
| INT (signed) | INT |
| BIGINT (signed) | BIGINT |
| FLOAT | REAL |
| DOUBLE | FLOAT(53) |
| DECIMAL(p,s) | DECIMAL(p,s) |
| CHAR(n) | NCHAR(n) |
| VARCHAR(n) | NVARCHAR(n) |
| TINYTEXT | NVARCHAR(MAX) |
| TEXT | NVARCHAR(MAX) |
| MEDIUMTEXT | NVARCHAR(MAX) |
| LONGTEXT | NVARCHAR(MAX) |
| DATE | DATE |
| DATETIME(6) | DATETIME2(6) |
| TIMESTAMP(6) | DATETIME2(6) |
| YEAR | SMALLINT |
| BINARY(n) | BINARY(n) |
| VARBINARY(n) | VARBINARY(n) |
| BLOB | VARBINARY(MAX) |

Unicode character types were selected to preserve character
data while maintaining fixed-length and variable-length
distinctions.

These mappings have been verified using destination column
definitions and representative test values. Full data type
ranges and boundary conditions have not yet been tested.

## Additional Provider Type Identifiers

The mapping files accommodate numeric type identifiers
observed during Connector/NET metadata processing.

| Identifier | MySQL Source Type | SQL Server Type |
| --- | --- | --- |
| 246 | DECIMAL | DECIMAL |
| 752 | TEXT, MEDIUMTEXT, LONGTEXT | NVARCHAR(MAX) |
| 753 | VARBINARY | VARBINARY(n) |

## Regression results

Successfully imported five tables from an existing MySQL
database and a dedicated 22-column standard data type
test table.

Validation included inspection of destination column
definitions, signed integer boundary values, decimal
precision, binary values, and execution of SQL queries
against the imported data.

The December 4, 2026 regression covered one representative row in the
22-column fixture. All three destinations passed 111 schema checks and
five row checks.

| Reviewed package | Value checks | Temporal result |
| --- | --- | --- |
| `standard_types_baseline_001.dtsx` | 20/22 | Both temporal values lost microseconds. `TIMESTAMP` also shifted five hours. |
| `standard_types_precision_001.dtsx` | 21/22 | Both retained six digits. The `TIMESTAMP` shift remained. |
| `standard_types_utc_001.dtsx` | 22/22 | Both matched the fixture, including UTC `TIMESTAMP` and all six digits. |

See [test_results.md](test_results.md) for historical results, exact values,
package metadata changes, and reviewed hashes.

## Temporal conventions

- **MySQL `TIMESTAMP`** represents an instant. Project it to UTC in the
  source query and store the UTC clock value in SQL Server `datetime2(6)`.
  SQL Server `datetime2` carries no offset, so consumers must interpret
  this column as UTC.
- **MySQL `DATETIME`** represents a wall-clock value. Keep the original
  clock value and apply no time-zone conversion.

The Wizard generated `DT_DBTIMESTAMP` in the data flow even when the
destination was `datetime2(6)`. The tested package correction uses
`DT_DBTIMESTAMP2` at scale 6. The UTC package also replaces the
`test_timestamp` projection with a conversion from its stored Unix epoch,
preserving the original column name and order. Both corrections are
package-level changes. [Verified UTC projection](test_results.md#utc-001---prepared-execution-pending)

## Coverage limits and untested cases

- Temporal precision beyond milliseconds requires an
  additional package-level correction
- The regression verifies representative values only. Untested boundaries
  include unsigned integer widths and maxima, signed maxima, overflow,
  high-precision decimals, floating-point extremes, and NULL handling.
- Untested specialized types include BIT and BOOLEAN, ENUM and SET, JSON,
  TIME and extended durations, spatial values, and the additional BLOB sizes.
- Empty values, supplementary Unicode, maximum text and binary lengths,
  temporal range limits, different fractional scales, DST transitions,
  and other session time zones require separate coverage.
- MySQL and SQL Server data type ranges, encodings, and
  temporal semantics differ
- Primary keys, foreign keys, indexes, defaults, and other
  schema objects require separate migration
- Compatibility with other providers and SSIS versions
  has not been established
- Software upgrades may require reinstallation or
  modification of the mapping files

## References

- [MySQL Connector/NET Documentation](https://dev.mysql.com/doc/connector-net/en/)
- [MySQL ODBC Bug #117005](https://bugs.mysql.com/bug.php?id=117005)
- [SQL Server Integration Services Documentation](https://learn.microsoft.com/en-us/sql/integration-services/)
- [Integration Services Data Types](https://learn.microsoft.com/en-us/sql/integration-services/data-flow/integration-services-data-types)

## Version History

### Version 1.1 - November 25, 2026

- Expanded mapping coverage to 31 entries per file
- Added provider type identifiers `752` and `753`
- Successfully mapped all 22 standard test columns
- Identified and verified a package-level correction for
  temporal precision loss
- Added separate testing documentation

### Version 1.0 - November 25, 2026

- Initial release of custom XML mapping files
- Preserved character lengths and numeric precision
- Added support for provider type identifier `246`
- Successfully imported five MySQL tables
