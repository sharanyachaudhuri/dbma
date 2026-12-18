#!/usr/bin/env bash
# Start or stop the container's own small PostgreSQL server (local socket only, low memory settings).
set -euo pipefail
case "$1" in
  start) pg_ctl -D "$PGDATA" -l /tmp/postgres.log -w start \
           -o "-c listen_addresses='' -c unix_socket_directories=/tmp -p ${PGPORT:-5432} -c shared_buffers=32MB -c max_connections=20 -c work_mem=4MB" >/dev/null ;;
  stop)  pg_ctl -D "$PGDATA" -w -m fast stop >/dev/null ;;
esac
