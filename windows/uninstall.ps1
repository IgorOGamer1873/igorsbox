# Igor's Box uninstaller for Windows.
#   uninstall.bat                 asks what to do with your data
#   -KeepData                     remove the program, keep instances/worlds/servers/accounts
#   -Purge                        also delete ALL Igor's Box data (an old MineBox folder is kept)
#   -Backup                       copy your worlds to your user folder before purging
#   -Yes                          do not ask questions (keeps data unless -Purge is given)
#   -DryRun                       only show what would be removed
param([switch]$Purge, [switch]$KeepData, [switch]$Backup, [switch]$Yes, [switch]$DryRun, [switch]$FromTemp)
$ErrorActionPreference = "Continue"

# Run from a temporary copy, so the install folder (which contains this script) can be deleted.
if (-not $FromTemp) {
    $copy = Join-Path $env:TEMP "igorsbox-uninstall.ps1"
    Copy-Item -Force $PSCommandPath $copy
    $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $copy, "-FromTemp")
    if ($Purge) { $argList += "-Purge" }
    if ($KeepData) { $argList += "-KeepData" }
    if ($Backup) { $argList += "-Backup" }
    if ($Yes) { $argList += "-Yes" }
    if ($DryRun) { $argList += "-DryRun" }
    & powershell.exe @argList
    exit $LASTEXITCODE
}

$dest = Join-Path $env:LOCALAPPDATA "Programs\IgorsBox"
$base = Join-Path $env:LOCALAPPDATA "IgorsBox"
$oldBase = Join-Path $env:LOCALAPPDATA "MineBox"
$data = Join-Path $base "data"
$uninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\IgorsBox"
$startLnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Igor's Box.lnk"
$deskLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Igor's Box.lnk"
$failed = $false

function Ask($prompt, $default) {
    $r = Read-Host $prompt
    if ([string]::IsNullOrWhiteSpace($r)) { $r = $default }
    return ($r -match "^[Yy]")
}
function Remove-Safe($p) {
    if (-not (Test-Path $p)) { return }
    if ($p -notmatch "MineBox|IgorsBox|Igor's Box") { Write-Host "  refusing to remove $p"; $script:failed = $true; return }
    if ($DryRun) { Write-Host "  [dry-run] would remove $p"; return }
    try { Remove-Item -Recurse -Force $p -ErrorAction Stop; Write-Host "  removed $p" }
    catch { Write-Host "  FAILED to remove $p ($($_.Exception.Message))"; $script:failed = $true }
}
function Get-WorldCount {
    $n = 0
    if (Test-Path (Join-Path $data "instances")) { $n += @(Get-ChildItem (Join-Path $data "instances\*\minecraft\saves\*") -Directory -ErrorAction SilentlyContinue).Count }
    if (Test-Path (Join-Path $data "servers")) { $n += @(Get-ChildItem (Join-Path $data "servers\*\*\level.dat") -File -ErrorAction SilentlyContinue).Count }
    return $n
}

if (-not (Test-Path $dest) -and -not (Test-Path $base)) {
    Write-Host "Igor's Box does not seem to be installed."
    exit 0
}

# 1. make sure MineBox is closed
$running = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -and $_.CommandLine -match "-m minebox" })
if ($running.Count -gt 0) {
    if ($Yes -or (Ask "Igor's Box is running. Close it now? [Y/n]" "y")) {
        if (-not $DryRun) { foreach ($p in $running) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2 }
        Write-Host "Closed Igor's Box."
    } else {
        Write-Host "Close Igor's Box first, then run this again."
        exit 1
    }
}

# 2. what to do with the data
$worlds = Get-WorldCount
$purgeData = $false
if ($Purge) { $purgeData = $true }
elseif (-not $KeepData -and -not $Yes -and (Test-Path $base)) {
    Write-Host "Your Igor's Box data (instances, mods, servers, accounts, downloaded Java):"
    Write-Host "  $base  ($worlds world(s))"
    $purgeData = Ask "Delete all of it too? [y/N]" "n"
}
$backupDir = $null
if ($purgeData -and $worlds -gt 0) {
    $doBackup = $Backup
    if (-not $Backup -and -not $Yes) { $doBackup = Ask "Back up your $worlds world(s) first? [Y/n]" "y" }
    if ($doBackup) {
        $backupDir = Join-Path ([Environment]::GetFolderPath("UserProfile")) ("IgorsBox-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
        Write-Host "Backing up worlds to $backupDir ..."
        if ($DryRun) { Write-Host "  [dry-run] would copy worlds" } else {
            try {
                foreach ($s in @(Get-ChildItem (Join-Path $data "instances\*\minecraft\saves") -Directory -ErrorAction SilentlyContinue)) {
                    $name = $s.Parent.Parent.Name
                    New-Item -ItemType Directory -Force -Path (Join-Path $backupDir $name) | Out-Null
                    Copy-Item -Recurse -Force (Join-Path $s.FullName "*") (Join-Path $backupDir $name) -ErrorAction Stop
                }
                foreach ($lv in @(Get-ChildItem (Join-Path $data "servers\*\*\level.dat") -File -ErrorAction SilentlyContinue)) {
                    $w = $lv.Directory
                    $target = Join-Path $backupDir ("servers\" + $w.Parent.Name)
                    New-Item -ItemType Directory -Force -Path $target | Out-Null
                    Copy-Item -Recurse -Force $w.FullName $target -ErrorAction Stop
                }
            } catch {
                Write-Host "Backup failed, keeping all data. ($($_.Exception.Message))"
                exit 1
            }
        }
    }
}

# 3. remove
Write-Host "Removing Igor's Box..."
Remove-Safe $startLnk
Remove-Safe $deskLnk
if (-not $DryRun -and (Test-Path $uninstallKey)) { Remove-Item -Path $uninstallKey -Recurse -Force -ErrorAction SilentlyContinue; Write-Host "  removed the entry in Settings > Apps" }
Remove-Safe $dest
Remove-Safe (Join-Path $base "cache")
if ($purgeData) {
    Remove-Safe $base
    Write-Host "All Igor's Box data deleted."
} elseif (Test-Path $base) {
    Write-Host "  kept your data: $base"
}
if (Test-Path $oldBase) { Write-Host "  kept old MineBox data: $oldBase (it may have worlds; delete it yourself if you do not need it)" }
if ($backupDir -and -not $DryRun) { Write-Host "Your worlds were copied to $backupDir" }
if ($DryRun) { Write-Host "Dry run finished. Nothing was removed." }
elseif (-not $failed) { Write-Host "Done. Igor's Box was uninstalled." }
else { Write-Host "Finished with errors (see above)." }
if (-not $Yes) { [void](Read-Host "Press Enter to close") }
if ($failed) { exit 1 } else { exit 0 }
