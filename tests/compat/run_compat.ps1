# Runs compat_run.py in two Blender versions against THIS repo's add-on, then compares the reports.
#   powershell -File tests\compat\run_compat.ps1 [-A <blender.exe>] [-B <blender.exe>] [-Out <folder>]
# -A / -B default to blender_a / blender_b in tests\compat\paths.json (copy paths.example.json to start).
param(
    [string]$A = "",
    [string]$B = "",
    [string]$Out = "$env:TEMP\a3ob_compat"
)
$cfgFile = Join-Path $PSScriptRoot "paths.json"
if (Test-Path $cfgFile) {
    $cfg = Get-Content $cfgFile -Raw | ConvertFrom-Json
    if (-not $A) { $A = $cfg.blender_a }
    if (-not $B) { $B = $cfg.blender_b }
}
if (-not $A -or -not $B) { throw "Set blender_a and blender_b in tests\compat\paths.json (see paths.example.json), or pass -A and -B" }
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$us = Join-Path $Out "userscripts"
New-Item -ItemType Directory -Force (Join-Path $us "addons") | Out-Null
$link = Join-Path $us "addons\Arma3ObjectBuilder"
if (-not (Test-Path $link)) { New-Item -ItemType Junction -Path $link -Target (Join-Path $repo "Arma3ObjectBuilder") | Out-Null }
try {
    $jobs = foreach ($pair in @(@("A", $A), @("B", $B))) {
        $dir = Join-Path $Out $pair[0]
        if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
        Start-Job -ArgumentList $pair[1], $dir, $us, (Join-Path $PSScriptRoot "compat_run.py") -ScriptBlock {
            param($exe, $dir, $us, $script)
            $env:BLENDER_USER_SCRIPTS = $us
            & $exe --background --factory-startup --python $script -- $dir 2>&1 | ForEach-Object { "$_" } |
                Out-File -Encoding utf8 (New-Item -ItemType Directory -Force $dir | Join-Path -ChildPath "blender_log.txt")
            (Get-Content (Join-Path $dir "blender_log.txt") | Where-Object { $_ -match "^COMPAT DONE" }) -join ""
        }
    }
    $jobs | Wait-Job | Receive-Job
    $jobs | Remove-Job
} finally {
    # The junction points into this repo: remove it with rmdir so that deleting $Out later can never reach the repo.
    cmd /c rmdir "$link"
}
# Any Python with numpy works for the comparison; the one bundled with Blender A is used here.
$py = Get-ChildItem (Split-Path -Parent $A) -Directory | Where-Object { $_.Name -match '^\d+\.\d+$' } |
    ForEach-Object { Join-Path $_.FullName "python\bin\python.exe" } | Where-Object { Test-Path $_ } | Select-Object -First 1
& $py -I (Join-Path $PSScriptRoot "compat_compare.py") (Join-Path $Out "A") (Join-Path $Out "B")
