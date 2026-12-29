#!/bin/sh
# Brings the real build/app/bundle/docker-compose.yml up in Docker, the way
# CodeDeploy does on an instance, and checks that the proxy stays up: the
# appspec.yml files are installed by removing and copying, as the agent does,
# after_install.sh's own functions install the proxy's configuration and render
# the origin secret maps with a 48-character secret (what the module generates),
# application_start.sh runs for real, and the proxy answers on 443 and on the loopback listener ten
# seconds later. Then the maps change (enforce mode, a new secret, an extra),
# the proxy is recreated, and the same holds. Without a recreate, the running
# containers read what is on the host however it was written: a changed bundle
# deployed over the old one, maps removed and rendered again, a certificate
# moved into place, a rewritten config.js. The activity switch is rendered by
# the same hook and takes effect on the running proxy. A provider secret written
# by the same hook reaches the app's environment unchanged. Only the host ports, the
# TLS and activity log directories and the app image (a stand-in that answers on
# 5000) are substituted, and validate_service.sh runs for real against the stack in each
# phase (its image prune is shimmed away). nginx.conf alone cannot catch what this does: a map key too
# long for map_hash_bucket_size only fails when the real secret is loaded.
# Skipped without a reachable Docker daemon or the image.
set -eu

TESTS_DIR="$(
  unset CDPATH
  cd -- "$(dirname -- "$0")" && pwd
)"
readonly TESTS_DIR
readonly BUNDLE="$TESTS_DIR/../../build/app/bundle"
readonly PORT_TLS="${PROXY_TEST_PORT_TLS:-18443}"
readonly PORT_LOOP="${PROXY_TEST_PORT_LOOP:-18081}"
# shellcheck source=lib.sh
. "$TESTS_DIR/lib.sh"

readonly TAG="gramps-stack-test-$$"
# Generated per run: 48 characters is what the module generates, 64 the longest
# it accepts.
random_alnum() {
  LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"
}
SECRET_A="$(random_alnum 48)"
SECRET_B="$(random_alnum 48)"
SECRET_C="$(random_alnum 48)"
EXTRA="$(random_alnum 64)"
readonly SECRET_A SECRET_B SECRET_C EXTRA
# Every character Compose would rewrite in an unquoted env_file value.
# shellcheck disable=SC2016 # the expressions are the test data
readonly OIDC_SECRET='p$q${HOME} #r"s'

