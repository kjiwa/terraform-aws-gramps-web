#!/bin/sh
# Properties of build/app/bundle/docker-compose.yml:
# - The TLS handshake happens in the proxy service, never in a gunicorn worker.
#   A worker busy with a slow request cannot complete a handshake, and
#   CloudFront gives up after 2 s.
# - Every long-running service on the app image waits for grampsweb_migrate to
#   exit 0.
# - The proxy has its main config, its activity log's sources and switch, and
#   the host directory the log is written to.
set -eu

TESTS_DIR="$(
  unset CDPATH
  cd -- "$(dirname -- "$0")" && pwd
)"
readonly TESTS_DIR
readonly COMPOSE="$TESTS_DIR/../../build/app/bundle/docker-compose.yml"
# shellcheck source=lib.sh
. "$TESTS_DIR/lib.sh"

# service_block NAME: the lines of one top-level service.
service_block() {
  awk -v name="$1:" '
    /^services:/ { in_services = 1; next }
    in_services && /^[^ #]/ { in_services = 0 }
    in_services && $0 ~ /^  [a-z_]+:$/ { in_svc = ($1 == name) }
    in_svc { print }
  ' "$COMPOSE"
}

# The names of the services that run the app image.
app_services() {
  awk '
    /^services:/ { in_services = 1; next }
    in_services && /^[^ #]/ { in_services = 0 }
    in_services && /^  [a-z_]+:$/ { name = $1; sub(/:$/, "", name) }
    in_services && $1 == "image:" && $2 == "${GRAMPS_IMAGE}" { print name }
  ' "$COMPOSE"
}

# dependency_condition SERVICE ON: the condition of SERVICE's depends_on entry
# for ON, or nothing when the entry is absent or in short form.
dependency_condition() {
  service_block "$1" | awk -v on="$2:" '
    /^    [a-z_]+:/ { in_deps = ($1 == "depends_on:"); in_on = 0; next }
    in_deps && /^      [^ #]/ { in_on = ($1 == on); next }
    in_on && $1 == "condition:" { print $2; exit }
  '
}

check_migration_order() {
  _check_migration_order_apps="$(app_services)"
  assert_eq "the services on the app image" \
    "grampsweb_migrate
grampsweb
grampsweb_celery" "$_check_migration_order_apps"
  assert_eq "grampsweb_migrate only runs the entrypoint" '    command: ["true"]' \
    "$(service_block grampsweb_migrate | grep '^    command:' || true)"
  assert_eq "grampsweb_migrate exits for good" '    restart: "no"' \
    "$(service_block grampsweb_migrate | grep '^    restart:' || true)"
  for _check_migration_order_svc in $_check_migration_order_apps; do
    [ "$_check_migration_order_svc" != grampsweb_migrate ] || continue
    assert_eq "$_check_migration_order_svc waits for the migration" "service_completed_successfully" \
      "$(dependency_condition "$_check_migration_order_svc" grampsweb_migrate)"
  done
}

main() {
  _main_published="$(awk '/^ +ports:/ { in_ports = 1; next }
    in_ports && /^ +- / { print $2; next } { in_ports = 0 }' "$COMPOSE" | tr -d '"')"
  assert_eq "only 443 and the loopback health listener are published" \
    "443:443
127.0.0.1:80:8080" "$_main_published"
  assert_eq "every port but 443 is bound to the loopback address" "" \
    "$(printf '%s\n' "$_main_published" | grep -v '^443:443$' | grep -v '^127\.0\.0\.1:' || true)"

  _main_proxy_ports="$(service_block proxy | grep -c '"443:443"' || true)"
  assert_eq "proxy publishes 443" "1" "$_main_proxy_ports"

  _main_app_ports="$(service_block grampsweb | grep -c 'ports:' || true)"
  assert_eq "grampsweb publishes no ports" "0" "$_main_app_ports"

  _main_certfile="$(grep -c -e '--certfile' "$COMPOSE" || true)"
  assert_eq "no gunicorn TLS arguments" "0" "$_main_certfile"

  _main_proxy_mounts="$(service_block proxy | awk '/^    volumes:/ { in_vol = 1; next }
    in_vol && /^      - / { print $2; next } { in_vol = 0 }')"
  assert_eq "the proxy's mounts" \
    "./nginx-main.conf:/etc/nginx/nginx.conf:ro
./nginx.conf:/etc/nginx/conf.d/default.conf:ro
./activity.js:/etc/nginx/activity.js:ro
./activity.map:/etc/nginx/activity.map:ro
./origin-secret.map:/etc/nginx/origin-secret.map:ro
./origin-enforce.map:/etc/nginx/origin-enforce.map:ro
/etc/gramps/tls:/etc/gramps/tls:ro
/var/log/gramps:/var/log/gramps" "$_main_proxy_mounts"

  check_migration_order

  finish
}

main "$@"
