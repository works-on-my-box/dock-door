#!/bin/bash
# One-step setup: builds SCO Community Edition with the Dock Door app and the CrunchCo data, starts it
# and waits until the API answers. Ports: WEB_PORT (default 52775), SUPERSERVER_PORT (default 1975).
# SAM_PASSWORD: another password for Sam (default dockdoor), set on the running instance.
set -e
cd "$(dirname "$0")"
command -v docker >/dev/null || { echo "Docker is required."; exit 1; }
WEB_PORT=${WEB_PORT:-52775}
docker compose up -d --build
echo "Waiting for SCO..."
for i in $(seq 1 120); do
  # asked from inside the web gateway container: the host needs only Docker
  code=$(docker compose exec -T webgateway curl -s -o /dev/null -w '%{http_code}' -u superuser:SYS "http://localhost/api/dock-door/lots/next?item=PART003" 2>/dev/null || true)
  if [ "$code" = "200" ]; then
    if [ -n "$SAM_PASSWORD" ]; then
      docker compose exec -T -e SAM_PASSWORD -e DEMO_LOGIN sco iris session IRIS -U SC "##class(DockDoor.Setup).SamPassword()"
    fi
    echo "Ready."
    echo "The page:          http://localhost:$WEB_PORT/dock-door/ (no login)"
    echo "Management Portal: http://localhost:$WEB_PORT/csp/sys/%25CSP.Portal.Home.zen?\$NAMESPACE=SC"
    exit 0
  fi
  sleep 2
done
echo "SCO did not answer in 4 minutes: docker compose logs sco"
exit 1
