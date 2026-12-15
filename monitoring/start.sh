#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
key="$HOME/.config/securilog/grafana-password"
if [[ ! -s "$key" ]]; then
  (umask 077; mkdir -p "$(dirname "$key")"; python3 -c 'import secrets; print(secrets.token_urlsafe(20))' > "$key")
fi
export SL_GRAFANA_PASSWORD="$(cat "$key")"
compose() { docker compose -p securilog-monitoring -f compose.monitoring.yaml "$@"; }
if [[ ${1:-} == stop ]]; then compose stop; exit 0; fi
docker network inspect securilog_monitoring-net >/dev/null || { echo "Démarrer SecuriLog avec bash scripts/securilog_kafka.sh up -d"; exit 1; }
compose config --quiet
compose up -d
compose ps
echo 'Grafana http://localhost:13000/d/sl-live/securilog • admin'
echo "Mot de passe local : cat $key"
echo 'Prometheus http://localhost:19090/alerts'
for i in {1..45}; do
  if curl -fs http://localhost:13000/api/health >/dev/null && curl -fs 'http://localhost:19090/api/v1/query?query=securilog_available' | python3 -c '
import sys,json
rows=json.load(sys.stdin)["data"]["result"]
if len(rows)!=8: sys.exit(1)
for r in rows: print(r["metric"]["service"], "OK" if r["value"][1]=="1" else "À vérifier")
'; then exit 0; fi
  sleep 2
done
echo "Collecte ou Grafana indisponible"
compose logs --tail 12
exit 1
