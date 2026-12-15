"""Sondes locales en lecture seule. Aucun contenu des journaux dans les métriques."""
import json
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import urlopen

PORTS = {"mongodb": 27017, "redis": 6379, "kafka": 9092, "logstash": 9600, "kibana": 5601}
WEB = "http://webapp:8000"
ES = "http://elasticsearch:9200/securilog-test-*/_count?q=%40timestamp:%5Bnow-5m%20TO%20now%5D"


def read(url):
    with urlopen(url, timeout=3) as response:
        return json.load(response)


def probe(service):
    started = time.monotonic()
    values = []
    try:
        if service in PORTS:
            with socket.create_connection((service, PORTS[service]), timeout=2):
                pass
        elif service == "webapp":
            if read(WEB + "/health")["status"] != "ok":
                raise ValueError()
        elif service == "elasticsearch":
            data = read(ES)
            if data["_shards"]["failed"] or not data["_shards"]["total"]:
                raise ValueError()
            values.append(f'securilog_events_5m {int(data["count"])}')
        elif service == "alertes":
            data = read(WEB + "/api/alertes")
            values = [f'securilog_alerts {int(data["nombre_alertes"])}',
                      f'securilog_alert_window_minutes {int(data["minutes"])}',
                      f'securilog_alerts_limited {int(data["analyse_limitee"])}']
        ok = 1
    except (OSError, ValueError, KeyError, TypeError):
        ok = 0
    labels = 'service="' + service + '"'
    return [f'securilog_available{{{labels}}} {ok}',
            f'securilog_probe_seconds{{{labels}}} {time.monotonic()-started:.6f}', *values]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/metrics":
            return self.send_error(404)
        with ThreadPoolExecutor(8) as pool:
            rows = pool.map(probe, [*PORTS, "webapp", "alertes", "elasticsearch"])
            body = "".join(line + "\n" for row in rows for line in row).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 9108), Handler).serve_forever()
