# Run in 64-bit Windows PowerShell. The authoring host only loads and saves local packages.
[CmdletBinding()]
param(
    [switch]$VerifyOnly
)

$ErrorActionPreference = 'Stop'
$assemblyIdentity = 'Microsoft.SqlServer.{0}, Version=16.0.0.0, Culture=neutral, PublicKeyToken=89845dcd8080cc91'
$compiler = Join-Path $env:windir 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$source = Join-Path $PSScriptRoot 'GenerateStandardTypesPackage.cs'
$executable = Join-Path $PSScriptRoot ("GenerateStandardTypesPackage-{0}.exe" -f [guid]::NewGuid())
$project = Split-Path -Parent $PSScriptRoot
$exitCode = 2
$phase = 'runtime setup'

try {
    if ($PSVersionTable.PSEdition -ne 'Desktop' -or -not [Environment]::Is64BitProcess) {
        throw '64-bit Windows PowerShell is required.'
    }

    $references = foreach ($library in 'ManagedDTS', 'DTSPipelineWrap', 'SQLTask') {
        $identity = $assemblyIdentity -f $library
        $assembly = [Reflection.Assembly]::Load($identity)
        if (-not $assembly.GlobalAssemblyCache -or $assembly.FullName -ne $identity) {
            throw 'Registered SSIS 160 assemblies are required.'
        }
        "/reference:$($assembly.Location)"
    }

    $phase = 'authoring host compilation'
    $compilerArguments = @('/nologo', '/target:exe', '/platform:x64', "/out:$executable")
    $compilerArguments += $references
    $compilerArguments += '/reference:System.Xml.Linq.dll'
    $compilerArguments += $source
    & $compiler @compilerArguments
    if ($LASTEXITCODE -ne 0) {
        throw 'The authoring host did not compile.'
    }

    $phase = 'offline authoring host'
    $mode = if ($VerifyOnly) { 'Verify' } else { 'Generate' }
    & $executable $project $mode
    $exitCode = $LASTEXITCODE
} catch {
    Write-Output ('FAIL [{0}] {1} (HRESULT 0x{2:X8}).' -f
        $phase, $_.Exception.GetType().Name, $_.Exception.HResult)
} finally {
    if (Test-Path -LiteralPath $executable) {
        Remove-Item -LiteralPath $executable
    }
}

exit $exitCode
