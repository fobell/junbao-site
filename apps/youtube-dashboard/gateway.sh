#!/bin/bash
# Only install a new vhost or verify an identical one. Never rewrite other sites.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
mapfile -t ids < <(docker ps --filter network=junbao-prompt_default --format '{{.ID}}')
matches=()
for id in "${ids[@]}"; do
  source_file=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/etc/caddy/Caddyfile"}}{{.Source}}{{end}}{{end}}' "$id")
  if [[ -f "$source_file" ]] && grep -Fq 'tools.junbao.ai' "$source_file"; then
    matches+=("$id")
    config=$source_file
  fi
done
[[ ${#matches[@]} == 1 ]] || { echo 'Expected one existing tools Caddy single-file mount' >&2; exit 1; }
cid=${matches[0]}
validate() { docker exec -i "$cid" caddy validate --adapter caddyfile --config - < "$1"; }
reload() { docker exec "$cid" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile; }
check() {
  local url=https://yt.junbao.ai
  curl -fsS --retry 5 --retry-delay 4 --retry-all-errors --max-time 10 -D "$tmp/headers" "$url/login" | grep -q '频道运营台' &&
  grep -iq '^x-robots-tag: noindex, nofollow' "$tmp/headers" &&
  [[ $(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' "$url/api/data") == 401 ]] &&
  [[ $(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' "$url/") == 303 ]]
}
tmp=$(mktemp -d)
trap 'rm -f "$tmp/headers" "$tmp/new" "$tmp/current"; rmdir "$tmp"' EXIT
cp "$config" "$tmp/current"
if grep -Fq 'yt.junbao.ai' "$config"; then
  python3 -c 'import sys,pathlib; sys.exit(pathlib.Path("Caddyfile.fragment").read_bytes() not in pathlib.Path(sys.argv[1]).read_bytes())' "$config" || { echo "Existing vhost differs; stopped"; exit 1; }
  check
  exit
fi
{ cat "$tmp/current"; printf '\n'; cat Caddyfile.fragment; } > "$tmp/new"
validate "$tmp/new"
backup=/etc/junbao-yt/Caddyfile.$(date -u +%Y%m%d%H%M%S)
install -m 600 "$tmp/current" "$backup"
echo "Gateway backup $backup"
cmp "$config" "$tmp/current"
if ! cat "$tmp/new" > "$config" || ! reload || ! check; then
  if cmp -s "$config" "$tmp/new"; then
    cat "$backup" > "$config"
    reload
  fi
  echo "Gateway failed; verify live config against backup" >&2
  exit 1
fi
echo 'HTTPS login, anonymous redirect, noindex and API guard verified'
