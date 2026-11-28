#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
DC=(docker compose -p securilog -f compose.yaml -f compose.windows-live.yaml -f compose.kafka.yaml)
BASE=(docker compose -p securilog -f compose.yaml -f compose.windows-live.yaml)
if [[ "${1:-}" != "--collecteurs-en-pause" ]]; then
  echo "Mettre les trois collecteurs Windows en pause (Ctrl+C), puis relancer avec --collecteurs-en-pause."
  exit 2
fi
"${DC[@]}" config --quiet
"${DC[@]}" build producteur-windows
"${DC[@]}" up -d --wait --wait-timeout 180 kafka
"${DC[@]}" run --rm --no-deps kafka-init
# Verification de la syntaxe et de la presence du plugin dans la vraie image Logstash.
"${DC[@]}" run --rm --no-deps --entrypoint /usr/share/logstash/bin/logstash logstash --config.test_and_exit --path.data /tmp/securilog-kafka-config-test
# Couper le producteur s'il existe deja avant d'ouvrir son checkpoint.
if [[ -n "$("${DC[@]}" ps -q producteur-windows)" ]]; then "${DC[@]}" stop -t 45 producteur-windows; fi
CID=$("${BASE[@]}" ps -a -q logstash)
"${BASE[@]}" stop -t 120 logstash
if [[ -n "$CID" ]] && [[ "$(docker inspect --format '{{.State.ExitCode}}' "$CID")" == "137" ]]; then
  echo "Logstash a ete force a s'arreter. Bascule refusee : verifier la reprise du circuit precedent."
  "${BASE[@]}" start logstash
  exit 1
fi
if ! "${DC[@]}" run --rm --no-deps producteur-windows bootstrap; then
  echo "Bascule annulee. Redemarrage du conteneur Logstash avec sa configuration precedente."
  "${BASE[@]}" start logstash
  exit 1
fi
"${DC[@]}" up -d --no-deps logstash producteur-windows
"${DC[@]}" ps
printf '\nKafka active. Relancer les trois collecteurs PowerShell, puis bash scripts/verifier_kafka_securilog.sh\n'
printf 'Pour les prochains demarrages : bash scripts/securilog_kafka.sh up -d\n'
