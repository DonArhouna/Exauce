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

# Journal des passages UI : un JSON Vitest + une ligne d'historique par suite,
# comme le fait deja pytest cote Backend (Backend/test-runs/history.jsonl).
$runStamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$uiHistory = "$root\Backend\test-runs\history-ui.jsonl"

function Write-UiRunRecord($suite, $jsonPath, $exitCode, $startedAt) {
    if (-not (Test-Path $jsonPath)) {
        Write-Host "$suite : rapport JSON absent ($jsonPath)" -ForegroundColor Yellow
        return
    }
    $raw = Get-Content $jsonPath -Raw
    if ([string]::IsNullOrWhiteSpace($raw)) {
        Write-Host "$suite : rapport JSON vide" -ForegroundColor Yellow
        return
    }
    $report = $raw | ConvertFrom-Json
    $failures = @()
    foreach ($file in @($report.testResults)) {
        foreach ($assertion in @($file.assertionResults)) {
            if ($assertion.status -eq 'failed') {
                $failures += [ordered]@{
                    nodeid = "$($file.name) > $($assertion.fullName)"
                    when = 'call'
                    message = [string]$assertion.failureMessages
                }
            }
        }
    }
    $record = [ordered]@{
        suite = $suite
        started_at = $startedAt
        exitstatus = [int]$exitCode
        collected = [int]$report.numTotalTests
        outcomes = [ordered]@{
            passed = [int]$report.numPassedTests
            failed = [int]$report.numFailedTests
            skipped = [int]$report.numPendingTests
        }
        failures = $failures
    }
    Add-Content -Path $uiHistory -Value ($record | ConvertTo-Json -Depth 5 -Compress) -Encoding utf8
    Write-Host "$suite : passage enregistre dans history-ui.jsonl" -ForegroundColor DarkGray
}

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
$r = & $py -m pytest -p no:time_machine 2>&1 | Tee-Object -Variable pytestOut
$pytestExit = $LASTEXITCODE
$last = ($pytestOut | Where-Object { $_ -match '\d+ (passed|failed)' } | Select-Object -Last 1)
if ($pytestExit -ne 0) { $backendFailed++ }
if ($last -match '(\d+) failed, (\d+) passed') {
    Write-Host "pytest : $($matches[1]) failed, $($matches[2]) passed" -ForegroundColor Yellow
} elseif ($last -match '(\d+) passed') {
    Write-Host "pytest : $($matches[1]) passed" -ForegroundColor Green
} else {
    Write-Host "pytest : résultat non parseable (code $pytestExit)" -ForegroundColor Red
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
$feStarted = (Get-Date).ToUniversalTime().ToString("o")
$feJson = "$root\Backend\test-runs\frontend-$runStamp.json"
$r = cmd /c "npx vitest run --reporter=default --reporter=json --outputFile.json=$feJson 2>&1" | Tee-Object -Variable feTestOut
$feExit = $LASTEXITCODE
Write-UiRunRecord "frontend" $feJson $feExit $feStarted
$last = ($feTestOut | Where-Object { $_ -match 'Tests\s+' } | Select-Object -Last 1)
if ($feExit -ne 0) { $frontendFailed++ }
if ($last -match 'Tests\s+(\d+) failed\s*\|?\s*(\d+) passed') {
    Write-Host "frontend tests : $($matches[1]) failed, $($matches[2]) passed" -ForegroundColor Yellow
} elseif ($last -match 'Tests\s+(\d+) passed') {
    Write-Host "frontend tests : $($matches[1]) passed" -ForegroundColor Green
} elseif ($feExit -eq 0) {
    Write-Host "frontend tests OK (voir sortie)" -ForegroundColor Green
} else {
    Write-Host "frontend tests en échec (code $feExit)" -ForegroundColor Red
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
$boStarted = (Get-Date).ToUniversalTime().ToString("o")
$boLog = "$root\Backend\test-runs\backoffice-tests.log"
$boJson = "$root\Backend\test-runs\backoffice-$runStamp.json"
$r = cmd /c "npx vitest run --reporter=default --reporter=json --outputFile.json=$boJson 2>&1" | Tee-Object -FilePath $boLog
$boExit = $LASTEXITCODE
Write-UiRunRecord "backoffice" $boJson $boExit $boStarted
$boTestOut = Get-Content $boLog -Encoding utf8
$last = ($boTestOut | Where-Object { $_ -match 'Tests\s+' } | Select-Object -Last 1)
if ($boExit -ne 0) { $backofficeFailed++ }
if ($last -match 'Tests\s+(\d+) failed\s*\|?\s*(\d+) passed') {
    Write-Host "backoffice tests : $($matches[1]) failed, $($matches[2]) passed" -ForegroundColor Yellow
} elseif ($last -match 'Tests\s+(\d+) passed') {
    Write-Host "backoffice tests : $($matches[1]) passed" -ForegroundColor Green
} elseif ($boExit -eq 0) {
    Write-Host "backoffice tests OK (voir sortie)" -ForegroundColor Green
} else {
    Write-Host "backoffice tests en échec (code $boExit)" -ForegroundColor Red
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
$r = cmd /c "npx --prefix Backoffice spectral lint Analyse/modelisation/docs/openapi.yaml --ruleset .spectral.yaml 2>&1"
if ($LASTEXITCODE -ne 0) {
    Write-Host "spectral lint en échec" -ForegroundColor Red
    $spectralFailed++
} else {
    Write-Host "spectral lint OK (0 erreur)" -ForegroundColor Green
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
