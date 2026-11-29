#!/usr/bin/env bash
# Diagnostic initialization for S4-D benchmark.
# Creates required output directories, installs exit traps, and exports
# common environment for sampler, generator, and profiler.
#
# Usage: source scripts/benchmark/diagnostic_init.sh [output_subdir]
#
# The script must be SOURCED, not executed, so that traps and exports
# affect the caller's shell environment.
#
# Output directory structure:
#   ${DIAGNOSTIC_ROOT}/
#     postgres-runner.txt      # sampler output
#     load.log                 # generator output
#     distribution.json        # generator distribution report
#     search.jsonl             # profile_search output
#     query-plans.txt          # EXPLAIN plans from benchmark runner

set -euo pipefail

# Default diagnostic root; caller can override by setting DIAGNOSTIC_ROOT before sourcing.
: "${DIAGNOSTIC_ROOT:=${RUNNER_TEMP:-/tmp}/diagnostic}"

# Subdirectory for this diagnostic run (e.g., "10000", "50000", "smoke").
DIAG_SUBDIR="${1:-}"
if [[ -n "${DIAG_SUBDIR}" ]]; then
    DIAGNOSTIC_ROOT="${DIAGNOSTIC_ROOT}/${DIAG_SUBDIR}"
fi

# Create the output directory before any child process writes to it.
mkdir -p "${DIAGNOSTIC_ROOT}"

# Track child PIDs for cleanup.
SAMPLER_PID=""
GENERATOR_PID=""
PROFILER_PID=""
_DIAG_CLEANUP_DONE=0

_diagnostic_stop_pid() {
    local label="$1"
    local pid="$2"
    if [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null; then
        echo "Stopping ${label} (PID ${pid})..." >&2
        kill "${pid}" 2>/dev/null || true
        wait "${pid}" 2>/dev/null || true
    fi
}

# Cleanup function: terminate tracked children without masking the original exit code.
# Only runs on EXIT; does not call exit itself, so the shell's exit code is preserved.
_diagnostic_cleanup() {
    local exit_code=$?
    if [[ "${_DIAG_CLEANUP_DONE}" -eq 1 ]]; then
        return
    fi
    _DIAG_CLEANUP_DONE=1
    _diagnostic_stop_pid "sampler" "${SAMPLER_PID}"
    _diagnostic_stop_pid "generator" "${GENERATOR_PID}"
    _diagnostic_stop_pid "profiler" "${PROFILER_PID}"
    echo "Diagnostic cleanup complete (exit_code=${exit_code}). Output in: ${DIAGNOSTIC_ROOT}" >&2
}

# Install EXIT trap only. INT/TERM are not trapped here — the shell's default
# behavior on signals is to run the EXIT trap and then exit with the signal code.
# The generator (generate_dataset.py) installs its own SIGINT/SIGTERM handlers
# to write partial distribution evidence before re-raising.
trap '_diagnostic_cleanup' EXIT

# Export for child processes.
export DIAGNOSTIC_ROOT
export BENCHMARK_DB="${BENCHMARK_DB:-jobindex_benchmark_disposable}"
export JOBINDEX_BENCHMARK_DISTRIBUTION_OUT="${JOBINDEX_BENCHMARK_DISTRIBUTION_OUT:-${DIAGNOSTIC_ROOT}/distribution.json}"

echo "Diagnostic initialized: DIAGNOSTIC_ROOT=${DIAGNOSTIC_ROOT}" >&2
echo "BENCHMARK_DB=${BENCHMARK_DB}" >&2