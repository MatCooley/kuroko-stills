<#
.SYNOPSIS
  Starts everything a producer needs for Kuroko Stills: the Unreal editor with the Stills project, and the
  producer page server. Then opens the page. Anything already running is reused, never started twice.
  With -Editor it opens the Stills Editor tab in Unreal instead of the page.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\start_stills.ps1
  (or double-click start_stills.cmd in the Kuroko_Stills folder)
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\start_stills.ps1 -Editor
  (or double-click start_stills_editor.cmd)
#>
param(
    [int]$PagePort = 8090,
    [int]$TimeoutMinutes = 10,   # first start after an engine update can compile shaders for a long time
    [switch]$NoBrowser,
    [switch]$Editor,             # open the Stills Editor tab in Unreal instead of the producer page
    [string]$Job = ''            # with -Editor: job file under data\ (default: the sample job)
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$config = Get-Content (Join-Path $root 'stills\config.json') -Raw | ConvertFrom-Json
$project = $config.unrealProject
$python = $config.psdPython
$rcUrl = 'http://127.0.0.1:30010/remote/object/call'
$pageUrl = "http://127.0.0.1:$PagePort/"

function Write-Step($text) { Write-Host "-> $text" }

function Test-Doors {
    # Ready = Remote Control answers AND the Stills startup script has registered its functions.
    $body = @{ objectPath = '/Game/Python/kuroko_stills_doors_PY.Default__KurokoStillsLib'
               functionName = 'job_status'; parameters = @{ job_id = '' } } | ConvertTo-Json
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Method Put -Uri $rcUrl -Body $body -ContentType 'application/json' -TimeoutSec 5
        return $r.StatusCode -eq 200
    } catch { return $false }
}

function Get-StillsEditor {
    $name = [IO.Path]::GetFileName($project)
    Get-CimInstance Win32_Process -Filter "Name='UnrealEditor.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine -like "*$name*" }
}

function Get-EngineDir {
    # EngineAssociation is a version ("5.9") for launcher installs, or a build id ("{GUID}") that the
    # launcher or a source build registered per user. The 5.9 MegaJam preview is registered by build id.
    $assoc = (Get-Content $project -Raw | ConvertFrom-Json).EngineAssociation
    $builds = Get-ItemProperty 'HKCU:\Software\Epic Games\Unreal Engine\Builds' -ErrorAction SilentlyContinue
    if ($builds -and $builds.$assoc) { return $builds.$assoc }
    $installed = Get-ItemProperty "HKLM:\SOFTWARE\EpicGames\Unreal Engine\$assoc" -ErrorAction SilentlyContinue
    if ($installed) { return $installed.InstalledDirectory }
    throw "Can't find the Unreal engine '$assoc' that $project uses"
}

# 1. Unreal editor
if (Test-Doors) {
    Write-Step 'Unreal is already running and ready.'
} else {
    $running = @(Get-StillsEditor)
    if ($running.Count -gt 0) {
        Write-Step "Unreal is running (process $($running.ProcessId -join ', ')); waiting for it to be ready..."
    } else {
        $editorExe = Join-Path (Get-EngineDir) 'Engine\Binaries\Win64\UnrealEditor.exe'
        if (-not (Test-Path $editorExe)) { throw "Unreal editor not found at $editorExe" }
        $proc = Start-Process -FilePath $editorExe -ArgumentList "`"$project`"" -PassThru
        Write-Step "Starting Unreal (process $($proc.Id)). This takes a minute or two..."
    }
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    while (-not (Test-Doors)) {
        if (@(Get-StillsEditor).Count -eq 0) { throw 'Unreal closed before it was ready. Check its crash report or log.' }
        if ((Get-Date) -gt $deadline) {
            throw ("Unreal didn't answer within $TimeoutMinutes minutes. If two editors are open, close both " +
                   "and run this again: only the first one can take the Remote Control and MCP ports.")
        }
        Start-Sleep -Seconds 5
    }
    Write-Step 'Unreal is ready.'
}

if ($Editor) {
    $body = @{ objectPath = '/Game/Python/kuroko_stills_doors_PY.Default__KurokoStillsLib'
               functionName = 'open_editor'; parameters = @{ job_path = $Job } } | ConvertTo-Json
    $r = Invoke-RestMethod -Method Put -Uri $rcUrl -Body $body -ContentType 'application/json' -TimeoutSec 30
    $res = $r.ReturnValue | ConvertFrom-Json
    if (-not $res.ok) { throw "Unreal couldn't open the Stills Editor: $($res.error)" }
    Write-Step 'Ready: the Stills Editor tab is open in Unreal.'
    return
}

# 2. Producer page server
$listening = Get-NetTCPConnection -LocalPort $PagePort -State Listen -ErrorAction SilentlyContinue
if ($listening) {
    Write-Step "The producer page is already running on port $PagePort."
} else {
    Start-Process -FilePath $python -ArgumentList 'web\server.py', '--port', $PagePort -WorkingDirectory $root `
        -WindowStyle Minimized | Out-Null
    $deadline = (Get-Date).AddSeconds(30)
    while (-not (Get-NetTCPConnection -LocalPort $PagePort -State Listen -ErrorAction SilentlyContinue)) {
        if ((Get-Date) -gt $deadline) { throw "The page server didn't start on port $PagePort." }
        Start-Sleep -Milliseconds 500
    }
    Write-Step "Producer page started (minimised window 'python'; close it to stop the page)."
}

# 3. Open the page
Write-Step "Ready: $pageUrl"
if (-not $NoBrowser) { Start-Process $pageUrl }
