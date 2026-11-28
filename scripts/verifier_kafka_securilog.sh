#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
DC=(docker compose -p securilog -f compose.yaml -f compose.windows-live.yaml -f compose.kafka.yaml)
"${DC[@]}" ps
"${DC[@]}" exec -T -e KAFKA_HEAP_OPTS="-Xms32m -Xmx96m" kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --describe --topic securilog-windows
"${DC[@]}" exec -T -e KAFKA_HEAP_OPTS="-Xms32m -Xmx96m" kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 --describe --group securilog-logstash-windows
"${DC[@]}" exec -T producteur-windows python /app/producteur.py verifier
