<#
    Push the home-sync project to the phone over USB (adb).

    Copies everything except the PC-only pc-agent folder into the phone's shared
    storage at /sdcard/home-sync, where Termux can pick it up:
        cp -r /sdcard/home-sync ~/home-sync

    Set $Adb to your adb.exe if it's not on PATH.
#>
param(
    [string]$Adb = "adb",
    [string]$Src = (Join-Path $PSScriptRoot ".")
)

$src = (Resolve-Path $Src).Path
Write-Host "Source: $src" -ForegroundColor Cyan

# device check
$devs = & $Adb devices
Write-Host $devs
if ($devs -notmatch "device`r?`n" -and $devs -notmatch "device$") {
    Write-Host "No authorized device. Plug in USB, enable USB debugging, accept the prompt." -ForegroundColor Yellow
    return
}

$dest = "/sdcard/home-sync"
Write-Host "Pushing to $dest ..." -ForegroundColor Cyan

# push the pieces the hub needs (skip pc-agent, git, pycache)
foreach ($item in @("config.json","main.py","selftest.py","README.md","INSTALL-oneplus6.md")) {
    $p = Join-Path $src $item
    if (Test-Path $p) { & $Adb push "$p" "$dest/$item" | Out-Null; Write-Host "  + $item" }
}
& $Adb push (Join-Path $src "hub") "$dest/hub" | Out-Null
Write-Host "  + hub/" -ForegroundColor Green

Write-Host "`nDone. Now in Termux on the phone:" -ForegroundColor Green
Write-Host "  termux-setup-storage" -ForegroundColor Gray
Write-Host "  cp -r /sdcard/home-sync ~/home-sync && cd ~/home-sync" -ForegroundColor Gray
Write-Host "  pip install websockets && python main.py --list" -ForegroundColor Gray
