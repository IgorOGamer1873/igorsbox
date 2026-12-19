# Igor's Box installer and updater for Windows (no administrator rights needed).
# Updating never touches your worlds, instances, accounts or settings.
param([switch]$Silent, [switch]$NoDesktop)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$dest = Join-Path $env:LOCALAPPDATA "Programs\IgorsBox"
$app = Join-Path $dest "app"
$venv = Join-Path $dest "venv"
$startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$uninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\IgorsBox"

function Get-Version($dir) {
    $f = Join-Path $dir "minebox\__init__.py"
    if (Test-Path $f) {
        $m = Select-String -Path $f -Pattern '__version__ = "([^"]+)"' | Select-Object -First 1
        if ($m) { return $m.Matches[0].Groups[1].Value }
    }
    return "?"
}

function Test-Python($exe, $pyArgs) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & $exe @pyArgs -c "import sys; print(int(sys.version_info >= (3, 10)))" 2>$null
        return (($LASTEXITCODE -eq 0) -and ((($out | Out-String).Trim()) -eq "1"))
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Find-Python {
    $cands = @()
    if (Get-Command py -ErrorAction SilentlyContinue) { $cands += ,@("py", @("-3")) }
    foreach ($n in @("python", "python3")) {
        if (Get-Command $n -ErrorAction SilentlyContinue) { $cands += ,@($n, @()) }
    }
    foreach ($g in @((Join-Path $env:LOCALAPPDATA "Programs\Python\Python3*\python.exe"), (Join-Path $env:ProgramFiles "Python3*\python.exe"))) {
        foreach ($p in @(Get-ChildItem $g -ErrorAction SilentlyContinue | Sort-Object Name -Descending)) {
            $cands += ,@($p.FullName, @())
        }
    }
    foreach ($c in $cands) {
        if (Test-Python $c[0] $c[1]) { return ,$c }
    }
    return $null
}

function New-Shortcut($path, $target, $arguments, $workdir, $icon, $desc) {
    $sh = New-Object -ComObject WScript.Shell
    $s = $sh.CreateShortcut($path)
    $s.TargetPath = $target
    $s.Arguments = $arguments
    $s.WorkingDirectory = $workdir
    $s.IconLocation = $icon
    $s.Description = $desc
    $s.Save()
}

