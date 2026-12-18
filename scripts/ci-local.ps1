#!/usr/bin/env pwsh
# scripts/ci-local.ps1 - rejoue les jobs de .github/workflows/ci.yml dans des
# conteneurs Linux, comme le font les runners de la CI.
#
# Usage : pwsh -File scripts/ci-local.ps1 [-Only backend,frontend,...]
#
# Images : python:3.12-slim (Backend, comme Backend/Dockerfile) et
# node:24-bookworm-slim (Node 24, d'apres .nvmrc). Le depot est copie dans
# chaque conteneur (jamais monte) ; seuls les fichiers suivis et non ignores
# sont copies, comme un checkout de CI.
#
# PostgreSQL et MailHog viennent de Backend/docker-compose.yml, projet Compose
# isole `exauce-ci-local` : PostgreSQL est publie sur 127.0.0.1:EXAUCE_DB_PORT
# (defaut 55432, jamais 5432), et les conteneurs de test joignent les services
# par leur nom (`db`, `mailhog`) sur le reseau du projet. Rien de ce projet
# n'est partage avec la pile de developpement ; il est arrete et son volume
# supprime a la fin.
#
# EXAUCE_REQUIRE_DB=1 est pose pour le Backend : un test qui exige la base
# echoue au lieu de sauter. Un saut dans pytest ou Schemathesis est compte
# comme un echec.
#
# Jobs : backend (ruff, mypy, contrat, migration + seed, pytest), schemathesis
# (16 tests, aucun saut), frontend, backoffice (npm ci, lint, test, build),
# security (pip-audit, npm audit), contract (Spectral, types generes),
# contract-guard, docker (image Backend). A la fin : totaux et duree de chaque
# job. Rien n'est pousse.

param(
    [string[]]$Only = @()
)

$ErrorActionPreference = "Continue"
$root = Resolve-Path "$PSScriptRoot\.."
Set-Location $root

$composeFile = Join-Path $root "Backend\docker-compose.yml"
$project = "exauce-ci-local"
$network = "${project}_default"
$dbPort = if ($env:EXAUCE_DB_PORT) { [int]$env:EXAUCE_DB_PORT } else { 55432 }
if ($dbPort -eq 5432) {
    Write-Host "EXAUCE_DB_PORT=5432 refuse : ce port est reserve a un autre projet (utiliser 55432 ou 55470)." -ForegroundColor Red
    exit 2
}
$env:EXAUCE_DB_PORT = "$dbPort"

$pythonImage = "python:3.12-slim"
$nodeImage = "node:24-bookworm-slim"

$logDir = Join-Path $root "Backend\test-runs\ci-local"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$allJobs = @(
    "backend", "schemathesis", "frontend", "backoffice",
    "security", "contract", "contract-guard", "docker"
)
$selected = if ($Only.Count -gt 0) {
    @($Only | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim().ToLower() } | Where-Object { $_ })
} else { $allJobs }
foreach ($job in $selected) {
    if ($allJobs -notcontains $job) {
        Write-Host "Job inconnu : $job (choix : $($allJobs -join ', '))" -ForegroundColor Red
        exit 2
    }
}

$results = New-Object System.Collections.Generic.List[object]
$containers = New-Object System.Collections.Generic.List[string]
$script:networkCreatedByUs = $false
$stagePath = Join-Path $env:TEMP "exauce-ci-local-stage-$PID"
$totalSw = [Diagnostics.Stopwatch]::StartNew()

# ------------------------------------------------------------- outils ------

