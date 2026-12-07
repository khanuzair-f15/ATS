<# 
JobIndex S1+ task helpers for Windows (PowerShell).
Usage: .\tasks.ps1 <target>  where target = up, migrate, test, lint, fmt, clean
#>

param(
    [ValidateSet("up","migrate","test","lint","fmt","clean")]
    [string]$Target
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
$VenvPython = "$RepoRoot\.venv\Scripts\python.exe"

function Up {
    docker compose up -d
}

function Migrate {
    # Explicit target: bare `upgrade head` fails (retired 0018 is a second head by design).
    & $VenvPython -m alembic upgrade 0021_search_rate_limit_bucket
}

function Test {
    & $VenvPython -m pytest -q
}

function Lint {
    & $VenvPython -m ruff check src tests
}

function Fmt {
    & $VenvPython -m ruff format src tests
}

function Clean {
    docker compose down -v
    Remove-Item -Recurse -Force .venv, .pytest_cache, .ruff_cache, .mypy_cache, "src/jobindex.egg-info" -ErrorAction SilentlyContinue
}

switch ($Target) {
    "up"      { Up }
    "migrate" { Migrate }
    "test"    { Test }
    "lint"    { Lint }
    "fmt"     { Fmt }
    "clean"   { Clean }
}