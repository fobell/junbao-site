#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
exec 9>/run/lock/junbao-yt.lock
flock -n 9
unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES
docker network inspect junbao-prompt_default >/dev/null
compose() { docker compose -p junbao-yt -f compose.yaml "$@"; }
install -d -o 10001 -g 10001 -m 700 /var/lib/junbao-yt
test -s /etc/junbao-yt/runtime.env || python3 setup.py
export RELEASE=${2:-$(date -u +%Y%m%d%H%M%S)}
case ${1:-deploy} in
 deploy) compose config -q; compose build ;;
 rollback) test -n "${2:-}"; docker image inspect "junbao-yt:$RELEASE" >/dev/null ;;
 *) exit 2 ;;
esac
compose up -d --no-build --wait
echo "Active release $RELEASE"
if [[ ${1:-deploy} == deploy ]]; then bash gateway.sh; fi
