#!/usr/bin/env bash
# Same entry point for local runs and Actions. Each suite has its own JUnit file.
set -eu
cd "$(dirname "$0")/.."
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
mkdir -p reports/p0
status=0

run_suite() {
    local name=$1 project=$2 tests=$3
    local report="reports/p0/$name.xml"
    rm -f "$report"
    if ! uv run --locked --project "spikes/$project" python -m pytest -q "$tests" \
        -o "junit_suite_name=$name" --junitxml="$report"; then
        status=1
    fi
    if [[ ! -s "$report" ]]; then
        echo "Missing JUnit report for $name" >&2
        status=1
    fi
}

run_suite synthetic planning eval/test_synthetic.py
run_suite planning planning spikes/planning
run_suite recovery recovery spikes/recovery
run_suite evaluation planning spikes/evaluation
exit "$status"
