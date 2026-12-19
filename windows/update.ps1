# Updates Igor's Box from a new package (.zip). Worlds, instances, accounts and settings are never touched.
#   update.bat <package.zip | https://...>  [-BackupWorlds]
param([Parameter(Position = 0)][string]$Package, [switch]$BackupWorlds, [switch]$Silent)
$ErrorActionPreference = "Stop"
if (-not $Package) {
    Write-Host "Usage: update.bat <package.zip | https://...>  [-BackupWorlds]"
    exit 2
}
$data = Join-Path $env:LOCALAPPDATA "IgorsBox\data"
$dest = Join-Path $env:LOCALAPPDATA "Programs\IgorsBox"
$tmp = Join-Path $env:TEMP ("igorsbox-update-" + [guid]::NewGuid().ToString("N"))

function Get-Version($dir) {
    $f = Join-Path $dir "igorsbox\__init__.py"
    if (Test-Path $f) {
        $m = Select-String -Path $f -Pattern '__version__ = "([^"]+)"' | Select-Object -First 1
        if ($m) { return $m.Matches[0].Groups[1].Value }
    }
    return "?"
}
function Get-WorldCount {
    $n = 0
    if (Test-Path (Join-Path $data "instances")) {
        $n += @(Get-ChildItem (Join-Path $data "instances\*\minecraft\saves\*") -Directory -ErrorAction SilentlyContinue).Count
    }
    if (Test-Path (Join-Path $data "servers")) {
        $n += @(Get-ChildItem (Join-Path $data "servers\*\*\level.dat") -File -ErrorAction SilentlyContinue).Count
    }
    return $n
}

try {
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    if ($Package -match "^https?://") {
        Write-Host "Downloading $Package ..."
        $zip = Join-Path $tmp "pkg.zip"
        Invoke-WebRequest -Uri $Package -OutFile $zip -UseBasicParsing
    } else {
        $zip = $Package
        if (-not (Test-Path $zip)) { throw "File not found: $zip" }
    }
    $x = Join-Path $tmp "x"
    try { Expand-Archive -Path $zip -DestinationPath $x -Force } catch { throw "That is not a valid Igor's Box package (.zip)." }
    $inst = Get-ChildItem $x -Recurse -Depth 2 -Filter "install.ps1" | Select-Object -First 1
    if (-not $inst -or -not (Test-Path (Join-Path $inst.DirectoryName "igorsbox\__init__.py"))) { throw "That package does not look like Igor's Box." }
    $pdir = $inst.DirectoryName
    Write-Host ("Updating Igor's Box " + (Get-Version (Join-Path $dest "app")) + " -> " + (Get-Version $pdir))

    $before = Get-WorldCount
    if ($BackupWorlds -and $before -gt 0) {
        $bk = Join-Path ([Environment]::GetFolderPath("UserProfile")) ("IgorsBox-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
        Write-Host "Backing up $before world(s) to $bk ..."
        foreach ($s in @(Get-ChildItem (Join-Path $data "instances\*\minecraft\saves") -Directory -ErrorAction SilentlyContinue)) {
            $name = $s.Parent.Parent.Name
            New-Item -ItemType Directory -Force -Path (Join-Path $bk $name) | Out-Null
            Copy-Item -Recurse -Force (Join-Path $s.FullName "*") (Join-Path $bk $name)
        }
        foreach ($lv in @(Get-ChildItem (Join-Path $data "servers\*\*\level.dat") -File -ErrorAction SilentlyContinue)) {
            $w = $lv.Directory
            $target = Join-Path $bk ("servers\" + $w.Parent.Name)
            New-Item -ItemType Directory -Force -Path $target | Out-Null
            Copy-Item -Recurse -Force $w.FullName $target
        }
    }
    $running = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -and $_.CommandLine -match "-m igorsbox" })
    if ($running.Count -gt 0) { Write-Host "Igor's Box is open right now: restart it after the update to use the new version." }

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $inst.FullName -Silent
    if ($LASTEXITCODE -ne 0) { throw "The update failed. Your previous Igor's Box is still installed and your data is untouched." }
    $after = Get-WorldCount
    Write-Host "Worlds before: $before, after: $after"
    if ($before -ne $after) { Write-Host "WARNING: the number of worlds changed. Your data is in $data (see -BackupWorlds)." }
    Write-Host "Update finished."
} catch {
    Write-Host ("Update failed: " + $_.Exception.Message) -ForegroundColor Red
    exit 1
} finally {
    if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue }
}
