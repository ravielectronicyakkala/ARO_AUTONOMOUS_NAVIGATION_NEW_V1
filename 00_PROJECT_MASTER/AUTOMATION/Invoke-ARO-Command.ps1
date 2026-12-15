param([Parameter(Mandatory=$true)][scriptblock]$Action)
$ErrorActionPreference = "Stop"
$CommandText = $Action.ToString()
$Status = "COMPLETED"
$global:LASTEXITCODE = 0
try { $Captured = & $Action 2>&1 | Out-String; if ($LASTEXITCODE -ne 0) { $Status = "FAIL" } } catch { $Captured = $_ | Out-String; $Status = "FAIL" }
[PSCustomObject]@{ Command = $CommandText; Output = $Captured; ExecutionStatus = $Status; Date = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") }
