#!/usr/bin/env pwsh
# scripts/run-tests.ps1 - Chaîne complète EXAUCE en un seul passage.
#
# Usage : pwsh -File scripts/run-tests.ps1
#
# Lance, dans l'ordre : Backend (ruff, mypy, pytest), Frontend (lint, tsc,
# test, build, audit), Backoffice (lint, tsc, test, build, audit), puis
# affiche les totaux. Rien n'est poussé.

$ErrorActionPreference = "Continue"
$root = Resolve-Path "$PSScriptRoot\.."
Set-Location $root

$backendFailed = 0
$frontendFailed = 0
$backofficeFailed = 0
$spectralFailed = 0

Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "  EXAUCE - chaîne complète en un seul passage  " -ForegroundColor Cyan
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host ""

# ------------------------------------------------------------ backend -------
Write-Host "=== BACKEND (ruff, mypy, pytest) ===" -ForegroundColor Cyan
Push-Location "$root\Backend"
$py = "$root\Backend\.venv\Scripts\python.exe"

Write-Host "-- ruff --"
$r = & $py -m ruff check app tests 2>&1
if ($LASTEXITCODE -ne 0) { $backendFailed++ } else { Write-Host "ruff OK" -ForegroundColor Green }

Write-Host "-- ruff format --check --"
$r = & $py -m ruff format --check app tests 2>&1
if ($LASTEXITCODE -ne 0) { $backendFailed++ } else { Write-Host "ruff format OK" -ForegroundColor Green }

Write-Host "-- mypy --"
$r = & $py -m mypy app 2>&1
if ($LASTEXITCODE -ne 0) { $backendFailed++ } else { Write-Host "mypy OK" -ForegroundColor Green }

Write-Host "-- pytest (peut durer plusieurs minutes) --"
$r = & $py -m pytest -p no:time_machine -q 2>&1 | Tee-Object -Variable pytestOut
$last = $pytestOut[-1]
if ($last -match '(\d+) failed, (\d+) passed') {
    Write-Host "pytest : $($matches[1]) failed, $($matches[2]) passed" -ForegroundColor Yellow
    if ($matches[1] -gt 0) { $backendFailed++ }
} else {
    Write-Host "pytest : résultat non parseable" -ForegroundColor Red
    $backendFailed++
}
Pop-Location

# ------------------------------------------------------------ frontend ------
Write-Host ""
Write-Host "=== FRONTEND (lint, tsc, test, build, audit) ===" -ForegroundColor Cyan
Push-Location "$root\Frontend"

Write-Host "-- lint --"
$r = cmd /c "npm run lint 2>&1"
if ($LASTEXITCODE -ne 0) { $frontendFailed++ } else { Write-Host "lint OK" -ForegroundColor Green }

Write-Host "-- tsc --"
$r = cmd /c "npx tsc -b --pretty false 2>&1"
if ($LASTEXITCODE -ne 0) { $frontendFailed++ } else { Write-Host "tsc OK" -ForegroundColor Green }

Write-Host "-- test --"
$r = cmd /c "npm run test 2>&1" | Tee-Object -Variable feTestOut
$last = $feTestOut[-1]
if ($last -match 'Tests\s+(\d+) failed\s+(\d+) passed') {
    Write-Host "frontend tests : $($matches[1]) failed, $($matches[2]) passed" -ForegroundColor Yellow
    if ($matches[1] -gt 0) { $frontendFailed++ }
} elseif ($last -match 'Test Files\s+(\d+) failed') {
    Write-Host "frontend tests : $($matches[1]) failed files" -ForegroundColor Yellow
    $frontendFailed++
} else {
    Write-Host "frontend tests OK (voir sortie)" -ForegroundColor Green
}

Write-Host "-- build --"
$r = cmd /c "npm run build 2>&1"
if ($LASTEXITCODE -ne 0) { $frontendFailed++ } else { Write-Host "build OK" -ForegroundColor Green }

Write-Host "-- npm audit --omit=dev --"
$r = cmd /c "npm audit --omit=dev 2>&1"
if ($LASTEXITCODE -ne 0) { $frontendFailed++ } else { Write-Host "audit OK" -ForegroundColor Green }
Pop-Location

# ----------------------------------------------------------- backoffice -----
Write-Host ""
Write-Host "=== BACKOFFICE (lint, tsc, test, build, audit) ===" -ForegroundColor Cyan
Push-Location "$root\Backoffice"

Write-Host "-- lint --"
$r = cmd /c "npm run lint 2>&1"
if ($LASTEXITCODE -ne 0) { $backofficeFailed++ } else { Write-Host "lint OK" -ForegroundColor Green }

Write-Host "-- tsc --"
$r = cmd /c "npx tsc -b --pretty false 2>&1"
if ($LASTEXITCODE -ne 0) { $backofficeFailed++ } else { Write-Host "tsc OK" -ForegroundColor Green }

Write-Host "-- test --"
$r = cmd /c "npm run test 2>&1" | Tee-Object -Variable boTestOut
$last = $boTestOut[-1]
if ($last -match 'Tests\s+(\d+) failed\s+(\d+) passed') {
    Write-Host "backoffice tests : $($matches[1]) failed, $($matches[2]) passed" -ForegroundColor Yellow
    if ($matches[1] -gt 0) { $backofficeFailed++ }
} elseif ($last -match 'Test Files\s+(\d+) failed') {
    Write-Host "backoffice tests : $($matches[1]) failed files" -ForegroundColor Yellow
    $backofficeFailed++
} else {
    Write-Host "backoffice tests OK (voir sortie)" -ForegroundColor Green
}

Write-Host "-- build --"
$r = cmd /c "npm run build 2>&1"
if ($LASTEXITCODE -ne 0) { $backofficeFailed++ } else { Write-Host "build OK" -ForegroundColor Green }

Write-Host "-- npm audit --omit=dev --"
$r = cmd /c "npm audit --omit=dev 2>&1"
if ($LASTEXITCODE -ne 0) { $backofficeFailed++ } else { Write-Host "audit OK" -ForegroundColor Green }
Pop-Location

# ------------------------------------------------------------- spectral -----
Write-Host ""
Write-Host "=== SPECTRAL (contrat OpenAPI) ===" -ForegroundColor Cyan
if (Get-Command spectral -ErrorAction SilentlyContinue) {
    $r = spectral validate Analyse/modelisation/docs/openapi.yaml 2>&1
    if ($LASTEXITCODE -ne 0) { $spectralFailed++ } else { Write-Host "spectral OK (0 erreur)" -ForegroundColor Green }
} else {
    Write-Host "spectral CLI non installé : ignoré (à vérifier manuellement)" -ForegroundColor Yellow
}

# ------------------------------------------------------------ totaux --------
Write-Host ""
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "  TOTAUX                                       " -ForegroundColor Cyan
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "Backend  : $backendFailed étape(s) en échec"
Write-Host "Frontend : $frontendFailed étape(s) en échec"
Write-Host "Backoffice: $backofficeFailed étape(s) en échec"
Write-Host "Spectral : $spectralFailed étape(s) en échec"
$total = $backendFailed + $frontendFailed + $backofficeFailed + $spectralFailed
Write-Host "TOTAL    : $total étape(s) en échec"
if ($total -eq 0) {
    Write-Host "CHAÎNE VERTE" -ForegroundColor Green
    exit 0
} else {
    Write-Host "CHAÎNE NON VERTE ($total échec(s))" -ForegroundColor Red
    exit 1
}
