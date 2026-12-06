# Migration test environment

This is the read-only local inventory recorded on December 4, 2026. Executable versions came from file metadata and architecture came from the executable headers.

## Verified executables

Each directory contains both `DTSWizard.exe` and `DTExec.exe`.

| Directory | Wizard product version | DTExec product version | Architecture |
| --- | --- | --- | --- |
| `C:\Program Files\Microsoft SQL Server\160\DTS\Binn` | `16.0.1000.6` | `16.0.1000.6` | x64 |
| `C:\Program Files (x86)\Microsoft SQL Server\160\DTS\Binn` | `16.0.1000.6` | `16.0.1000.6` | x86 |
| `C:\Program Files\Microsoft SQL Server Management Studio 21\Release\Common7\IDE\CommonExtensions\Microsoft\SSIS\170\Binn` | `17.0.817.0` | `17.0.817.0` | x64 |

SSMS is registered as version `21.6.17`. SQL Server 2022 Integration Services is registered as version `16.0.1000.6`.

## Verified providers

| Provider | Local evidence |
| --- | --- |
| MySQL Connector/NET | Installed version `26.7.0` at `C:\Program Files (x86)\MySQL\MySQL Connector NET 26.7`. Assembly version `26.7.0.0` is in the .NET GAC and registered as `MySql.Data.MySqlClient` for both .NET Framework architectures. |
| Microsoft OLE DB Driver for SQL Server | `MSOLEDBSQL` version `18.7.4.0`, registered for x64 and x86. This is the main Wizard destination provider used in the project. |
| Legacy SQL Server OLE DB | `SQLOLEDB` is registered. |
| .NET Framework SQL Server provider | `System.Data.SqlClient` appears in the .NET Framework provider factory list. |
| ODBC Driver 17 for SQL Server | Version `17.10.6.1`, registered for x64 and x86. The Python SQL Server connection helper uses this driver. |

MySQL Installer for Windows also contains a `MySql.Data.dll` at assembly version `8.0.30.0`. A separate Connector/NET installation or provider registration for that version was not found. The checked registry views had no `MSOLEDBSQL19` or `SQLNCLI` registrations. SSMS contains `Microsoft.Data.SqlClient.dll`, but its availability as a Wizard destination was not verified.

## Verified mapping files

Both `MySqlToSSIS.xml` and `MySqlToMSSql.xml` are installed under:

```text
C:\Program Files\Microsoft SQL Server Management Studio 21\Release\Common7\IDE\CommonExtensions\Microsoft\SSIS\170\MappingFiles
```

Each installed file has 31 mappings. File hashes differ from the repository copies, but the parsed XML roots match after whitespace normalization. Neither file was present in the x64 or x86 SQL Server 2022 `160\DTS\MappingFiles` directory.

## Verified execution workflow

- SSMS 21 generates the package interactively using the installed Wizard
  mappings. Save the package with `DontSaveSensitive` and clear
  **Run immediately**.
- `scripts/run_baseline_migration.ps1` compiles the C# host with the 64-bit
  Windows .NET Framework compiler and loads the registered x64
  `Microsoft.SqlServer.ManagedDTS` assembly version `16.0.0.0` from the
  GAC. The runner does not depend on the SSMS application-local runtime
  for package execution. The `DTExec.exe` rows above describe the installed
  binaries and preserve the original inventory.
- The Python launcher used Python 3.13 with `keyring`,
  `mysql-connector-python`, and `pyodbc`. Run the host under the Windows
  account that has the existing `MySQL` and `SQLServer` Credential Manager
  entries for `migration_agent`. The host passes credentials via private
  redirected pipes and sets them on the in-memory connection managers.
  The validator uses ODBC Driver 17.
- Preflight checks the reviewed package hash, exact target, both provider
  logins, and target absence. Explicit `Execute` mode ran Baseline 001,
  Precision 001, and UTC 001 successfully with ManagedDTS 160.
  UTC 001 passed all 138 schema, row, and value checks.
  [Regression results](../../../../test_results.md)
- On December 6, the same provider and runtime path ran Baseline 002,
  UTC 002, and the Session 002 source-session diagnostic. UTC 002 passed
  all 138 checks, and Session 002 captured the five-hour fixture offset
  on its MySQL data-flow connection.
  [Phase 1B closeout](../../../../test_results.md#session-002-execution-and-phase-1b-closeout)

## Compatibility limits

- The documented workflow generates packages interactively. The inventory
  found no documented unattended Wizard package-generation interface.
  Direct SSIS object model generation does not exercise the Wizard's
  XML mapping behavior. [Start the Wizard](https://learn.microsoft.com/en-us/sql/integration-services/import-export-data/start-the-sql-server-import-and-export-wizard) · [Save a Wizard package](https://learn.microsoft.com/en-us/sql/integration-services/import-export-data/save-ssis-package-sql-server-import-and-export-wizard?view=sql-server-ver17)
- The SSMS application-local SSIS 170 host did not pass programmatic
  loading in this project. The completed regression establishes the x64
  ManagedDTS 160 path with the listed providers. Other runtime and
  provider combinations remain unverified.
