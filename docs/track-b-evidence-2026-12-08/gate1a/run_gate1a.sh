#!/bin/bash
# Gate 1A runner: installs disposable PG16/PG17 binaries if the VM lost them,
# then runs bench.py (dedicated /tmp clusters, removed after the run).
set -e
if [ ! -x /usr/lib/postgresql/16/bin/initdb ] || [ ! -x /usr/lib/postgresql/17/bin/initdb ]; then
  sudo -n install -d /usr/share/postgresql-common/pgdg
  sudo -n curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    https://www.postgresql.org/media/keys/ACCC4CF8.asc
  echo 'deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt noble-pgdg main' \
    | sudo -n tee /etc/apt/sources.list.d/pgdg.list >/dev/null
  sudo -n apt-get update -qq
  sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -qq postgresql-16 postgresql-17
fi
cd "$(dirname "$0")"
~/workspace/jobindex-q22/venv/bin/python bench.py
