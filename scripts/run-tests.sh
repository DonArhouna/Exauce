#!/usr/bin/env bash
# Passage complet des trois suites (backend, Frontend, Backoffice).
#
# Chaque exécution écrit dans test-runs/<horodatage>/ :
#   summary.txt    compteurs et codes de sortie des trois suites
#   backend.log    sortie pytest ; le détail structuré est backend-*.json
#   backend-*.json issue, compteurs, échecs (nom + message) — écrit par conftest
#   frontend.*     rapport JSON + log + échecs résumés dans failures.txt
#   backoffice.*   idem
#
# Usage : scripts/run-tests.sh   (code de sortie ≠ 0 si une suite échoue)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${EXAUCE_TEST_RUN_DIR:-$ROOT/test-runs}/$STAMP"
mkdir -p "$OUT"
overall=0

summarize() {
  node "$ROOT/scripts/summarize-vitest.mjs" "$1" >>"$OUT/failures.txt" 2>&1 || true
}

run_vitest() {
  local name="$1" dir="$2" json="$OUT/$1.json" code
  printf '\n## %s\n' "$name" >>"$OUT/summary.txt"
  ( cd "$dir" && npx vitest run --reporter=json --outputFile="$json" ) \
    >"$OUT/$name.log" 2>&1
  code=$?
  echo "$name exit=$code" >>"$OUT/summary.txt"
  [ "$code" -ne 0 ] && overall=1
  summarize "$json"
}

printf 'passage %s\n' "$STAMP" >"$OUT/summary.txt"

PYTHON="$ROOT/Backend/.venv/Scripts/python.exe"
[ -x "$PYTHON" ] || PYTHON="$ROOT/Backend/.venv/bin/python"

printf '\n## backend\n' >>"$OUT/summary.txt"
( cd "$ROOT/Backend" && EXAUCE_TEST_RUN_DIR="$OUT" "$PYTHON" -m pytest -q ) \
  >"$OUT/backend.log" 2>&1
code=$?
echo "backend exit=$code" >>"$OUT/summary.txt"
[ "$code" -ne 0 ] && overall=1

run_vitest frontend "$ROOT/Frontend"
run_vitest backoffice "$ROOT/Backoffice"

echo "journal : $OUT"
exit "$overall"
