#!/bin/bash
# Checks the running app against the CrunchCo dataset it loaded (dataset/, the copy the setup made in the image): every tests/test_*.py computes the expected numbers from those CSV files itself and compares them with what the app
# answers over the same REST calls as the README checks. Needs only Docker: the checks run with the Python of the SCO image in a one-off
# container on the compose network. Exit code 0 only when every check is "ok". The times are budgets for a two-core
# machine: over a budget a line says "slow", not a failure; STRICT_TIMING=1 ./test.sh makes them checks too.
# Start the app first: ./setup.sh. Run one file: ./test.sh test_task1_supplier_kpi.py
# New checks: one more tests/test_<name>.py with a function run(t) (helpers: tests/run.py).
set -e
cd "$(dirname "$0")"
command -v docker >/dev/null || { echo "Docker is required."; exit 1; }
# the service weather: its state and the ports it has on the host (none), checked in tests/test_task3_humidity.py
weather=$(docker compose ps weather --format '{{.State}}{{range .Publishers}}{{if .PublishedPort}} {{.URL}}:{{.PublishedPort}}{{end}}{{end}}' 2>/dev/null || true)
# the app's container by its name: SQL over the superserver, as Power BI reads the report views (tests/test_bi_report.py)
sco=$(docker compose ps sco --format '{{.Name}}' 2>/dev/null || true)
exec docker compose run --rm --no-deps -T -e PYTHONDONTWRITEBYTECODE=1 -e SAM_PASSWORD -e STRICT_TIMING -e WEATHER_ON_HOST="$weather" -e SCO_HOST="$sco" -v "$PWD:/app:ro" --entrypoint python3 sco /app/tests/run.py "$@"
