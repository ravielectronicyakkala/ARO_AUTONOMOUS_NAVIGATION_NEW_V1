param([Parameter(Mandatory=$true)][string]$StepID,[Parameter(Mandatory=$true)][string]$StepName,[Parameter(Mandatory=$true)][string]$CurrentStep,[Parameter(Mandatory=$true)][string]$NextStep)
$ErrorActionPreference = "Stop"
$Root = "E:\ARO_AUTONOMOUS_NAVIGATION_V1"
$Master = "$Root\00_PROJECT_MASTER\PROJECT_MASTER.txt"
$Records = @(Get-ChildItem "$Root\03_STEP_RECORDS" -Filter "${StepID}_*.txt")
if ($Records.Count -ne 1) { throw "Verified step record required" }
if (-not (Select-String -LiteralPath $Records[0].FullName -Pattern "^RESULT: PASS$" -Quiet)) { throw "Step has not passed" }
$Content = Get-Content -LiteralPath $Master
if ($Content -match "^${StepID}:") { throw "Step already recorded in master" }
$Backup = "$Root\06_BACKUPS\PROJECT_MASTER_$(Get-Date -Format yyyyMMdd_HHmmssfff).txt"
Copy-Item -LiteralPath $Master -Destination $Backup -ErrorAction Stop
$Content = $Content -replace "^LAST COMPLETED STEP:.*","LAST COMPLETED STEP: $StepID" -replace "^CURRENT STEP:.*","CURRENT STEP: $CurrentStep" -replace "^NEXT STEP:.*","NEXT STEP: $NextStep" -replace "^LAST UPDATE:.*","LAST UPDATE: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
$Content += "${StepID}: $StepName - PASS"
$Content | Set-Content -LiteralPath $Master -Encoding utf8
Get-Content -LiteralPath $Master
Write-Host "MASTER UPDATED"