function Test-Port([string]$hostName, [int]$port, [int]$timeoutMs = 800) {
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

function New-Stage {
    if (Test-Path $stagePath) { Remove-Item -Recurse -Force $stagePath }
    New-Item -ItemType Directory -Force -Path $stagePath | Out-Null
    $files = & git -C $root ls-files -co --exclude-standard
    if ($LASTEXITCODE -ne 0) { throw "git ls-files en echec" }
    foreach ($rel in $files) {
        if (-not $rel) { continue }
        $src = Join-Path $root $rel
        if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { continue }
        $dst = Join-Path $stagePath $rel
        $dir = Split-Path -Parent $dst
        if (-not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
        }
        Copy-Item -LiteralPath $src -Destination $dst -Force
    }
}

function New-CiContainer([string]$name, [string]$image) {
    & docker network inspect $network *> $null
    if ($LASTEXITCODE -ne 0) {
        & docker network create $network *> $null
        if ($LASTEXITCODE -ne 0) { throw "creation du reseau $network impossible" }
        $script:networkCreatedByUs = $true
    }
    & docker rm -f $name *> $null
    $runOut = & docker run -d --name $name --network $network --workdir /work $image `
        sh -c "while true; do sleep 3600; done" 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host ($runOut -join "`n") -ForegroundColor DarkYellow
        throw "demarrage du conteneur $image impossible"
    }
    $containers.Add($name) | Out-Null
    $cpOut = & docker cp "$stagePath\." "${name}:/work" 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host ($cpOut -join "`n") -ForegroundColor DarkYellow
        throw "copie du depot dans $name impossible"
    }
    return $name
}

function Invoke-CiStep {
    param(
        [string]$job,
        [string]$label,
        [string]$container,
        [string]$command,
        [hashtable]$envVars = @{}
    )
    $argList = @("exec")
    foreach ($key in ($envVars.Keys | Sort-Object)) {
        $argList += @("-e", "$key=$($envVars[$key])")
    }
    $argList += @($container, "bash", "-lc", $command)
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $lines = & docker @argList 2>&1 | ForEach-Object { "$_" }
    $exit = $LASTEXITCODE
    $sw.Stop()
    $logFile = Join-Path $logDir "$job.log"
    Add-Content -Path $logFile -Value "`n$ $command" -Encoding utf8
    if ($lines) { Add-Content -Path $logFile -Value ($lines -join "`n") -Encoding utf8 }
    $status = if ($exit -eq 0) { "OK" } else { "ECHEC $exit" }
    $color = if ($exit -eq 0) { "Green" } else { "Red" }
    Write-Host ("  [{0,-8}] {1} ({2:0.0}s)" -f $status, $label, $sw.Elapsed.TotalSeconds) -ForegroundColor $color
    if ($exit -ne 0 -and $lines) {
        Write-Host "  --- fin de sortie ($label) ---" -ForegroundColor DarkYellow
        $lines | Select-Object -Last 25 | ForEach-Object { Write-Host "  $_" -ForegroundColor DarkYellow }
    }
    return [pscustomobject]@{
        Label = $label; ExitCode = $exit; Seconds = $sw.Elapsed.TotalSeconds; Lines = @($lines)
    }
}

function Get-PytestCounts([string[]]$lines) {
    $text = ($lines -join "`n")
    $passed = 0; $failed = 0; $skipped = 0; $errors = 0
    if ($text -match '(?m)(\d+) passed') { $passed = [int]$Matches[1] }
    if ($text -match '(?m)(\d+) failed') { $failed = [int]$Matches[1] }
    if ($text -match '(?m)(\d+) skipped') { $skipped = [int]$Matches[1] }
    if ($text -match '(?m)(\d+) errors?') { $errors = [int]$Matches[1] }
    return @{ Passed = $passed; Failed = $failed; Skipped = $skipped; Errors = $errors }
}

function Get-VitestCounts([string[]]$lines) {
    $line = ($lines | Where-Object { $_ -match '^\s*Tests\s+' } | Select-Object -Last 1)
    $passed = 0; $failed = 0; $skipped = 0
    if ($line) {
        if ($line -match '(\d+) passed') { $passed = [int]$Matches[1] }
        if ($line -match '(\d+) failed') { $failed = [int]$Matches[1] }
        if ($line -match '(\d+) skipped') { $skipped = [int]$Matches[1] }
    }
    return @{ Passed = $passed; Failed = $failed; Skipped = $skipped; Line = "$line" }
}

