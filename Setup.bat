<# : batch launcher - this file is both a batch file and a PowerShell script
@echo off
rem Double-click to set up BFME2 Map Forge for development: installs Git and
rem Python if missing, clones the repo (if this file isn't already inside one),
rem fetches the toolkit, builds the Python environment, reads your game data,
rem and offers to start the app. Safe to run again at any time.
set "SETUP_SCRIPT=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Expression ([IO.File]::ReadAllText($env:SETUP_SCRIPT))"
set "CODE=%ERRORLEVEL%"
echo.
pause
exit /b %CODE%
#>

$ErrorActionPreference = 'Continue'   # native tools (git) write progress to stderr; check exit codes instead
$Auto = $env:SETUP_YES -eq '1'           # non-interactive: accept every default (testing, CI)
$RepoUrl = 'https://github.com/tylerb96/bfme2-map-forge.git'
$Submodule = 'vendor/bfme2-map-studio'

function Ask($prompt, $default = '') {
    if ($Auto) { Write-Host "$prompt -> $default"; return $default }
    return Read-Host $prompt
}

function Say($text, $color = 'Gray') { Write-Host $text -ForegroundColor $color }
function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host ''; Write-Host "Setup stopped: $text" -ForegroundColor Red; exit 1 }

function Refresh-Path {
    # Pick up programs winget just installed without opening a new window.
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machine;$user"
}

function Ensure-Tool($name, $test, $wingetId) {
    if (& $test) { return }
    Say "$name is not installed."
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Fail "$name is needed. Install it, then run Setup.bat again."
    }
    $answer = Ask "Install $name now with winget? [Y/n]" 'y'
    if ($answer -match '^[nN]') { Fail "$name is needed. Install it, then run Setup.bat again." }
    winget install --id $wingetId -e --accept-package-agreements --accept-source-agreements
    Refresh-Path
    if (-not (& $test)) { Fail "$name was installed but isn't visible yet. Close this window and run Setup.bat again." }
}

function Find-Python {
    # Prefer the py launcher (python.org installs), newest 3.11+; else python on PATH.
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in '3.13', '3.12', '3.11', '3.14') {
            & py "-$v" -c "import sys" 2>$null
            if ($LASTEXITCODE -eq 0) { return , @('py', "-$v") }
        }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        $ok = & python -c "import sys; print(int(sys.version_info >= (3, 11)))" 2>$null
        if ($ok -eq '1') { return , @('python') }
    }
    return $null
}

Say ''
Say 'BFME2 Map Forge - developer setup' 'Yellow'
Say '---------------------------------' 'Yellow'

# 1. Tools -------------------------------------------------------------------------------
Step 'Checking Git and Python'
Ensure-Tool 'Git' { [bool](Get-Command git -ErrorAction SilentlyContinue) } 'Git.Git'
Say ("Git: " + (git --version))
Ensure-Tool 'Python 3.11+' { [bool](Find-Python) } 'Python.Python.3.13'
$py = Find-Python
function Invoke-Py { & $py[0] @($py | Select-Object -Skip 1) @args }
Say ("Python: " + (Invoke-Py --version))

# 2. The repository ---------------------------------------------------------------------------
Step 'Getting the code'
$here = Split-Path -Parent $env:SETUP_SCRIPT
$inRepo = (Test-Path (Join-Path $here 'run.py')) -and (Test-Path (Join-Path $here '.gitmodules'))
if ($inRepo) {
    $root = $here
    Say "Using this copy: $root"
} else {
    $default = Join-Path $env:USERPROFILE 'Projects\bfme2-map-forge'
    $target = if ($env:SETUP_TARGET) { $env:SETUP_TARGET } else { Ask "Where should the code go? [Enter for $default]" '' }
    if (-not $target) { $target = $default }
    if (Test-Path (Join-Path $target 'run.py')) {
        Say "Already cloned at $target - updating it."
        $root = $target
        git -C $root pull --ff-only
    } else {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
        Say "Cloning $RepoUrl"
        Say '(The repo is private: if a GitHub sign-in window appears, log in with the account that was invited.)'
        git clone $RepoUrl $target
        if ($LASTEXITCODE -ne 0) { Fail 'the clone failed. Check you accepted the GitHub invite and signed in.' }
        $root = $target
    }
}
Set-Location $root

# Only the toolkit - not its own nested submodules (a game engine we don't use, gigabytes).
Step 'Fetching the map toolkit'
git submodule sync -- $Submodule | Out-Null
git submodule update --init -- $Submodule
if ($LASTEXITCODE -ne 0) { Fail 'could not fetch the toolkit submodule.' }

# Commit as yourself, with your GitHub noreply address if you like.
if (-not (git config user.email) -and -not $Auto) {
    Step 'Your Git identity (for commits)'
    Say 'Tip: use your GitHub "noreply" email (github.com > Settings > Emails) to keep your address private.'
    $name = Read-Host 'Your name or GitHub username'
    $mail = Read-Host 'Email for commits'
    if ($name) { git config user.name $name }
    if ($mail) { git config user.email $mail }
}

# 3. Python environment ---------------------------------------------------------------------------
Step 'Building the Python environment (first time: a few minutes)'
$venvPy = Join-Path $root 'local\winvenv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    Invoke-Py -m venv (Join-Path $root 'local\winvenv')
    if (-not (Test-Path $venvPy)) { Fail 'could not create local\winvenv.' }
}
& $venvPy -m pip install --quiet --upgrade pip
& $venvPy -m pip install --quiet -e . -e $Submodule
if ($LASTEXITCODE -ne 0) { Fail 'installing the Python packages failed (see above).' }
& $venvPy run.py --check
if ($LASTEXITCODE -ne 0) { Fail 'the app does not import cleanly (see above).' }

# 4. Game data ---------------------------------------------------------------------------------------
Step 'Reading your BFME2 game data (first time: about a minute)'
& $venvPy run.py --setup-only
while ($LASTEXITCODE -ne 0) {
    Say 'BFME2 was not found automatically.'
    $game = Ask 'Paste your BFME2 folder (the one with lotrbfme2.exe), or Enter to skip' ''
    if (-not $game) { Say 'Skipped - you can set it up later in the app.' 'Yellow'; break }
    Push-Location (Join-Path $root $Submodule)
    & $venvPy -m mapworkshop setup --game $game
    Pop-Location
    & $venvPy run.py --setup-only
}

# 5. Done -------------------------------------------------------------------------------------------
Step 'All set'
Say "Code:       $root"
Say 'Start app:  double-click "Launch BFME2 Map Companion.bat"'
Say 'Test:       local\winvenv\Scripts\python tools\smoke.py'
$run = Ask 'Run the quick smoke test now (about a minute)? [y/N]' 'n'
if ($run -match '^[yY]') { & $venvPy tools\smoke.py --quick }
$start = Ask 'Start the app now? [Y/n]' 'n'
if ($start -notmatch '^[nN]') { Start-Process -FilePath (Join-Path $root 'Launch BFME2 Map Companion.bat') -WorkingDirectory $root }
exit 0
