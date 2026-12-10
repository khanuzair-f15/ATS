#!/bin/bash
# E-R01 VA re-proof DB setup: fresh DB, E chain to 0026, S11 skill
# components + VA delta. Usage: setup.sh <port> <psql-path>
set -e
PORT=$1; PSQLBIN=$2
PSQL="$PSQLBIN -h 127.0.0.1 -p $PORT -U postgres"
$PSQL -c "DROP DATABASE IF EXISTS jobindex_er01_va_reproof" -c "CREATE DATABASE jobindex_er01_va_reproof" >/dev/null
cd ~/workspace/jobindex-q22/repo-ji02-storage
JOBINDEX_DATABASE_URL='<disposable-local-dsn>'
S11=~/workspace/jobindex-q22/worktrees/track-c-resume-matching-05/plans/track-c-resume-matching/c7-gate3-entry/s11/design/s11_schema.sql
VA=~/workspace/jobindex-q22/worktrees/track-c-resume-matching-05/plans/track-c-resume-matching/c7-gate3-entry/va/schema/va_schema_delta.sql
{ echo "CREATE EXTENSION IF NOT EXISTS intarray;"; sed -n '/^CREATE TABLE public.skill_dictionary_version/,$p' $S11; } > /tmp/s11_skill_section.sql
$PSQL -d jobindex_er01_va_reproof -v ON_ERROR_STOP=1 -q -f /tmp/s11_skill_section.sql
$PSQL -d jobindex_er01_va_reproof -v ON_ERROR_STOP=1 -q -f $VA
echo "setup ok $PORT"
