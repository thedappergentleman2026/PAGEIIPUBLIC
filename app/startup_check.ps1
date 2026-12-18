# Start-up check for the Social Content App (Windows PowerShell 5.1 or newer).
# Run by "Start App.bat" on the first start, and again after the app fails to open.
# Checks: Python 3.10+, pip, the app's packages (requirements.txt) and Ollama.
# Nothing is downloaded or installed unless the user says Yes.
# Exit code 0 = ready (user\setup-ok.txt holds the Python to use). 1 = not ready: the app closes.
# To run it again by hand: delete user\setup-ok.txt, then open the app.

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$Marker = Join-Path $Root "user\setup-ok.txt"
$Requirements = Join-Path $Root "requirements.txt"
$MinPython = [version]"3.10"
$Title = "Social Content App: start-up check"
# pip name -> the name Python imports
$Packages = [ordered]@{ "pywebview" = "webview"; "requests" = "requests"; "pillow" = "PIL"; "imageio-ffmpeg" = "imageio_ffmpeg" }

$ByHand = "To install them yourself:`n" +
  "- Python: https://www.python.org/downloads/ (tick 'Add python.exe to PATH')`n" +
  "- Ollama: https://ollama.com/download`n" +
  "- The app's packages: in PowerShell, in the Social folder: python -m pip install -r requirements.txt`n`n" +
  "Then open the app again."

Add-Type -AssemblyName System.Windows.Forms

function Ask($text) {
  return ([System.Windows.Forms.MessageBox]::Show($text, $Title, "YesNo", "Question") -eq "Yes")
}

function Close-App($text) {
  Write-Host $text
  [System.Windows.Forms.MessageBox]::Show($text, $Title, "OK", "Warning") | Out-Null
  exit 1
}

function Update-PathFromWindows {
  # programs installed just now add themselves to PATH; this window only sees that after a refresh
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}

function Test-Python($exe, $rest) {
  # returns @{Path; Version} when this command runs a real Python that is new enough, else $null
  if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $null }
  try {
    $out = & $exe @rest -c "import sys; print(sys.executable); print('%d.%d' % sys.version_info[:2])" 2>$null
  } catch { return $null }
  if ($LASTEXITCODE -ne 0 -or $null -eq $out -or @($out).Count -lt 2) { return $null }
  $lines = @($out)
  try { $ver = [version]($lines[1].Trim()) } catch { return $null }
  $path = $lines[0].Trim()
  if ($ver -ge $MinPython -and (Test-Path $path)) { return @{ Path = $path; Version = $ver } }
  return $null
}

function Find-Python {
  $found = Test-Python "python" @()
  if ($found) { return $found }
  $found = Test-Python "py" @("-3")
  if ($found) { return $found }
  $folder = Join-Path $env:LOCALAPPDATA "Programs\Python"
  if (Test-Path $folder) {
    foreach ($dir in (Get-ChildItem $folder -Directory -Filter "Python3*" | Sort-Object Name -Descending)) {
      $found = Test-Python (Join-Path $dir.FullName "python.exe") @()
      if ($found) { return $found }
    }
  }
  return $null
}

function Test-Pip($py) {
  & $py -m pip --version 2>$null | Out-Null
  return ($LASTEXITCODE -eq 0)
}

function Get-MissingPackages($py) {
  $missing = @()
  foreach ($name in $Packages.Keys) {
    & $py -c ("import " + $Packages[$name]) 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { $missing += $name }
  }
  return $missing
}

function Test-Ollama {
  if (Get-Command "ollama" -ErrorAction SilentlyContinue) { return $true }
  return (Test-Path (Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"))
}

# ---------- what is missing ----------
New-Item -ItemType Directory -Force (Split-Path $Marker) | Out-Null
Write-Host "Checking what the Social Content App needs..."
$python = Find-Python
$pipOk = $false
$missingPackages = @($Packages.Keys)
if ($python) {
  Write-Host ("Python " + $python.Version + ": " + $python.Path)
  $pipOk = Test-Pip $python.Path
  if ($pipOk) { $missingPackages = @(Get-MissingPackages $python.Path) }
}
$ollamaOk = Test-Ollama

$need = @()
if (-not $python) { $need += "- Python (the language the app is written in). pip comes with it." }
elseif (-not $pipOk) { $need += "- pip (installs the app's packages; it comes with Python, nothing to download)" }
if ($missingPackages.Count -gt 0) { $need += ("- The app's packages: " + ($missingPackages -join ", ")) }
if (-not $ollamaOk) { $need += "- Ollama (runs the AI model on this computer)" }

if ($need.Count -eq 0) {
  [IO.File]::WriteAllText($Marker, $python.Path)
  Write-Host "Everything is there. Opening the app..."
  exit 0
}

# ---------- ask first ----------
$text = "The app needs these to work, and they aren't on this computer yet:`n`n" + ($need -join "`n") + "`n`n" +
  "Download and install them now?`n`n" +
  "Python and Ollama come from their official sources through winget (Windows' own installer). " +
  "The packages come from the Python Package Index through pip."
if (-not (Ask $text)) {
  Close-App ("The app can't work without these, so it will close now.`n`n" + $ByHand)
}

$needsWinget = (-not $python) -or (-not $ollamaOk)
if ($needsWinget -and -not (Get-Command "winget" -ErrorAction SilentlyContinue)) {
  Close-App ("winget (Windows' own installer) isn't on this computer, so the app can't install these for you. It will close now.`n`n" + $ByHand)
}

# ---------- install, checking each one afterwards ----------
if (-not $python) {
  Write-Host "Installing Python..."
  winget install --id Python.Python.3.13 -e --source winget --accept-package-agreements --accept-source-agreements --override "/passive InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_launcher=1"
  Update-PathFromWindows
  $python = Find-Python
  if (-not $python) { Close-App ("Python could not be installed, so the app will close now.`n`n" + $ByHand) }
  $pipOk = Test-Pip $python.Path
}

if (-not $pipOk) {
  Write-Host "Setting up pip..."
  & $python.Path -m ensurepip --upgrade
  if (-not (Test-Pip $python.Path)) { Close-App ("pip could not be set up, so the app will close now.`n`n" + $ByHand) }
}

if (@(Get-MissingPackages $python.Path).Count -gt 0) {
  Write-Host "Installing the app's packages..."
  & $python.Path -m pip install -r $Requirements
  $still = @(Get-MissingPackages $python.Path)
  if ($still.Count -gt 0) {
    Close-App ("These packages could not be installed: " + ($still -join ", ") + ". The app will close now.`n`n" + $ByHand)
  }
}

$ollamaNew = $false
if (-not $ollamaOk) {
  Write-Host "Installing Ollama..."
  winget install --id Ollama.Ollama -e --source winget --accept-package-agreements --accept-source-agreements
  Update-PathFromWindows
  if (-not (Test-Ollama)) { Close-App ("Ollama could not be installed, so the app will close now.`n`n" + $ByHand) }
  $ollamaNew = $true
}

[IO.File]::WriteAllText($Marker, $python.Path)
if ($ollamaNew) {
  [System.Windows.Forms.MessageBox]::Show("All set. Ollama has no AI model yet: in the app, Settings shows how to add one.",
    $Title, "OK", "Information") | Out-Null
}
Write-Host "All set. Opening the app..."
exit 0