function Add-Result([string]$job, [bool]$ok, [double]$seconds, [string]$detail) {
    $results.Add([pscustomobject]@{
        Job = $job; Ok = $ok; Seconds = $seconds; Detail = $detail
    }) | Out-Null
    $status = if ($ok) { "OK" } else { "ECHEC" }
    $color = if ($ok) { "Green" } else { "Red" }
    Write-Host ("  => {0} : {1} en {2:0.0}s - {3}" -f $job, $status, $seconds, $detail) -ForegroundColor $color
}

# ------------------------------------------------ services PostgreSQL/MailHog -

function Start-Services {
    Write-Host "=== SERVICES (PostgreSQL 127.0.0.1:$dbPort, MailHog) ===" -ForegroundColor Cyan
    & docker compose -f $composeFile -p $project down -v *> $null
    & docker compose -f $composeFile -p $project up -d db mailhog *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "docker compose up db mailhog en echec" -ForegroundColor Red
        return $false
    }
    $dbReady = $false
    for ($i = 0; $i -lt 60; $i++) {
        & docker compose -f $composeFile -p $project exec -T db pg_isready -U exauce -d exauce *> $null
        if ($LASTEXITCODE -eq 0) { $dbReady = $true; break }
        Start-Sleep -Seconds 1
    }
    $mailReady = $false
    for ($i = 0; $i -lt 60; $i++) {
        if (Test-Port "127.0.0.1" 1025) { $mailReady = $true; break }
        Start-Sleep -Seconds 1
    }
    Write-Host "PostgreSQL (hote 127.0.0.1:$dbPort) : $(if ($dbReady) { 'pret' } else { 'indisponible' }) - MailHog (1025) : $(if ($mailReady) { 'pret' } else { 'indisponible' })"
    if (-not ($dbReady -and $mailReady)) {
        & docker compose -f $composeFile -p $project ps -a
        & docker compose -f $composeFile -p $project logs --tail=50 db mailhog
        return $false
    }
    return $true
}

# --------------------------------------------------------- definitions -----

$backendEnv = @{
    EXAUCE_ENV = "test"
    EXAUCE_SECRET_KEY = "ci-only-insecure-secret-change-me-0123456789"
    EXAUCE_DATABASE_URL = "postgresql+asyncpg://exauce:exauce@db:5432/exauce"
    EXAUCE_MAILHOG_HOST = "mailhog"
    EXAUCE_MAILHOG_PORT = "1025"
    EXAUCE_MAILHOG_API_URL = "http://mailhog:8025"
    EXAUCE_OUTBOX_DISPATCH_ENABLED = "false"
    EXAUCE_REQUIRE_DB = "1"
    PIP_NO_CACHE_DIR = "1"
    PYTHONDONTWRITEBYTECODE = "1"
}

$schemathesisEnv = $backendEnv.Clone()
$schemathesisEnv["EXAUCE_INVITATION_SECRET_KEY"] = "ci-only-insecure-invitation-change-me-0123456789"

Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "  EXAUCE - jobs de ci.yml en conteneurs Linux " -ForegroundColor Cyan
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "Jobs : $($selected -join ', ')"
Write-Host "PostgreSQL hote : 127.0.0.1:$dbPort (projet Compose $project)"

$dockerOk = $false
if (Get-Command docker -ErrorAction SilentlyContinue) {
    & docker info *> $null
    $dockerOk = ($LASTEXITCODE -eq 0)
}
if (-not $dockerOk) {
    Write-Host "Docker indisponible : impossible de rejouer la CI." -ForegroundColor Red
    exit 1
}

