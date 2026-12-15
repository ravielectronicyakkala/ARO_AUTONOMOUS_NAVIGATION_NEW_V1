param([Parameter(Mandatory=$true)][ValidatePattern("^ARO-[0-9]{4}(\.[0-9]+)*$")][string]$StepID,[Parameter(Mandatory=$true)][string]$StepName,[string]$Objective,[string]$Location,[string]$Command,[string]$Output,[Parameter(Mandatory=$true)][ValidateSet("PASS","FAIL","NOT TESTED")][string]$Result,[string]$ChangedFiles,[string]$NextStep)
$ErrorActionPreference = "Stop"
$Root = "E:\ARO_AUTONOMOUS_NAVIGATION_V1"
$SafeName = $StepName -replace "[^a-zA-Z0-9_-]","_"
$Record = Join-Path "$Root\03_STEP_RECORDS" "${StepID}_${SafeName}.txt"
if (Get-ChildItem "$Root\03_STEP_RECORDS" -Filter "${StepID}_*.txt") { throw "Step ID already exists" }
@("STEP: $StepID","NAME: $StepName","DATE: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')","OBJECTIVE: $Objective","LOCATION: $Location","COMMAND: $Command","OUTPUT: $Output","RESULT: $Result","CHANGED FILES: $ChangedFiles","NEXT STEP: $NextStep") | Out-File -LiteralPath $Record -Encoding utf8 -NoClobber
Get-Content -LiteralPath $Record
Write-Host "RECORD SAVED: $Record"
