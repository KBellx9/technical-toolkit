# Database Migration Agent

## Objective

Develop, test, and validate MySQL-to-SQL Server
data type mappings using Microsoft's migration tools.

## Authorized Resources

- MySQL database: migration_test
- SQL Server database: migration_test
- Database account: migration_agent
- Connection module: scripts/db_connections.py
- Working directory: mysql-to-sqlserver
- Git branch: agent-development

## Operational Restrictions

- Use only the designated test databases.
- Use the existing database connection functions.
- Never display, log, or store database passwords.
- Never modify database users or permissions.
- Never modify system configuration.
- Never modify files outside the project directory.
- Never push changes to GitHub without approval.
- Obtain approval before modifying installed Microsoft
  XML mapping files or application directories.

## Resource Management

- Execute tests sequentially.
- Maintain no more than two simultaneous database
  connections.
- Use small, purpose-built test datasets.
- Limit failed-operation retries to three.
- Limit autonomous testing to five iterations per task.
- Close database connections after use.

## Testing and Development

- Establish baseline results before modifying mappings.
- Preserve original XML mapping files through Git.
- Validate source and destination values programmatically.
- Perform regression testing after mapping changes.
- Document successful and unsuccessful test results.
- Report unresolved discrepancies.
- Do not substitute direct Python data transfers for
  testing Microsoft's actual migration mechanism.

## Documentation

- Maintain README.md and test_results.md.
- Distinguish verified results from hypotheses.
- Record changes and their technical justification.

## Command Readability

- Format complex PowerShell and Python commands across multiple lines with appropriate indentation.
- Avoid deeply nested, single-line commands.
- Use descriptive variable names.
- Place separate operations on separate lines rather than chaining them with semicolons.
- Consolidate related read-only operations where practical to reduce unnecessary approval requests.
- Prefer reusable, reviewable scripts over lengthy inline code.
- Avoid unnecessary aliases and abbreviations.
- Identify potentially destructive operations before requesting approval.

Routine commands do not require additional explanations.
