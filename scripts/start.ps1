param([System.Net.IPAddress]$TeamAddress, [ValidateRange(1,65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$listen = '127.0.0.1'
if ($TeamAddress) {
    $bytes = $TeamAddress.GetAddressBytes()
    if ($bytes.Length -ne 4 -or !(($bytes[0] -eq 10) -or ($bytes[0] -eq 192 -and $bytes[1] -eq 168) -or ($bytes[0] -eq 172 -and $bytes[1] -ge 16 -and $bytes[1] -le 31))) {
        throw 'Use the private IPv4 address of this computer on the trusted team network.'
    }
    $listen = $TeamAddress.IPAddressToString
}
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Create the Python virtual environment using the README setup commands.' }
if (!(Test-Path -LiteralPath 'frontend\dist\index.html')) {
    Push-Location frontend
    try { npm.cmd run build; if ($LASTEXITCODE) { throw 'Frontend build failed.' } } finally { Pop-Location }
}
$portArgs = if ($PSBoundParameters.ContainsKey('Port')) { @('--port', $Port) } else { @() }
& $python -m backend.launcher --host $listen @portArgs
exit $LASTEXITCODE
