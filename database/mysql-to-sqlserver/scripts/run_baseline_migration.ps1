# Run in 64-bit Windows PowerShell. The default mode performs preflight only.
# Exit codes: 0 success, 2 runtime/host error, 3 package integrity/scope error,
# 4 credential pipe error, 5 connection error, 6 target exists, 7 SSIS failed.
[CmdletBinding()]
param(
    [ValidateSet('Preflight', 'Execute')]
    [string]$Mode = 'Preflight',
    [string]$Package = 'standard_types_baseline_001.dtsx'
)

$ErrorActionPreference = 'Stop'
$managedDtsIdentity = 'Microsoft.SqlServer.ManagedDTS, Version=16.0.0.0, Culture=neutral, PublicKeyToken=89845dcd8080cc91'
$compiler = Join-Path $env:windir 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$runnerSource = Join-Path $PSScriptRoot 'BaselineMigrationRunner.cs'
$runnerExecutable = Join-Path $PSScriptRoot ("BaselineMigrationRunner-{0}.exe" -f [guid]::NewGuid())
$helper = Join-Path $PSScriptRoot 'read_migration_credentials.py'
$exitCode = 2
$phase = 'runtime setup'

try {
    if ($PSVersionTable.PSEdition -ne 'Desktop' -or -not [Environment]::Is64BitProcess) {
        throw '64-bit Windows PowerShell is required.'
    }
    $pythonLauncher = (Get-Command py.exe -CommandType Application).Source
    $runtimeAssembly = [Reflection.Assembly]::Load($managedDtsIdentity)
    if (-not $runtimeAssembly.GlobalAssemblyCache -or $runtimeAssembly.FullName -ne $managedDtsIdentity) {
        throw 'Registered SSIS 160 ManagedDTS is required.'
    }
    $managedDts = $runtimeAssembly.Location

    $phase = 'host compilation'
    $compilerArguments = @(
        '/nologo', '/target:exe', '/platform:x64',
        "/out:$runnerExecutable", "/reference:$managedDts",
        '/reference:System.Data.dll', '/reference:System.Web.Extensions.dll', '/reference:System.Xml.dll',
        $runnerSource
    )
    & $compiler @compilerArguments
    if ($LASTEXITCODE -ne 0) {
        throw 'The runtime host did not compile.'
    }

    $phase = 'SSIS 160 host'
    & $runnerExecutable $package $pythonLauncher $helper $Mode
    $exitCode = $LASTEXITCODE
} catch {
    Write-Output ('FAIL [{0}] {1} (HRESULT 0x{2:X8}).' -f
        $phase, $_.Exception.GetType().Name, $_.Exception.HResult)
} finally {
    if (Test-Path -LiteralPath $runnerExecutable) {
        Remove-Item -LiteralPath $runnerExecutable
    }
}

exit $exitCode
