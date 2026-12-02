<#
.SYNOPSIS
  Stops CreatorPulse (API on port 8000 and dashboard on port 3000).
#>
$stopped = $false
foreach ($port in 8000, 3000) {
    $ids = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 4 }
    foreach ($id in $ids) {
        Stop-Process -Id $id -Force
        Write-Host "Stopped process $id on port $port"
        $stopped = $true
    }
}
if (-not $stopped) { Write-Host "CreatorPulse is not running." }
