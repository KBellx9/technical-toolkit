---
name: migration-testing
description: Baseline, diagnose, and regression-test this project's MySQL-to-SQL Server type mappings using the SQL Server Import and Export Wizard and SSIS. Use for migration test design, execution, package validation, and result review.
---

# Migration testing

Read the project `AGENTS.md` for authorization and `README.md` and `test_results.md` for the existing mapping behavior and coverage. Consult [the environment reference](references/environment.md) when selecting the Wizard, runtime, and providers. For planning or read-only requests, stop before running the Wizard, opening database connections, or creating test fixtures.

## Scope and approvals

- Follow the project [authorization rules and resource limits](../../../AGENTS.md).
- Use the existing functions in `scripts/db_connections.py` for Python
  fixture setup and validation. Release Python connections before the
  Wizard or SSIS runner connects. Keep passwords out of saved packages,
  command arguments, files, and logs. If unattended SSIS execution lacks
  an approved runtime authentication method, keep that step interactive
  or report the blocker.
- Apply the [systematic-troubleshooting definitions](../systematic-troubleshooting/SKILL.md#count-work-consistently).
  Count each requested preflight or execution launch as a separate
  attempt. Preflight, execution, and validation can form one testing
  iteration when they evaluate the same planned trial. Report outstanding
  failures when a limit is reached.

## Workflow

1. Define expected destination types and values before running the test. Use a uniquely named fixture table or an identified project-owned fixture, stable row IDs, and a small set of representative and boundary values relevant to the mapping.
2. Establish and record a baseline before changing any mappings. Generate and save a package interactively from the SSMS 21 Import and Export Wizard using Connector/NET and Microsoft OLE DB Driver for SQL Server. Confirm which mapping revision the Wizard uses. After an approved change to installed mappings, restart the Wizard and generate a fresh package so the new rules are exercised.
3. Save the baseline with `DontSaveSensitive`. Keep each correction in a separate package and use a fresh destination. Review and bind the package filename, SHA-256, and exact `dbo` destination in the allowlist. For the temporal cases, keep `DT_DBTIMESTAMP2` at scale 6 throughout the data flow, project MySQL `TIMESTAMP` to UTC, and preserve `DATETIME` wall-clock values.
4. Use `scripts/run_baseline_migration.ps1` with registered x64 ManagedDTS
   160. Run preflight, then request execution only within the
   [explicit user approval and launch limit](../../../AGENTS.md#ssis-execution-approval).
   Match the approval to the reviewed filename, SHA-256, and destination.
   The runner uses the existing Windows Credential Manager entries over a
   private pipe, verifies both connection managers and destination absence,
   and checks the reviewed package hash before and after.
5. Verify schema and data programmatically. Compare row counts and row IDs, column types, lengths, precision, scale and nullability as applicable, and source and destination values. Check binary values byte-for-byte, decimal values exactly, and temporal values at full declared fractional precision. Report floating-point comparison tolerance when relevant. A successful process exit is only an execution check.
6. Repeat the affected cases and relevant baselines after a change. Record
   the mapping revision, tool and provider versions, fixture, expected and
   observed results, and failures in `test_results.md`. Label hypotheses
   and untested cases. At phase closeout, follow the project
   [documentation requirements](../../../AGENTS.md#documentation).
