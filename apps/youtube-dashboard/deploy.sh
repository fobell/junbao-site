#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
exec 9>/run/lock/junbao-yt.lock
flock -n 9
unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES
docker network inspect junbao-prompt_default >/dev/null
compose() { docker compose -p junbao-yt -f compose.yaml "$@"; }
if [[ -e /var/lib/junbao-yt ]]; then
  [[ ! -L /var/lib/junbao-yt && $(stat -c '%u:%g:%a' /var/lib/junbao-yt) == 10001:10001:700 ]] || exit 1
else
  install -d -o 10001 -g 10001 -m 700 /var/lib/junbao-yt
fi
test -s /etc/junbao-yt/runtime.env || python3 setup.py
[[ $(stat -c '%u:%g:%a' /etc/junbao-yt/runtime.env) == 0:0:600 ]]
export RELEASE=${2:-$(date -u +%Y%m%d%H%M%S)}
case ${1:-deploy} in
 deploy|stage) compose config -q; compose build youtube-dashboard ;;
 rollback) test -n "${2:-}"; docker image inspect "junbao-yt:$RELEASE" >/dev/null ;;
 *) exit 2 ;;
esac
compose up -d --no-build --no-deps --wait --wait-timeout 150 youtube-dashboard
echo "Active release $RELEASE"
case ${1:-deploy} in
  deploy) bash gateway.sh publish ;;
  stage) bash gateway.sh validate ;;
esac