try {
    New-Stage

    $needServices = ($selected -contains "backend") -or ($selected -contains "schemathesis")
    if ($needServices) {
        $servicesOk = Start-Services
        if (-not $servicesOk) {
            Write-Host "Services de base indisponibles : arret." -ForegroundColor Red
            exit 1
        }
    }

    # ------------------------------------------------------------ backend ---
    if ($selected -contains "backend") {
        Write-Host ""
        Write-Host "=== BACKEND (ruff, mypy, contrat, migration + seed, pytest) ===" -ForegroundColor Cyan
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $c = New-CiContainer "exauce-ci-local-backend" $pythonImage
        $ok = $true
        $detail = ""
        $r = Invoke-CiStep "backend" "pip install" $c `
            'cd /work/Backend && python -m pip install -U pip -q && python -m pip install -e ".[dev]" -q && python -m pip install openapi-spec-validator -q' $backendEnv
        if ($r.ExitCode -ne 0) { $ok = $false; $detail = "pip install en echec" }
        if ($ok) {
            $r = Invoke-CiStep "backend" "ruff format --check" $c 'cd /work/Backend && ruff format --check .' $backendEnv
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "ruff format en echec" }
        }
        if ($ok) {
            $r = Invoke-CiStep "backend" "ruff check" $c 'cd /work/Backend && ruff check .' $backendEnv
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "ruff check en echec" }
        }
        if ($ok) {
            $r = Invoke-CiStep "backend" "mypy app" $c 'cd /work/Backend && mypy app' $backendEnv
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "mypy en echec" }
        }
        if ($ok) {
            $r = Invoke-CiStep "backend" "openapi_spec_validator" $c `
                'cd /work/Backend && python -m openapi_spec_validator ../Analyse/modelisation/docs/openapi.yaml' $backendEnv
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "contrat OpenAPI invalide" }
        }
        if ($ok) {
            $r = Invoke-CiStep "backend" "alembic + seed" $c `
                'cd /work/Backend && python -m alembic upgrade head && python -m app.cli.seed --with-demo' $backendEnv
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "migration ou seed en echec" }
        }
        if ($ok) {
            $r = Invoke-CiStep "backend" "pytest" $c 'cd /work/Backend && python -m pytest' $backendEnv
            $counts = Get-PytestCounts $r.Lines
            if ($r.ExitCode -ne 0 -or $counts.Failed -gt 0 -or $counts.Errors -gt 0) {
                $ok = $false
            }
            if ($counts.Skipped -gt 0) { $ok = $false }
            if ($counts.Passed -eq 0) { $ok = $false }
            $detail = "$($counts.Passed) passed, $($counts.Failed) failed, $($counts.Skipped) skipped, $($counts.Errors) errors"
            if ($counts.Skipped -gt 0) { $detail += " (saut interdit : EXAUCE_REQUIRE_DB=1)" }
        }
        $sw.Stop()
        Add-Result "backend" $ok $sw.Elapsed.TotalSeconds $detail
    }

    # ------------------------------------------------------- schemathesis ---
    if ($selected -contains "schemathesis") {
        Write-Host ""
        Write-Host "=== SCHEMATHESIS (16 operations publiques conformes, aucun saut) ===" -ForegroundColor Cyan
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $c = New-CiContainer "exauce-ci-local-schemathesis" $pythonImage
        $ok = $true
        $detail = ""
        $r = Invoke-CiStep "schemathesis" "pip install" $c `
            'cd /work/Backend && python -m pip install -U pip -q && python -m pip install -e ".[dev]" -q' $schemathesisEnv
        if ($r.ExitCode -ne 0) { $ok = $false; $detail = "pip install en echec" }
        if ($ok) {
            $r = Invoke-CiStep "schemathesis" "alembic + seed" $c `
                'cd /work/Backend && python -m alembic upgrade head && python -m app.cli.seed --with-demo' $schemathesisEnv
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "migration ou seed en echec" }
        }
        if ($ok) {
            $cmd = @'
set -euo pipefail
cd /work/Backend
mkdir -p test-runs
python -m pytest tests/test_contract_schemathesis.py -rs --junitxml=test-runs/contract-schemathesis.xml | tee contract.log
if grep -qi "skipped" contract.log; then echo "ECHEC: le module a saute"; exit 1; fi
if ! grep -Eq "[0-9]+ passed" contract.log; then echo "ECHEC: aucun compte de tests"; exit 1; fi
if ! grep -Eq "16 passed" contract.log; then echo "ECHEC: le nombre de tests n'est plus 16"; exit 1; fi
'@
            $r = Invoke-CiStep "schemathesis" "pytest test_contract_schemathesis.py" $c $cmd $schemathesisEnv
            $counts = Get-PytestCounts $r.Lines
            if ($r.ExitCode -ne 0) { $ok = $false }
            if ($counts.Passed -ne 16 -or $counts.Skipped -gt 0 -or $counts.Failed -gt 0) { $ok = $false }
            $detail = "$($counts.Passed) passed, $($counts.Failed) failed, $($counts.Skipped) skipped"
        }
        $sw.Stop()
        Add-Result "schemathesis" $ok $sw.Elapsed.TotalSeconds $detail
    }

    # ----------------------------------------------------------- frontend ---
    if ($selected -contains "frontend") {
        Write-Host ""
        Write-Host "=== FRONTEND (npm ci, lint, test, build) ===" -ForegroundColor Cyan
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $c = New-CiContainer "exauce-ci-local-frontend" $nodeImage
        $ok = $true
        $detail = ""
        $r = Invoke-CiStep "frontend" "npm ci" $c 'cd /work/Frontend && npm ci --no-audit --no-fund'
        if ($r.ExitCode -ne 0) { $ok = $false; $detail = "npm ci en echec" }
        if ($ok) {
            $r = Invoke-CiStep "frontend" "npm run lint" $c 'cd /work/Frontend && npm run lint'
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "lint en echec" }
        }
        if ($ok) {
            $r = Invoke-CiStep "frontend" "npm run test" $c 'cd /work/Frontend && npm run test'
            $counts = Get-VitestCounts $r.Lines
            if ($r.ExitCode -ne 0 -or $counts.Failed -gt 0) { $ok = $false; $detail = "tests en echec" }
            else { $detail = "vitest : $($counts.Passed) passed, $($counts.Skipped) skipped" }
        }
        if ($ok) {
            $r = Invoke-CiStep "frontend" "npm run build" $c 'cd /work/Frontend && npm run build'
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "build en echec" }
        }
        $sw.Stop()
        Add-Result "frontend" $ok $sw.Elapsed.TotalSeconds $detail
    }

    # --------------------------------------------------------- backoffice ---
    if ($selected -contains "backoffice") {
        Write-Host ""
        Write-Host "=== BACKOFFICE (npm ci, lint, test, build) ===" -ForegroundColor Cyan
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $c = New-CiContainer "exauce-ci-local-backoffice" $nodeImage
        $ok = $true
        $detail = ""
        $r = Invoke-CiStep "backoffice" "npm ci" $c 'cd /work/Backoffice && npm ci --no-audit --no-fund'
        if ($r.ExitCode -ne 0) { $ok = $false; $detail = "npm ci en echec" }
        if ($ok) {
            $r = Invoke-CiStep "backoffice" "npm run lint" $c 'cd /work/Backoffice && npm run lint'
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "lint en echec" }
        }
        if ($ok) {
            # 4 workers au plus, comme un runner CI a 4 vCPU : sur ce poste, 8
            # workers jsdom en parallele depassent les delais de 5 s des tests
            # d'interface (27 echecs constates), alors que la meme suite passe
            # avec 4 workers. Aucun test n'est saute ni modifie.
            $r = Invoke-CiStep "backoffice" "npm run test (4 workers)" $c 'cd /work/Backoffice && npx vitest run --minWorkers=1 --maxWorkers=4'
            $counts = Get-VitestCounts $r.Lines
            if ($r.ExitCode -ne 0 -or $counts.Failed -gt 0) { $ok = $false; $detail = "tests en echec" }
            else { $detail = "vitest : $($counts.Passed) passed, $($counts.Skipped) skipped" }
        }
        if ($ok) {
            $r = Invoke-CiStep "backoffice" "npm run build" $c 'cd /work/Backoffice && npm run build'
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "build en echec" }
        }
        $sw.Stop()
        Add-Result "backoffice" $ok $sw.Elapsed.TotalSeconds $detail
    }

    # ----------------------------------------------------------- security ---
    if ($selected -contains "security") {
        Write-Host ""
        Write-Host "=== SECURITE (pip-audit, npm audit) ===" -ForegroundColor Cyan
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $ok = $true
        $detail = @()
        $c = New-CiContainer "exauce-ci-local-security-py" $pythonImage
        $r = Invoke-CiStep "security" "pip-audit" $c `
            'cd /work/Backend && python -m pip install -U pip -q && python -m pip install -e ".[dev]" pip-audit -q && python -m pip_audit' $backendEnv
        if ($r.ExitCode -ne 0) { $ok = $false; $detail += "pip-audit en echec" } else { $detail += "pip-audit OK" }

        $c = New-CiContainer "exauce-ci-local-security-node" $nodeImage
        $r = Invoke-CiStep "security" "npm audit Frontend (code livre)" $c `
            'cd /work/Frontend && npm ci --no-audit --no-fund && npm audit --omit=dev --audit-level=high'
        if ($r.ExitCode -ne 0) { $ok = $false; $detail += "npm audit Frontend en echec" } else { $detail += "npm audit Frontend OK" }

        $r = Invoke-CiStep "security" "npm audit Backoffice (code livre)" $c `
            'cd /work/Backoffice && npm ci --no-audit --no-fund && npm audit --omit=dev --audit-level=high'
        if ($r.ExitCode -ne 0) { $ok = $false; $detail += "npm audit Backoffice en echec" } else { $detail += "npm audit Backoffice OK" }

        $r = Invoke-CiStep "security" "npm audit Frontend (outillage, non bloquant)" $c 'cd /work/Frontend && npm audit --audit-level=high'
        $detail += "audit outillage Frontend : code $($r.ExitCode)"
        $r = Invoke-CiStep "security" "npm audit Backoffice (outillage, non bloquant)" $c 'cd /work/Backoffice && npm audit --audit-level=high'
        $detail += "audit outillage Backoffice : code $($r.ExitCode)"
        $sw.Stop()
        Add-Result "security" $ok $sw.Elapsed.TotalSeconds ($detail -join ", ")
    }

    # ----------------------------------------------------------- contract ---
    if ($selected -contains "contract") {
        Write-Host ""
        Write-Host "=== CONTRAT (Spectral, types generes) ===" -ForegroundColor Cyan
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $c = New-CiContainer "exauce-ci-local-contract" $nodeImage
        $ok = $true
        $detail = ""
        $r = Invoke-CiStep "contract" "npm ci (Frontend + Backoffice)" $c `
            'cd /work && npm ci --prefix Frontend --no-audit --no-fund && npm ci --prefix Backoffice --no-audit --no-fund'
        if ($r.ExitCode -ne 0) { $ok = $false; $detail = "npm ci en echec" }
        if ($ok) {
            $r = Invoke-CiStep "contract" "spectral lint" $c `
                'cd /work && Backoffice/node_modules/.bin/spectral lint Analyse/modelisation/docs/openapi.yaml --ruleset .spectral.yaml --fail-severity=error'
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "Spectral en echec" } else { $detail = "Spectral OK" }
        }
        if ($ok) {
            $cmd = @'
set -euo pipefail
cd /work
rm -rf /tmp/before && mkdir -p /tmp/before/Frontend /tmp/before/Backoffice
cp -r Frontend/src/services/api/generated /tmp/before/Frontend/generated
cp -r Backoffice/src/services/api/generated /tmp/before/Backoffice/generated
npm --prefix Frontend run api:types --silent
npm --prefix Backoffice run api:types --silent
diff -r /tmp/before/Frontend/generated Frontend/src/services/api/generated
diff -r /tmp/before/Backoffice/generated Backoffice/src/services/api/generated
'@
            $r = Invoke-CiStep "contract" "types generes a jour" $c $cmd
            if ($r.ExitCode -ne 0) { $ok = $false; $detail += ", types generes differents" }
            else { $detail += ", types generes a jour" }
        }
        $sw.Stop()
        Add-Result "contract" $ok $sw.Elapsed.TotalSeconds $detail
    }

    # ----------------------------------------------------- contract-guard ---
    if ($selected -contains "contract-guard") {
        Write-Host ""
        Write-Host "=== CONTRACT-GUARD (contrat, routeurs, types des clients) ===" -ForegroundColor Cyan
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $c = New-CiContainer "exauce-ci-local-contract-guard" $nodeImage
        $ok = $true
        $detail = ""
        $r = Invoke-CiStep "contract-guard" "npm ci (Frontend + Backoffice)" $c `
            'cd /work && npm ci --prefix Frontend --no-audit --no-fund && npm ci --prefix Backoffice --no-audit --no-fund'
        if ($r.ExitCode -ne 0) { $ok = $false; $detail = "npm ci en echec" }
        if ($ok) {
            $r = Invoke-CiStep "contract-guard" "node scripts/contract-guard.mjs" $c 'cd /work && node scripts/contract-guard.mjs'
            if ($r.ExitCode -ne 0) { $ok = $false; $detail = "garde du contrat en echec" }
            else {
                $line = ($r.Lines | Where-Object { $_ -match 'Garde du contrat' } | Select-Object -Last 1)
                $detail = "$line"
            }
        }
        $sw.Stop()
        Add-Result "contract-guard" $ok $sw.Elapsed.TotalSeconds $detail
    }

    # ------------------------------------------------------------- docker ---
    if ($selected -contains "docker") {
        Write-Host ""
        Write-Host "=== DOCKER (image Backend, contexte = racine) ===" -ForegroundColor Cyan
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $lines = & docker build -f Backend/Dockerfile -t exauce-backend:ci-local . 2>&1 | ForEach-Object { "$_" }
        $exit = $LASTEXITCODE
        $sw.Stop()
        Add-Content -Path (Join-Path $logDir "docker.log") -Value ($lines -join "`n") -Encoding utf8
        if ($exit -eq 0) {
            Write-Host ("  [{0,-8}] docker build ({1:0.0}s)" -f "OK", $sw.Elapsed.TotalSeconds) -ForegroundColor Green
            Add-Result "docker" $true $sw.Elapsed.TotalSeconds "image exauce-backend:ci-local construite"
        } else {
            Write-Host ("  [{0,-8}] docker build ({1:0.0}s)" -f "ECHEC $exit", $sw.Elapsed.TotalSeconds) -ForegroundColor Red
            $lines | Select-Object -Last 25 | ForEach-Object { Write-Host "  $_" -ForegroundColor DarkYellow }
            Add-Result "docker" $false $sw.Elapsed.TotalSeconds "build en echec"
        }
    }
}
finally {
    foreach ($name in $containers) {
        & docker rm -f $name *> $null
    }
    & docker compose -f $composeFile -p $project down -v *> $null
    if ($script:networkCreatedByUs) { & docker network rm $network *> $null }
    if (Test-Path $stagePath) { Remove-Item -Recurse -Force $stagePath }
}