WORK="$(mktemp -d "${TMPDIR:-/tmp}/gramps-test.XXXXXX")"
cleanup() {
  if [ -f "$WORK/docker-compose.yml" ]; then
    COMPOSE_PROJECT_NAME="$TAG" docker compose --env-file "$WORK/.env" -f "$WORK/docker-compose.yml" down -v >/dev/null 2>&1 || true
  fi
  docker rmi -f "$TAG-app" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

proxy_image() {
  awk '$1 == "proxy:" { in_svc = 1 } in_svc && $1 == "image:" { print $2; exit }' "$BUNDLE/docker-compose.yml"
}

# hook_function NAME: the source of one after_install.sh function.
hook_function() {
  awk -v head="$1() {" '$0 == head { p = 1 } p { print } p && /^}/ { exit }' "$BUNDLE/scripts/after_install.sh"
}

# render_activity VALUE: after_install.sh's render_user_activity, with SSM stubbed.
render_activity() {
  _render_activity_fn="$(hook_function render_user_activity)"
  sh -c "set -eu
log() { :; }
COMPOSE_DIR='$WORK'
SSM_FRONTEND_CONFIG_PARAM=/gramps-web/prod/frontend-config
ssm_optional() { echo '$1'; }
$_render_activity_fn
render_user_activity"
}

# render_oidc_secret: after_install.sh's write_oidc_secrets for one provider,
# with SSM stubbed to return OIDC_SECRET.
render_oidc_secret() {
  _render_oidc_secret_fn="$(hook_function write_oidc_secrets)"
  printf 'GRAMPSWEB_OIDC_GOOGLE_CLIENT_ID="id"\n' >"$WORK/app.env"
  STUB_SECRET="$OIDC_SECRET" sh -c "set -eu
log() { :; }
COMPOSE_DIR='$WORK'
SSM_FRONTEND_CONFIG_PARAM=/gramps-web/prod/frontend-config
OIDC_SECRET_PLACEHOLDER=unset
ssm_value() { printf '%s' \"\$STUB_SECRET\"; }
$_render_oidc_secret_fn
write_oidc_secrets"
}

# activity_lines: the logged token requests.
activity_lines() {
  if [ -f "$WORK/log/user-activity.log" ]; then
    awk 'END { print NR }' "$WORK/log/user-activity.log"
  else
    echo 0
  fi
}

# token_refresh: a token refresh on 443, then the time its log line needs.
token_refresh() {
  status -X POST -H "X-Origin-Verify: $1" "https://127.0.0.1:$PORT_TLS/api/token/refresh/" >/dev/null
  sleep 1
}

# render MODE SECRET EXTRA: after_install.sh's render_origin_secret, with SSM stubbed.
render() {
  _render_fn="$(hook_function render_origin_secret)"
  sh -c "set -eu
log() { :; }
COMPOSE_DIR='$WORK'
SSM_FRONTEND_CONFIG_PARAM=/gramps-web/prod/frontend-config
ssm_value() { echo '$2'; }
ssm_optional() { case \"\$1\" in */origin-secret-mode) echo '$1' ;; */origin-secret-extra) echo '$3' ;; esac; }
$_render_fn
render_origin_secret"
}

# render_config VALUE: after_install.sh's render_frontend_config, with SSM stubbed.
render_config() {
  _render_config_fn="$(hook_function render_frontend_config)"
  STUB_CONFIG="$1" sh -c "set -eu
log() { :; }
COMPOSE_DIR='$WORK'
SSM_FRONTEND_CONFIG_PARAM=/gramps-web/prod/frontend-config
ssm_value() { printf '%s\n' \"\$STUB_CONFIG\"; }
$_render_config_fn
render_frontend_config"
}

# localize_compose: the installed compose file with this run's ports and paths.
localize_compose() {
  python3 - "$WORK/docker-compose.yml" "$WORK" "$PORT_TLS" "$PORT_LOOP" <<'PY'
import sys
path, work, tls, loop = sys.argv[1:]
s = open(path).read()
for old, new in (('"443:443"', f'"{tls}:443"'), ('"127.0.0.1:80:8080"', f'"127.0.0.1:{loop}:8080"'),
                 ("/etc/gramps/tls:/etc/gramps/tls:ro", f"{work}/tls:/etc/gramps/tls:ro"),
                 ("/var/log/gramps:/var/log/gramps", f"{work}/log:/var/log/gramps")):
    assert old in s, old
    s = s.replace(old, new)
open(path, "w").write(s)
PY
}

# install_proxy DIR: after_install.sh's install_proxy_config from the revision in
# DIR, under the umask the hook runs it with.
install_proxy() {
  _install_proxy_fn="$(hook_function install_proxy_config)"
  sh -c "set -eu
umask 077
log() { :; }
BUNDLE_ROOT='$1'
COMPOSE_DIR='$WORK'
$_install_proxy_fn
install_proxy_config"
}

# install_revision DIR: DIR's files as an instance gets them: the CodeDeploy
# agent removes and copies each appspec.yml `files` entry, so it gets a new
# inode, and the hook installs the proxy's configuration.
install_revision() {
  _install_revision_entries="$(awk '
    /^[^ ]/ { in_files = ($1 == "files:") }
    in_files && $2 == "source:" { source = $3 }
    in_files && $1 == "destination:" { print source, $2 }
  ' "$BUNDLE/appspec.yml")"
  [ -n "$_install_revision_entries" ] || return 1
  while read -r _install_revision_source _install_revision_dest; do
    [ "$_install_revision_dest" = /opt/gramps ] || return 1
    rm -f "${WORK:?}/${_install_revision_source:?}"
    cp -p "$1/$_install_revision_source" "$WORK/$_install_revision_source"
  done <<EOF
$_install_revision_entries
EOF
  localize_compose
  install_proxy "$1"
}

# new_revision DIR: a copy of the bundle whose nginx.conf adds a response header,
# whose activity.js names every subject probemarker and whose nginx-main.conf
# differs by a comment.
new_revision() {
  mkdir -p "$1"
  cp -R "$BUNDLE/." "$1/"
  awk '{ print } $0 == "server {" { print "    add_header X-Probe deployed always;" }' \
    "$BUNDLE/nginx.conf" >"$1/nginx.conf"
  awk '{ print } $0 == "function subject(r) {" { print "  return \"probemarker\";" }' \
    "$BUNDLE/activity.js" >"$1/activity.js"
  printf '# probe\n' >>"$1/nginx-main.conf"
}

# new_certificate: a self-signed pair in the TLS directory, each file moved over
# the old one, as origin_cert.sh installs a renewed certificate.
new_certificate() {
  _new_certificate_dir="$(mktemp -d "$WORK/tls/new.XXXXXX")"
  openssl req -x509 -newkey rsa:2048 -nodes -subj /CN=origin.example.org -days 1 \
    -keyout "$_new_certificate_dir/privkey.pem" -out "$_new_certificate_dir/fullchain.pem" 2>/dev/null
  mv "$_new_certificate_dir/privkey.pem" "$WORK/tls/privkey.pem"
  mv "$_new_certificate_dir/fullchain.pem" "$WORK/tls/fullchain.pem"
  rmdir "$_new_certificate_dir"
}

setup() {
  mkdir -p "$WORK/tls" "$WORK/data" "$WORK/log"
  for _d in db users secret index cache backups tmp; do mkdir -p "$WORK/data/$_d"; done
  openssl req -x509 -newkey rsa:2048 -nodes -subj /CN=origin.example.org -days 1 \
    -keyout "$WORK/tls/privkey.pem" -out "$WORK/tls/fullchain.pem" 2>/dev/null
  install_revision "$BUNDLE"
  printf 'server {\n    listen 5000;\n    location / { return 200 "ok"; }\n}\n' >"$WORK/app.conf"
  printf 'FROM %s\nCOPY app.conf /etc/nginx/conf.d/default.conf\n' "$IMAGE" >"$WORK/Dockerfile"
  docker build -q -t "$TAG-app" "$WORK" >/dev/null
  printf 'GRAMPS_IMAGE=%s-app\nREGION=us-east-1\nGRAMPS_DATA_ROOT=%s/data\nCELERY_REGION=us-east-1\n' "$TAG" "$WORK" >"$WORK/.env"
  : >"$WORK/app.env"
  : >"$WORK/secrets.env"
  : >"$WORK/config.js"
  printf 'REGION=us-east-1\nCELERY_REGION=us-east-1\nSSM_RUNTIME_PARAM=/p/a\nSSM_FLASK_SECRET_PARAM=/p/b\nSSM_SMTP_PASSWORD_PARAM=/p/c\nSSM_FRONTEND_CONFIG_PARAM=/p/d\nGRAMPS_DATA_ROOT=%s/data\nCOMPOSE_DIR=%s\n' "$WORK" "$WORK" >"$WORK/instance.env"
}

compose() {
  COMPOSE_PROJECT_NAME="$TAG" docker compose --env-file "$WORK/.env" -f "$WORK/docker-compose.yml" "$@"
}

# validate: validate_service.sh, with its URLs and timeout substituted in a copy,
# against the stack.
validate() {
  mkdir -p "$WORK/shim"
  # shellcheck disable=SC2016 # the shim's own variables
  printf '#!/bin/sh\n[ "$1 $2" = "image prune" ] && exit 0\nexec %s "$@"\n' "$(command -v docker)" >"$WORK/shim/docker"
  chmod +x "$WORK/shim/docker"
  _validate_script="$(validate_copy "$BUNDLE/scripts" "$WORK/validate" "http://127.0.0.1:$PORT_LOOP/" "https://127.0.0.1:$PORT_TLS/" 20)"
  _validate_status=0
  PATH="$WORK/shim:$PATH" INSTANCE_ENV="$WORK/instance.env" DEPLOY_LOG="$WORK/deploy.log" COMPOSE_PROJECT_NAME="$TAG" \
    sh "$_validate_script" >"$WORK/validate.log" 2>&1 || _validate_status=$?
  [ "$_validate_status" -eq 0 ] || tail -n 8 "$WORK/validate.log" >&2
  [ "$_validate_status" -eq 0 ] && echo ok || echo failed
}

# status [-H header] URL: the HTTP status, 000 when nothing answers.
status() {
  curl -sk -o /dev/null -w '%{http_code}' --max-time 5 "$@" || true
}

# await_status WANT ARGS...: the status of the request, polled for up to five
# seconds until it is WANT (nginx -s reload returns before the new workers serve).
await_status() {
  _await_status_want="$1"
  shift
  _await_status_i=0
  while [ "$_await_status_i" -lt 10 ]; do
    _await_status_got="$(status "$@")"
    [ "$_await_status_got" != "$_await_status_want" ] || break
    _await_status_i=$((_await_status_i + 1))
    sleep 0.5
  done
  echo "$_await_status_got"
}

# change_proxy_service: edits the compose copy so that `up -d` recreates the proxy.
change_proxy_service() {
  python3 - "$WORK/docker-compose.yml" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
s = s.replace("\n  proxy:\n", "\n  proxy:\n    labels:\n      probe: recreate\n", 1)
open(p, "w").write(s)
PY
}

# proxy_state: "<status> restarts=<n>" of the proxy container.
proxy_state() {
  docker inspect -f '{{.State.Status}} restarts={{.RestartCount}}' "$(compose ps -q proxy)"
}

# run_start: application_start.sh; prints its exit status on the last line.
run_start() {
  INSTANCE_ENV="$WORK/instance.env" DEPLOY_LOG="$WORK/deploy.log" COMPOSE_PROJECT_NAME="$TAG" \
    sh "$BUNDLE/scripts/application_start.sh" >"$WORK/start.log" 2>&1 && echo 0 || echo 1
}

start_stack() {
  [ "$(run_start)" = 0 ] || {
    echo "FAIL: application_start.sh failed" >&2
    tail -n 20 "$WORK/start.log" >&2
    FAILURES=$((FAILURES + 1))
  }
}

# proxy_id: the proxy container's id.
proxy_id() {
  compose ps -q proxy
}

# stays_up PHASE: ten seconds on, the proxy is running, never restarted.
stays_up() {
  sleep 10
  assert_eq "$1: the proxy is running and has not restarted" "running restarts=0" "$(proxy_state)"
  [ "$(proxy_state)" = "running restarts=0" ] || compose logs --tail 20 proxy >&2
}

# deploy DIR SECRET: a deploy of the revision in DIR in enforce mode, activity on.
deploy() {
  install_revision "$1"
  render enforce "$2" ""
  render_activity on
  start_stack
}

# served_certificate: the fingerprint of the certificate 443 serves.
served_certificate() {
  openssl s_client -connect "127.0.0.1:$PORT_TLS" </dev/null 2>/dev/null |
    openssl x509 -noout -fingerprint -sha256 2>/dev/null || true
}

# probe_header SECRET: the X-Probe response header on 443.
probe_header() {
  curl -sk -D - -o /dev/null --max-time 5 -H "X-Origin-Verify: $1" "https://127.0.0.1:$PORT_TLS/" |
    tr -d '\r' | awk 'tolower($1) == "x-probe:" { print $2 }'
}

# await_output WANT COMMAND...: the command's output, polled for up to five
# seconds until it is WANT.
await_output() {
  _await_output_want="$1"
  shift
  _await_output_i=0
  while [ "$_await_output_i" -lt 5 ]; do
    _await_output_got="$("$@")"
    [ "$_await_output_got" != "$_await_output_want" ] || break
    _await_output_i=$((_await_output_i + 1))
    sleep 1
  done
  echo "$_await_output_got"
}

# assert_container_file NAME HOST_FILE SERVICE PATH: the running SERVICE reads
# HOST_FILE's content at PATH.
assert_container_file() {
  assert_eq "$1: $3 reads the host's $4" "$(cksum <"$2")" \
    "$(compose exec -T "$3" cat "$4" 2>/dev/null | cksum)"
}

check_new_certificate() {
  new_certificate
  start_stack
  _check_new_certificate_want="$(openssl x509 -noout -fingerprint -sha256 -in "$WORK/tls/fullchain.pem")"
  assert_eq "renewed certificate: 443 serves it" "$_check_new_certificate_want" \
    "$(await_output "$_check_new_certificate_want" served_certificate)"
}

check_frontend_config() {
  render_config 'window.grampsjsConfig = {"probe": true};'
  assert_container_file "rewritten config.js" "$WORK/config.js" grampsweb /app/static/config.js
}

# check_changed_bundle SECRET: a deploy that changes the proxy's three files.
check_changed_bundle() {
  _check_changed_bundle_dir="$WORK/revision"
  new_revision "$_check_changed_bundle_dir"
  deploy "$_check_changed_bundle_dir" "$1"
  assert_container_file "changed bundle" "$_check_changed_bundle_dir/nginx-main.conf" proxy /etc/nginx/nginx.conf
  assert_container_file "changed bundle" "$_check_changed_bundle_dir/nginx.conf" proxy /etc/nginx/conf.d/default.conf
  assert_container_file "changed bundle" "$_check_changed_bundle_dir/activity.js" proxy /etc/nginx/activity.js
  assert_eq "changed bundle: the new nginx.conf is served" "deployed" "$(await_output deployed probe_header "$1")"
  token_refresh "$1"
  assert_eq "changed bundle: the new activity.js names the subject" "yes" \
    "$(grep -q 'user=probemarker' "$WORK/log/user-activity.log" && echo yes || echo no)"
}

# check_removed_maps OLD_SECRET NEW_SECRET: maps written as new files.
check_removed_maps() {
  rm "${WORK:?}/proxy/origin-secret.map" "${WORK:?}/proxy/origin-enforce.map" "${WORK:?}/proxy/activity.map"
  render enforce "$2" ""
  render_activity on
  start_stack
  assert_eq "maps replaced: the new secret is served" "200" "$(await_status 200 -H "X-Origin-Verify: $2" "https://127.0.0.1:$PORT_TLS/")"
  assert_eq "maps replaced: the old secret is refused" "403" "$(await_status 403 -H "X-Origin-Verify: $1" "https://127.0.0.1:$PORT_TLS/")"
}

# check_replaced_files: the running containers read a file however it was
# written. The certificate comes first: application_start.sh reloads only a
# configuration the running proxy accepts, which a replaced file can break.
check_replaced_files() {
  _check_replaced_files_id="$(proxy_id)"
  check_new_certificate
  check_frontend_config
  check_changed_bundle "$SECRET_B"
  check_removed_maps "$SECRET_B" "$SECRET_C"
  assert_eq "replaced files: the proxy container is the same" "$_check_replaced_files_id" "$(proxy_id)"
  install_revision "$BUNDLE"
}

main() {
  if ! docker info >/dev/null 2>&1; then
    echo "skip: no Docker daemon"
    return 0
  fi
  IMAGE="$(proxy_image)"
  if ! docker image inspect "$IMAGE" >/dev/null 2>&1 && ! docker pull -q "$IMAGE" >/dev/null 2>&1; then
    echo "skip: cannot pull $IMAGE"
    return 0
  fi
  readonly IMAGE
  setup

  # 1. First start, log mode.
  render log "$SECRET_A" ""
  render_activity off
  render_oidc_secret
  start_stack
  stays_up "log mode, first start"
  assert_eq "log mode: 443 serves without the header" "200" "$(status "https://127.0.0.1:$PORT_TLS/")"
  assert_eq "log mode: 443 serves with the secret" "200" "$(status -H "X-Origin-Verify: $SECRET_A" "https://127.0.0.1:$PORT_TLS/")"
  assert_eq "log mode: the loopback listener serves" "200" "$(status "http://127.0.0.1:$PORT_LOOP/")"
  assert_eq "log mode: validate_service.sh passes" "ok" "$(validate)"
  assert_eq "a provider secret reaches the app unchanged" "$OIDC_SECRET" \
    "$(compose exec -T grampsweb printenv GRAMPSWEB_OIDC_GOOGLE_CLIENT_SECRET 2>/dev/null || true)"
  token_refresh "$SECRET_A"
  assert_eq "activity switch off: nothing is logged" "0" "$(activity_lines)"

  # 2. The update path: maps rewritten in place under the running proxy, no
  # recreate, then application_start.sh (nginx -t and reload).
  _main_id="$(proxy_id)"
  render enforce "$SECRET_B" ""
  render_activity on
  start_stack
  assert_eq "in-place update: the proxy container is the same" "$_main_id" "$(proxy_id)"
  assert_eq "in-place update: no header is 403" "403" "$(await_status 403 "https://127.0.0.1:$PORT_TLS/")"
  assert_eq "in-place update: the new secret is served" "200" "$(await_status 200 -H "X-Origin-Verify: $SECRET_B" "https://127.0.0.1:$PORT_TLS/")"
  assert_eq "in-place update: the old secret is refused" "403" "$(await_status 403 -H "X-Origin-Verify: $SECRET_A" "https://127.0.0.1:$PORT_TLS/")"
  assert_eq "in-place update: validate_service.sh passes" "ok" "$(validate)"
  token_refresh "$SECRET_B"
  assert_eq "activity switched on in place: the token request is logged" "1" "$(activity_lines)"

  # 3. Files replaced or rewritten under the running containers.
  check_replaced_files

  # 4. A recreate with changed maps.
  render enforce "$SECRET_B" "$EXTRA,$SECRET_A"
  compose up -d --force-recreate proxy >/dev/null 2>&1
  start_stack
  stays_up "enforce mode, proxy recreated with changed maps"
  assert_eq "enforce: 443 without the header is 403" "403" "$(status "https://127.0.0.1:$PORT_TLS/")"
  assert_eq "enforce: the current secret is served" "200" "$(status -H "X-Origin-Verify: $SECRET_B" "https://127.0.0.1:$PORT_TLS/")"
  assert_eq "enforce: an extra secret is served" "200" "$(status -H "X-Origin-Verify: $EXTRA" "https://127.0.0.1:$PORT_TLS/")"
  assert_eq "enforce: the loopback listener serves without it" "200" "$(status "http://127.0.0.1:$PORT_LOOP/")"
  assert_eq "enforce mode: validate_service.sh passes" "ok" "$(validate)"

  # 5. A map nginx rejects fails the deploy; the running proxy is untouched,
  # even though a changed service makes `up -d` want to recreate it.
  _main_id="$(proxy_id)"
  cp "$WORK/docker-compose.yml" "$WORK/docker-compose.yml.good"
  change_proxy_service
  cp "$WORK/proxy/origin-secret.map" "$WORK/proxy/origin-secret.map.good"
  printf '"broken" 1\ndefault 0;\n' >"$WORK/proxy/origin-secret.map"
  assert_eq "an invalid map fails the deploy" "1" "$(run_start)"
  assert_eq "the pre-flight error is in the deploy output" "yes" "$(grep -q 'emerg' "$WORK/start.log" && echo yes || echo no)"
  assert_eq "an invalid map: the same proxy container" "$_main_id" "$(proxy_id)"
  assert_eq "an invalid map: it still serves the previous secret" "200" "$(status -H "X-Origin-Verify: $SECRET_B" "https://127.0.0.1:$PORT_TLS/")"
  cp "$WORK/proxy/origin-secret.map.good" "$WORK/proxy/origin-secret.map"

  # 6. The v1.8.0 failure: a nginx.conf without map_hash_bucket_size, with the
  # real 48-character secret, fails the pre-flight, not the running proxy.
  cp "$WORK/proxy/conf.d/default.conf" "$WORK/nginx.conf.good"
  grep -v '^map_hash_bucket_size' "$WORK/nginx.conf.good" >"$WORK/proxy/conf.d/default.conf"
  assert_eq "a config that cannot hash the secret fails the deploy" "1" "$(run_start)"
  assert_eq "the nginx error names the hash bucket" "yes" "$(grep -q 'map_hash_bucket_size' "$WORK/start.log" && echo yes || echo no)"
  assert_eq "the same proxy container is still running" "$_main_id" "$(proxy_id)"
  assert_eq "and still answers on 443" "200" "$(status -H "X-Origin-Verify: $SECRET_B" "https://127.0.0.1:$PORT_TLS/")"
  cp "$WORK/nginx.conf.good" "$WORK/proxy/conf.d/default.conf"
  cp "$WORK/docker-compose.yml.good" "$WORK/docker-compose.yml"
  finish
}

main "$@"
