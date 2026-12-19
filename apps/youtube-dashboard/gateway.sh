#!/bin/bash
# Validate and append a single dashboard fragment to the existing bind mount.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
exec 8>/run/lock/junbao-yt-gateway.lock
flock -n 8
mode=${1:-publish}
case "$mode" in publish|validate|remove) ;; *) exit 2 ;; esac
mapfile -t ids < <(docker ps --filter network=junbao-prompt_default --format '{{.ID}}')
matches=()
for id in "${ids[@]}"; do
  source_file=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/etc/caddy/Caddyfile"}}{{.Source}}{{end}}{{end}}' "$id")
  if [[ -f "$source_file" ]] && grep -Fq 'tools.junbao.ai' "$source_file"; then
    matches+=("$id")
    config=$source_file
  fi
done
[[ ${#matches[@]} == 1 ]] || { echo 'Expected one tools Caddy single-file mount' >&2; exit 1; }
cid=${matches[0]}
tmp=$(mktemp -d)
inode=$(stat -c %i "$config")
verify_mount() {
  [[ $(stat -c %i "$config") == "$inode" ]] &&
  docker exec "$cid" cat /etc/caddy/Caddyfile | cmp -s - "$config"
}
validate() { docker exec -i "$cid" caddy validate --adapter caddyfile --config - < "$1" >"$tmp/validate" 2>&1; }
reload() {
  verify_mount && docker exec "$cid" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile >"$tmp/reload" 2>&1
}
old_sites() {
  local path
  for path in junbao.ai/ www.junbao.ai/ prompt.junbao.ai/ prompt.junbao.ai/api/health tools.junbao.ai/ \
      tools.junbao.ai/wechat-article-archive/ tools.junbao.ai/wechat-article-archive/healthz class.junbao.ai/ admin.junbao.ai/; do
    [[ $(curl -sS --max-time 8 --resolve "${path%%/*}:443:127.0.0.1" -o /dev/null -w '%{http_code}' "https://$path") == 200 ]] ||
      { echo "Existing site failed: $path" >&2; return 1; }
  done
}
check() {
  local url=https://yt.junbao.ai
  curl -fsS --retry 10 --retry-delay 5 --retry-all-errors --max-time 10 -D "$tmp/headers" -o "$tmp/login" "$url/login" &&
  grep -q '频道运营台' "$tmp/login" &&
  grep -iq '^x-robots-tag: noindex, nofollow' "$tmp/headers" &&
  grep -iq '^cache-control: .*no-store' "$tmp/headers" &&
  [[ $(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' "$url/api/data") == 401 ]] &&
  [[ $(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' "$url/") == 303 ]]
}
# Only undo bytes appended by this release. Refuse concurrent edits, even on rollback.
restore() {
  local before=$1
  verify_mount && validate "$before" &&
  python3 - "$before" "$config" "$tmp/new" "$inode" <<'PY'
import os, sys
from pathlib import Path
backup, config, candidate, inode = sys.argv[1:]
before = Path(backup).read_bytes()
new = Path(candidate).read_bytes()
with open(config,'r+b') as f:
    live = f.read()
    if os.fstat(f.fileno()).st_ino != int(inode) or not live.startswith(before) or not new.startswith(live):
        sys.exit('Concurrent gateway change; manual review required')
    f.truncate(len(before))
    os.fsync(f.fileno())
PY
}
armed=0
cleanup() {
  local rc=$?
  trap - EXIT INT TERM HUP
  if [[ $armed == 1 ]]; then
    echo "Rolling back dashboard gateway addition: $backup" >&2
    restore "$backup" && reload && old_sites || echo "Rollback needs review: $backup" >&2
    rc=1
  fi
  rm -f "$tmp/headers" "$tmp/login" "$tmp/new" "$tmp/current" "$tmp/validate" "$tmp/reload" "$tmp/add"
  rmdir "$tmp"
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP
verify_mount
cp "$config" "$tmp/current"
{ printf '\n'; cat Caddyfile.fragment; } > "$tmp/add"
if [[ $mode == remove ]]; then
  backup=${2:?Supply the matching gateway backup}
  [[ $backup =~ ^/etc/junbao-yt/Caddyfile\.[0-9]+$ && -f $backup ]]
  cat "$backup" "$tmp/add" > "$tmp/new"
  cmp -s "$config" "$tmp/new"
  restore "$backup"
  reload
  old_sites
  echo "Dashboard site removed; previous gateway verified"
  exit
fi
old_sites
if grep -Fq 'yt.junbao.ai' "$config"; then
  python3 -c 'import sys,pathlib; sys.exit(pathlib.Path("Caddyfile.fragment").read_bytes() not in pathlib.Path(sys.argv[1]).read_bytes())' "$config" || { echo "Existing vhost differs; stopped"; exit 1; }
  validate "$config"
  if [[ $mode == publish ]]; then check; fi
  exit 0
fi
cat "$tmp/current" "$tmp/add" > "$tmp/new"
validate "$tmp/current"
validate "$tmp/new" || { echo 'Candidate validation failed' >&2; exit 1; }
echo "Candidate validated, mount inode $inode"
if [[ $mode == validate ]]; then exit 0; fi
getent ahosts yt.junbao.ai >/dev/null || { echo 'DNS missing; gateway unchanged'; exit 1; }
backup=/etc/junbao-yt/Caddyfile.$(date -u +%Y%m%d%H%M%S%N)
install -m 600 "$tmp/current" "$backup"
echo "Gateway backup $backup"
verify_mount
cmp -s "$config" "$tmp/current"
armed=1
cat "$tmp/add" >> "$config"
cmp -s "$config" "$tmp/new"
reload
old_sites
check
old_sites
armed=0
echo 'HTTPS login, anonymous redirect, noindex, API guard and existing sites verified'
