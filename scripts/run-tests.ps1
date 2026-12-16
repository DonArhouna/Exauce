#!/usr/bin/env pwsh
# scripts/run-tests.ps1 - Chaîne complète EXAUCE en un seul passage.
#
# Usage : pwsh -File scripts/run-tests.ps1 [-SkipRandom]
#
# Lance, dans l'ordre : Backend (ruff, mypy, pytest, puis trois passages
# pytest-randomly), Frontend (lint, tsc, test, build, audit), Backoffice
# (lint, tsc, test, build, audit), puis affiche les totaux. Rien n'est poussé.
#
# Si Docker répond, PostgreSQL et MailHog sont démarrés avant la suite ; seuls
# les services lancés par ce script sont arrêtés à la fin. Sinon les tests qui
# en dépendent sont sautés : le nombre de sauts est affiché, et un saut
# inattendu (services disponibles mais tests ignorés) est signalé en échec.

param(
    [switch]$SkipRandom
)

$ErrorActionPreference = "Continue"
$root = Resolve-Path "$PSScriptRoot\.."
Set-Location $root
New-Item -ItemType Directory -Force -Path "$root\Backend\test-runs" | Out-Null

$backendFailed = 0
$frontendFailed = 0
$backofficeFailed = 0
$spectralFailed = 0
$skippedTotal = 0
$unexpectedSkips = 0

# Journal des passages UI : un JSON Vitest + une ligne d'historique par suite,
# comme le fait déjà pytest côté Backend (Backend/test-runs/history.jsonl).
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
    Write-Host "$suite : passage enregistré dans history-ui.jsonl" -ForegroundColor DarkGray
    if ($report.numPendingTests -gt 0) {
        Write-Host "$suite : $($report.numPendingTests) test(s) sauté(s)" -ForegroundColor Yellow
    }
    return [int]$report.numPendingTests
}

function Test-Port($hostName, $port, $timeoutMs = 800) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $task = $client.ConnectAsync($hostName, $port)
        if (-not $task.Wait($timeoutMs)) { $client.Dispose(); return $false }
        $connected = $client.Connected
        $client.Dispose()
        return $connected
    } catch {
        return $false
    }
}

Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "  EXAUCE - chaîne complète en un seul passage  " -ForegroundColor Cyan
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host ""

# --------------------------------------------------- services locaux --------
# PostgreSQL et MailHog ne sont démarrés que si le démon Docker répond ; seuls
# les services lancés ici seront arrêtés à la fin (jamais ceux de l'utilisateur).
$compose = "$root\Backend\docker-compose.yml"
$dbPort = if ($env:EXAUCE_DB_PORT) { [int]$env:EXAUCE_DB_PORT } else { 55432 }
$dockerReady = $false
$startedServices = @()
$servicesExpected = $false

if (Get-Command docker -ErrorAction SilentlyContinue) {
    docker info *> $null
    $dockerReady = ($LASTEXITCODE -eq 0)
}