# ------------------------------------------------------------ totaux --------

$totalSw.Stop()
Write-Host ""
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "  TOTAUX                                       " -ForegroundColor Cyan
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host ("{0,-16} {1,-7} {2,8}   {3}" -f "Job", "Statut", "Duree", "Detail")
$failedJobs = 0
foreach ($res in $results) {
    $status = if ($res.Ok) { "OK" } else { "ECHEC" }
    if (-not $res.Ok) { $failedJobs++ }
    $color = if ($res.Ok) { "Green" } else { "Red" }
    Write-Host ("{0,-16} {1,-7} {2,8:0.0}s   {3}" -f $res.Job, $status, $res.Seconds, $res.Detail) -ForegroundColor $color
}
$sumSeconds = ($results | Measure-Object -Property Seconds -Sum).Sum
Write-Host ("Duree totale : {0:0.0}s ({1:0.0} min)" -f $totalSw.Elapsed.TotalSeconds, ($totalSw.Elapsed.TotalSeconds / 60))
Write-Host "Journaux : Backend/test-runs/ci-local/"
if ($failedJobs -eq 0) {
    Write-Host "CI LOCALE VERTE" -ForegroundColor Green
    exit 0
} else {
    Write-Host "CI LOCALE NON VERTE ($failedJobs job(s) en echec)" -ForegroundColor Red
    exit 1
}
