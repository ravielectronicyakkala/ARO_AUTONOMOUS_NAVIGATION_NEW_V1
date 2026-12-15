$ErrorActionPreference = "Stop"
$Root = "E:\ARO_AUTONOMOUS_NAVIGATION_V1"
$Handover = "$Root\09_CHAT_HANDOVER\LATEST_HANDOVER.txt"
$Sections = @("ARO AUTONOMOUS NAVIGATION V1 - CHAT HANDOVER","GENERATED: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')","","=== PROJECT MASTER ===",(Get-Content "$Root\00_PROJECT_MASTER\PROJECT_MASTER.txt" -Raw),"=== STEP RECORDS ===")
foreach ($File in (Get-ChildItem "$Root\03_STEP_RECORDS" -Filter "*.txt" -File | Sort-Object Name)) { $Sections += "=== $($File.Name) ==="; $Sections += Get-Content $File.FullName -Raw }
$Sections += "=== ERRORS AND FIXES ==="
foreach ($File in (Get-ChildItem "$Root\07_ERRORS_AND_FIXES" -Filter "*.txt" -File | Sort-Object Name)) { $Sections += "=== $($File.Name) ==="; $Sections += Get-Content $File.FullName -Raw }
$Sections += @("=== CONTINUATION RULES ===","Continue from the current verified project step.","Use unique sequential step IDs.","One command at a time. Wait for actual output.","Verify and save every step before proceeding.","Do not repeat verified tests without a reason.","Keep motor battery disconnected, wheels lifted and E-STOP engaged.","No motor activation before independent safety validation.","No firmware changes without user approval.","Diagnose problems before restarting Raspberry Pi.","Use Sinhala explanations and English technical commands.")
if (Test-Path $Handover) { Copy-Item $Handover "$Root\06_BACKUPS\HANDOVER_$(Get-Date -Format yyyyMMdd_HHmmssfff).txt" }
$Sections | Set-Content -LiteralPath $Handover -Encoding utf8
Get-Item $Handover | Select-Object FullName,Length,LastWriteTime
Write-Host "HANDOVER GENERATED"