try {
    $newv = Get-Version $here
    if (Test-Path (Join-Path $app "minebox")) {
        Write-Host ("Updating Igor's Box " + (Get-Version $app) + " -> " + $newv + " (your worlds, accounts and settings are kept)")
    } else {
        Write-Host ("Installing Igor's Box " + $newv)
    }

    # 1. Python
    $py = Find-Python
    if (-not $py) {
        Write-Host "Python 3.10 or newer was not found."
        if (Get-Command winget -ErrorAction SilentlyContinue) {
            $go = $Silent
            if (-not $Silent) { $go = ((Read-Host "Install Python 3.12 now with winget? [Y/n]") -notmatch "^[Nn]") }
            if ($go) {
                & winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
                $py = Find-Python
            }
        }
        if (-not $py) {
            Start-Process "https://www.python.org/downloads/"
            throw "Install Python 3.10+ from python.org (tick 'Add python.exe to PATH'), then run install.bat again."
        }
    }
    $pyExe = $py[0]
    $pyArgs = $py[1]

    # 2. private Python environment with the dependencies
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    $venvPy = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path $venvPy)) {
        Write-Host "Creating the Python environment..."
        & $pyExe @pyArgs -m venv $venv
        if ($LASTEXITCODE -ne 0) { throw "Could not create the Python environment." }
    }
    Write-Host "Installing PySide6 and requests (the first time this takes a few minutes)..."
    & $venvPy -m pip install --disable-pip-version-check -r (Join-Path $here "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip could not install the dependencies. Check your internet connection and try again." }

    # 3. program files: swap the folder only after the new copy is complete
    New-Item -ItemType Directory -Force -Path $app | Out-Null
    $new = Join-Path $app "minebox.new"
    $cur = Join-Path $app "minebox"
    $old = Join-Path $app "minebox.old"
    foreach ($p in @($new, $old)) { if (Test-Path $p) { Remove-Item -Recurse -Force $p } }
    Copy-Item -Recurse -Force (Join-Path $here "minebox") $new
    foreach ($d in @(Get-ChildItem $new -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue)) {
        Remove-Item -Recurse -Force $d.FullName -ErrorAction SilentlyContinue
    }
    if (Test-Path $cur) { Move-Item $cur $old }
    Move-Item $new $cur
    if (Test-Path $old) { Remove-Item -Recurse -Force $old -ErrorAction SilentlyContinue }

    foreach ($f in @("uninstall.ps1", "uninstall.bat", "update.ps1", "update.bat", "requirements.txt", "README.txt")) {
        $src = Join-Path $here $f
        if (Test-Path $src) { Copy-Item -Force $src (Join-Path $dest $f) }
    }
    $icon = Join-Path $dest "igorsbox.ico"
    Copy-Item -Force (Join-Path $cur "assets\igorsbox.ico") $icon
    $console = "@echo off`r`ncd /d `"%~dp0app`"`r`n`"%~dp0venv\Scripts\python.exe`" -m minebox`r`npause`r`n"
    Set-Content -Path (Join-Path $dest "igorsbox-console.bat") -Value $console -Encoding ASCII -NoNewline

    # 3b. Igor's Box replaces MineBox: remove the old program files only. The old data folder is NOT touched.
    foreach ($old in @((Join-Path $env:LOCALAPPDATA "Programs\MineBox"),
                       (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\MineBox.lnk"),
                       (Join-Path ([Environment]::GetFolderPath("Desktop")) "MineBox.lnk"))) {
        if (Test-Path $old) { Remove-Item -Recurse -Force $old -ErrorAction SilentlyContinue }
    }
    Remove-Item -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\MineBox" -Recurse -Force -ErrorAction SilentlyContinue

    # 4. shortcuts
    $pyw = Join-Path $venv "Scripts\pythonw.exe"
    New-Item -ItemType Directory -Force -Path $startMenu | Out-Null
    New-Shortcut (Join-Path $startMenu "Igor's Box.lnk") $pyw "-m minebox" $app $icon "Igor's Box - Minecraft tools and your games"
    $deskLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Igor's Box.lnk"
    $wantDesktop = $false
    if (-not $Silent -and -not $NoDesktop) { $wantDesktop = ((Read-Host "Create a desktop shortcut? [Y/n]") -notmatch "^[Nn]") }
    if ($wantDesktop -or (Test-Path $deskLnk)) {
        New-Shortcut $deskLnk $pyw "-m minebox" $app $icon "Igor's Box - Minecraft tools and your games"
    }

    # 5. entry in Settings > Apps (so it can be uninstalled from there)
    New-Item -Path $uninstallKey -Force | Out-Null
    $uninst = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"" + (Join-Path $dest "uninstall.ps1") + "`""
    $vals = @{ DisplayName = "Igor's Box"; DisplayVersion = $newv; Publisher = "Igor's Box"; InstallLocation = $dest;
               DisplayIcon = $icon; UninstallString = $uninst }
    foreach ($k in $vals.Keys) { New-ItemProperty -Path $uninstallKey -Name $k -Value $vals[$k] -PropertyType String -Force | Out-Null }
    New-ItemProperty -Path $uninstallKey -Name "NoModify" -Value 1 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $uninstallKey -Name "NoRepair" -Value 1 -PropertyType DWord -Force | Out-Null

    Write-Host ""
    Write-Host ("Igor's Box " + $newv + " is ready. Open it from the Start menu.") -ForegroundColor Green
    Write-Host "If it does not open, run igorsbox-console.bat in $dest to see the error."
    Write-Host "Update later: update.bat <new igorsbox .zip>  (or Igor's Box home screen > Update from file)"
    if (-not $Silent) {
        if ((Read-Host "Launch Igor's Box now? [Y/n]") -notmatch "^[Nn]") {
            Start-Process $pyw -ArgumentList "-m minebox" -WorkingDirectory $app
        }
    }
} catch {
    Write-Host ""
    Write-Host ("Installation failed: " + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