if ($dockerReady) {
    Write-Host "=== SERVICES LOCAUX (db, mailhog) ===" -ForegroundColor Cyan
    $running = @(docker compose -f $compose ps --services --status running 2>$null)
    foreach ($service in @('db', 'mailhog')) {
        if ($running -notcontains $service) {
            Write-Host "démarrage de $service" -ForegroundColor DarkGray
            docker compose -f $compose up -d $service *> $null
            if ($LASTEXITCODE -eq 0) { $startedServices += $service }
        }
    }
    # Attente bornée : PostgreSQL répond à pg_isready, MailHog accepte le SMTP.
    for ($i = 0; $i -lt 40; $i++) {
        docker compose -f $compose exec -T db pg_isready -U exauce -d exauce *> $null
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 1
    }
    for ($i = 0; $i -lt 40; $i++) {
        if (Test-Port "127.0.0.1" 1025) { break }
        Start-Sleep -Seconds 1
    }
    $dbUp = (Test-Port "127.0.0.1" $dbPort)
    $mailUp = (Test-Port "127.0.0.1" 1025)
    $servicesExpected = ($dbUp -and $mailUp)
    Write-Host "PostgreSQL (port $dbPort) : $(if ($dbUp) { 'prêt' } else { 'indisponible' }) - MailHog : $(if ($mailUp) { 'prêt' } else { 'indisponible' })"
    if ($servicesExpected) {
        # Base et MailHog attendus : un test qui en dépend doit échouer, pas sauter.
        $env:EXAUCE_REQUIRE_DB = "1"
        if (-not $env:EXAUCE_DATABASE_URL) {
            $env:EXAUCE_DATABASE_URL = "postgresql+asyncpg://exauce:exauce@localhost:$dbPort/exauce"
        }
    }
    Write-Host ""
} else {
    Write-Host "Docker indisponible : db et MailHog ne sont pas démarrés ;" -ForegroundColor Yellow
    Write-Host "les tests qui en dépendent seront sautés (comptés ci-dessous)." -ForegroundColor Yellow
    Write-Host ""
}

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
# La sortie complète est conservée : un échec doit rester diagnosticable après
# coup (`Backend/test-runs/backend-pytest-last.log`).
$pytestLog = "$root/Backend/test-runs/backend-pytest-last.log"
$r = & $py -m pytest 2>&1 | Tee-Object -FilePath $pytestLog
$pytestExit = $LASTEXITCODE
$pytestOut = Get-Content $pytestLog -Encoding utf8
$last = ($pytestOut | Where-Object { $_ -match '\d+ (passed|failed|skipped)' } | Select-Object -Last 1)
if ($pytestExit -ne 0) { $backendFailed++ }
$pytestSkipped = 0
if ($last -match '(\d+) skipped') { $pytestSkipped = [int]$matches[1] }
$skippedTotal += $pytestSkipped
if ($pytestSkipped -gt 0) {
    Write-Host "pytest : $pytestSkipped test(s) sauté(s)" -ForegroundColor Yellow
    if ($servicesExpected) {
        $unexpectedSkips += $pytestSkipped
        Write-Host "pytest : saut(s) inattendu(s) alors que db et MailHog sont prêts" -ForegroundColor Red
        $backendFailed++
    }
}
if ($last -match '(\d+) failed, (\d+) passed') {
    Write-Host "pytest : $($matches[1]) failed, $($matches[2]) passed" -ForegroundColor Yellow
} elseif ($last -match '(\d+) passed') {
    Write-Host "pytest : $($matches[1]) passed" -ForegroundColor Green
} else {
    Write-Host "pytest : résultat non parseable (code $pytestExit)" -ForegroundColor Red
    $backendFailed++
}

# Trois graines d'ordre d'exécution : un test dépendant de l'ordre (état
# partagé, moteur, horloge) change de camp quand l'ordre change.
if (-not $SkipRandom) {
    foreach ($seed in @(20261201, 7, 424242)) {
        Write-Host "-- pytest (pytest-randomly, graine $seed) --"
        $seedLog = "$root/Backend/test-runs/backend-pytest-seed-$seed.log"
        $r = & $py -m pytest -p randomly "--randomly-seed=$seed" 2>&1 |
            Tee-Object -FilePath $seedLog
        $seedExit = $LASTEXITCODE
        $seedOut = Get-Content $seedLog -Encoding utf8
        $seedLast = ($seedOut | Where-Object { $_ -match '\d+ (passed|failed|skipped)' } | Select-Object -Last 1)
        if ($seedExit -ne 0) {
            $backendFailed++
            Write-Host "graine ${seed} : ÉCHEC (code $seedExit)" -ForegroundColor Red
        } else {
            Write-Host "graine ${seed} : $seedLast" -ForegroundColor Green
        }
        if ($seedLast -match '(\d+) skipped') {
            $skippedTotal += [int]$matches[1]
            if ($servicesExpected) { $unexpectedSkips += [int]$matches[1] }
        }
    }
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
$feSkipped = Write-UiRunRecord "frontend" $feJson $feExit $feStarted
if ($null -ne $feSkipped) {
    $skippedTotal += [int]$feSkipped
    if ($servicesExpected -and $feExit -eq 0) { $unexpectedSkips += [int]$feSkipped }
}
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
$boSkipped = Write-UiRunRecord "backoffice" $boJson $boExit $boStarted
if ($null -ne $boSkipped) { $skippedTotal += [int]$boSkipped }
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

# ------------------------------------------------ arrêt de ce qu'on a lancé -
if ($startedServices.Count -gt 0) {
    Write-Host ""
    Write-Host "=== ARRÊT DES SERVICES LANCÉS PAR CE SCRIPT ===" -ForegroundColor Cyan
    foreach ($service in $startedServices) {
        docker compose -f $compose stop $service *> $null
        Write-Host "arrêt de $service" -ForegroundColor DarkGray
    }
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
Write-Host "Tests sautés : $skippedTotal (inattendus : $unexpectedSkips)"
$total = $backendFailed + $frontendFailed + $backofficeFailed + $spectralFailed
if ($total -eq 0) {
    Write-Host "CHAÎNE VERTE" -ForegroundColor Green
    exit 0
} else {
    Write-Host "CHAÎNE NON VERTE ($total échec(s))" -ForegroundColor Red
    exit 1
}
