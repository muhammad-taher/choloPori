$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

Write-Host "=== CholoPori Windows Builder ===" -ForegroundColor Cyan

function Find-Python310Plus {
    $candidates = @(
        @{ Cmd = "python"; Args = @() },
        @{ Cmd = "py"; Args = @("-3") }
    )
    foreach ($c in $candidates) {
        $cmdObj = Get-Command $c.Cmd -ErrorAction SilentlyContinue
        if ($null -eq $cmdObj) { continue }
        try {
            & $c.Cmd @($c.Args + @("-c", "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)")) *> $null
            if ($LASTEXITCODE -eq 0) {
                return $c
            }
        } catch {
            continue
        }
    }
    return $null
}

$pyLauncher = Find-Python310Plus
if ($null -eq $pyLauncher) {
    Write-Error "Python 3.10+ was not found. Install Python from https://www.python.org/downloads/windows/ and check 'Add python.exe to PATH'."
    exit 1
}

$VenvDir = Join-Path $ScriptDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "[1/6] Creating virtual environment..."
    & $pyLauncher.Cmd @($pyLauncher.Args + @("-m", "venv", $VenvDir))
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Host "[1/6] Using existing virtual environment..."
}

Write-Host "[2/6] Installing dependencies (PySide6, PyInstaller, RapidOCR, faster-whisper)..."
& $VenvPython -m pip install --upgrade pip --quiet
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $VenvPython -m pip install -r (Join-Path $ScriptDir "requirements.txt") --quiet
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $VenvPython -m pip install -r (Join-Path $ScriptDir "packaging\windows\requirements-windows.txt") --quiet
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$prevPref = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $VenvPython -m pip install "rapidocr>=2.0.0" onnxruntime --quiet 2>&1 | Out-Null
$ocrExit = $LASTEXITCODE
if ($ocrExit -ne 0) {
    & $VenvPython -m pip install "rapidocr-onnxruntime>=1.3.0" --quiet 2>&1 | Out-Null
    $ocrExit = $LASTEXITCODE
}
$ErrorActionPreference = $prevPref
if ($ocrExit -eq 0) {
    Write-Host "    RapidOCR offline engine installed."
} else {
    Write-Host "    Optional RapidOCR skipped for this Python version; using built-in Windows 10/11 OCR instead." -ForegroundColor Yellow
}

Write-Host "[3/6] Generating Windows app icon (.ico & .png)..."
& $VenvPython (Join-Path $ScriptDir "packaging\generate_icon.py") --out (Join-Path $ScriptDir "build\icons")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[4/6] Building standalone CholoPori.exe bundle with PyInstaller..."
$DistBundle = Join-Path $ScriptDir "dist\CholoPori"
$PortableZip = Join-Path $ScriptDir "dist\CholoPori-Windows-Portable.zip"
$SetupExe = Join-Path $ScriptDir "dist\CholoPori-Setup.exe"

if (Test-Path $DistBundle) { Remove-Item $DistBundle -Recurse -Force }
if (Test-Path $PortableZip) { Remove-Item $PortableZip -Force }
if (Test-Path $SetupExe) { Remove-Item $SetupExe -Force }

& $VenvPython -m PyInstaller --noconfirm --clean (Join-Path $ScriptDir "packaging\windows\CholoPori.spec")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[5/6] Creating portable ZIP archive..."
Compress-Archive -Path $DistBundle -DestinationPath $PortableZip -Force

Write-Host "[6/6] Checking for Inno Setup 6 to build CholoPori-Setup.exe..."
$IsccCandidates = @(
    "ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)

$IsccExe = $null
foreach ($cand in $IsccCandidates) {
    $cmdFound = Get-Command $cand -ErrorAction SilentlyContinue
    if ($cmdFound) {
        $IsccExe = $cmdFound.Source
        break
    }
    if (Test-Path $cand) {
        $IsccExe = $cand
        break
    }
}

if ($IsccExe) {
    & $IsccExe (Join-Path $ScriptDir "packaging\windows\CholoPori.iss")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host ""
Write-Host "Build complete!" -ForegroundColor Green
Write-Host "  App folder:   $DistBundle\CholoPori.exe"
Write-Host "  Portable ZIP: $PortableZip"
if (Test-Path $SetupExe) {
    Write-Host "  Installer:    $SetupExe" -ForegroundColor Green
} else {
    Write-Host "  Installer:    (Optional) Install Inno Setup 6 and re-run to also generate CholoPori-Setup.exe" -ForegroundColor Yellow
}
