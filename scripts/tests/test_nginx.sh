#!/bin/sh
# Runs build/app/bundle/nginx.conf in the pinned nginx image and checks the
# origin secret. Enforcing: the public listener (443) answers 403 without the
# secret or with a wrong one, from any source address, and serves with the
# current or an extra one. Logging: it serves everything and logs the result
# per request. After the map files are rewritten in place, a reload switches
# the mode. The plain listener (8080, published on loopback only) serves
# without the secret, and the secret never reaches the app. With the activity
# switch on, token requests, provider sign-in callbacks and accepted app loads
# on 443, and nothing else, are logged to a file with the bearer token's
# subject; an account link is not. A stand-in app echoes the header it receives
# and answers a callback or an app load as its "case" argument says.
# Skipped without a reachable Docker daemon or the image.
set -eu

TESTS_DIR="$(
  unset CDPATH
  cd -- "$(dirname -- "$0")" && pwd
)"
readonly TESTS_DIR
readonly BUNDLE="$TESTS_DIR/../../build/app/bundle"
# shellcheck source=lib.sh
. "$TESTS_DIR/lib.sh"

readonly SECRET="s3cret-value"
readonly EXTRA="older-value"
readonly TAG="gramps-nginx-test-$$"
readonly CALLBACK="/api/oidc/callback"
readonly PROVIDER_CODE="provider-auth-code"
readonly SUBJECT="0b9f6c1e-5a2d-4c7b-9e31-2f4a8d6c1b05"
readonly UA_NOTIFIER="gramps-web-notifier"
readonly UA_FIREFOX="Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
readonly UA_CHROME="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
readonly UA_EDGE="$UA_CHROME Edg/140.0"
readonly UA_SAFARI="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"

WORK="$(mktemp -d "${TMPDIR:-/tmp}/gramps-test.XXXXXX")"
cleanup() {
  docker rm -f "$TAG-proxy" "$TAG-app" >/dev/null 2>&1 || true
  docker network rm "$TAG-local" "$TAG-remote" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

# The proxy image pin has one source, the compose file.
proxy_image() {
  awk '$1 == "proxy:" { in_svc = 1 } in_svc && $1 == "image:" { print $2; exit }' "$BUNDLE/docker-compose.yml"
}

# probe NETWORK ARGS...: the HTTP status curl gets from a client on NETWORK.
probe() {
  _probe_net="$1"
  shift
  docker run --rm --network "$_probe_net" --entrypoint curl "$IMAGE" -sk -o /dev/null -w '%{http_code}' --max-time 5 "$@" || true
}

# body NETWORK ARGS...: the response body.
body() {
  _body_net="$1"
  shift
  docker run --rm --network "$_body_net" --entrypoint curl "$IMAGE" -sk --max-time 5 "$@" || true
}

# b64url TEXT: TEXT in unpadded base64url.
b64url() {
  printf '%s' "$1" | base64 | tr -d '\n=' | tr '+/' '-_'
}

# jwt PAYLOAD: an unsigned token carrying PAYLOAD.
jwt() {
  printf '%s.%s.sig' "$(b64url '{"alg":"none"}')" "$(b64url "$1")"
}

log_count() {
  if [ -f "$WORK/log/user-activity.log" ]; then
    awk 'END { print NR }' "$WORK/log/user-activity.log"
  else
    echo 0
  fi
}

# public_post PATH CURL_ARGS...: the status of a POST on 443 carrying the secret.
public_post() {
  _public_post_path="$1"
  shift
  probe "$TAG-remote" -X POST -H "X-Origin-Verify: $SECRET" "$@" "https://$REMOTE_IP$_public_post_path"
}

# public_get PATH CURL_ARGS...: the status of a GET on 443 carrying the secret.
public_get() {
  _public_get_path="$1"
  shift
  probe "$TAG-remote" -H "X-Origin-Verify: $SECRET" "$@" "https://$REMOTE_IP$_public_get_path"
}

# new_line COUNT: the activity log line added after the first COUNT, without its
# timestamp. The log is written after the response, so it is polled for.
new_line() {
  _new_line_i=0
  while [ "$(log_count)" -le "$1" ]; do
    [ "$_new_line_i" -lt 10 ] || return 0
    _new_line_i=$((_new_line_i + 1))
    sleep 0.5
  done
  tail -n 1 "$WORK/log/user-activity.log" | sed 's/^[^ ]* //'
}

# logged PATH CURL_ARGS...: the line that POST adds to the activity log.
logged() {
  _logged_before="$(log_count)"
  public_post "$@" >/dev/null
  new_line "$_logged_before"
}

# logged_get PATH CURL_ARGS...: the line that GET adds to the activity log.
logged_get() {
  _logged_get_before="$(log_count)"
  public_get "$@" >/dev/null
  new_line "$_logged_get_before"
}

# refresh_line TOKEN: the line logged for a token refresh carrying TOKEN.
refresh_line() {
  logged /api/token/refresh/ -A curl -H "Authorization: Bearer $1"
}

check_subjects() {
  _check_subjects_token="$(jwt "{\"n\":\"??>~~?\",\"sub\":\"$SUBJECT\"}")"
  assert_eq "the test token exercises the base64url alphabet" "yes" \
    "$(case "$_check_subjects_token" in (*[-_]*) echo yes ;; (*) echo no ;; esac)"
  assert_eq "a refresh with a token logs its subject" "/api/token/refresh/ 200 user=$SUBJECT client=other" \
    "$(refresh_line "$_check_subjects_token")"
  assert_eq "a sign-in without a token logs user=-, with the app's status" "/api/token/ 403 user=- client=other" \
    "$(logged /api/token/ -A curl)"
  assert_eq "the line starts with an ISO 8601 time" "yes" \
    "$(tail -n 1 "$WORK/log/user-activity.log" 2>/dev/null |
      grep -qE '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2} ' && echo yes || echo no)"

  _check_subjects_anon="/api/token/refresh/ 200 user=- client=other"
  assert_eq "a header that is not a token logs user=-" "$_check_subjects_anon" "$(refresh_line notatoken)"
  assert_eq "a header naming a second token logs user=-" "$_check_subjects_anon" \
    "$(refresh_line "$_check_subjects_token, Bearer $_check_subjects_token")"
  assert_eq "a token followed by another word logs user=-" "$_check_subjects_anon" \
    "$(refresh_line "$_check_subjects_token x")"
  assert_eq "a payload that is not JSON logs user=-" "$_check_subjects_anon" "$(refresh_line "$(jwt hello)")"
  assert_eq "a payload that is not base64 logs user=-" "$_check_subjects_anon" "$(refresh_line 'a.!!!.c')"
  assert_eq "a null payload logs user=-" "$_check_subjects_anon" "$(refresh_line "$(jwt null)")"
  assert_eq "a payload without a subject logs user=-" "$_check_subjects_anon" "$(refresh_line "$(jwt '{}')")"
  assert_eq "a subject that is not a string logs user=-" "$_check_subjects_anon" "$(refresh_line "$(jwt '{"sub":7}')")"
  assert_eq "a subject that could forge a field logs user=-" "$_check_subjects_anon" \
    "$(refresh_line "$(jwt '{"sub":"a client=edge"}')")"
  assert_eq "an over-long subject logs user=-" "$_check_subjects_anon" \
    "$(refresh_line "$(jwt "{\"sub\":\"$SUBJECT$SUBJECT\"}")")"
}

# check_client NAME USER_AGENT
check_client() {
  assert_eq "client $1" "/api/token/ 403 user=- client=$1" "$(logged /api/token/ -A "$2")"
}

# Only the last request below is a token POST on the public listener, so it
# must add the only line.
check_unlogged() {
  _check_unlogged_before="$(log_count)"
  probe "$TAG-remote" -H "X-Origin-Verify: $SECRET" "https://$REMOTE_IP/api/token/" >/dev/null
  probe "$TAG-remote" -H "X-Origin-Verify: $SECRET" "https://$REMOTE_IP/api/token/refresh/" >/dev/null
  public_post / >/dev/null
  public_post /api/token >/dev/null
  public_post /API/TOKEN/ >/dev/null
  public_post /api/token/create_owner/ >/dev/null
  public_post /api/metadata/ >/dev/null
  probe "$TAG-local" "http://$LOCAL_IP:8080/api/metadata/" >/dev/null
  probe "$TAG-local" -X POST "http://$LOCAL_IP:8080/api/token/" >/dev/null
  probe "$TAG-local" -X POST "http://$LOCAL_IP:8080/api/token/refresh/" >/dev/null
  logged /api/token/ -A curl >/dev/null
  assert_eq "other methods and paths and the 8080 listener log nothing" "1" "$(($(log_count) - _check_unlogged_before))"
}

check_app_loads() {
  assert_eq "an app load with a token logs its subject" "/api/metadata/ 200 user=$SUBJECT client=other" \
    "$(logged_get /api/metadata/ -A curl -H "Authorization: Bearer $(jwt "{\"sub\":\"$SUBJECT\"}")")"
  _check_app_loads_before="$(log_count)"
  assert_eq "the app refuses an app load" "401" "$(public_get "/api/metadata/?case=refused")"
  logged /api/token/ -A curl >/dev/null
  assert_eq "a refused app load logs nothing" "1" "$(($(log_count) - _check_app_loads_before))"
}

# check_callback DESCRIPTION PROVIDER CASE STATUS
check_callback() {
  assert_eq "$1" "$CALLBACK/$2 $4 user=- client=other" \
    "$(logged_get "$CALLBACK/$2?case=$3&code=$PROVIDER_CODE" -A curl)"
}

# Only the last request below is a logged one, so it must add the only line.
check_callbacks_unlogged() {
  _check_callbacks_unlogged_before="$(log_count)"
  assert_eq "an account link redirects" "302" "$(public_get "$CALLBACK/google?case=link")"
  assert_eq "a failed account link redirects" "302" "$(public_get "$CALLBACK/google?case=linkfail")"
  public_post "$CALLBACK/google?case=signin" >/dev/null
  public_get "$CALLBACK/github?case=signin" >/dev/null
  public_get "$CALLBACK/GOOGLE?case=signin" >/dev/null
  public_get "$CALLBACK/google/more?case=signin" >/dev/null
  public_get /api/oidc/login/?provider=google >/dev/null
  probe "$TAG-local" "http://$LOCAL_IP:8080$CALLBACK/google?case=signin" >/dev/null
  logged_get "$CALLBACK/google?case=refused" >/dev/null
  assert_eq "links, POSTs, other providers and paths, and 8080 log nothing" "1" \
    "$(($(log_count) - _check_callbacks_unlogged_before))"
}

check_callbacks() {
  check_callback "a Google sign-in redirect is logged" google signin 302
  check_callback "a Microsoft sign-in redirect is logged" microsoft signin 302
  check_callback "a failed provider exchange is logged" google refused 401
  check_callback "a disabled account is logged" microsoft review 200
  check_callbacks_unlogged
  assert_eq "no code reaches the activity log" "0" \
    "$(grep -cE "$PROVIDER_CODE|gramps-one-time-code|gramps-link-code" "$WORK/log/user-activity.log" || true)"
  assert_eq "the public log records a callback's path" "yes" \
    "$(docker logs "$TAG-proxy" 2>&1 | grep -q " \"$CALLBACK/google\"\$" && echo yes || echo no)"
  assert_eq "and not its query string, which carries the provider's code" "0" \
    "$(docker logs "$TAG-proxy" 2>&1 | grep -c "$PROVIDER_CODE" || true)"
  public_get "/?kept=query" >/dev/null
  assert_eq "the public log keeps any other query string" "yes" \
    "$(docker logs "$TAG-proxy" 2>&1 | grep -q '"/?kept=query"$' && echo yes || echo no)"
}

check_refused() {
  _check_refused_before="$(log_count)"
  assert_eq "a token POST without the secret: 403" "403" \
    "$(probe "$TAG-remote" -X POST "https://$REMOTE_IP/api/token/")"
  sleep 1
  assert_eq "a callback without the secret: 403" "403" \
    "$(probe "$TAG-remote" "https://$REMOTE_IP$CALLBACK/google?case=signin")"
  sleep 1
  assert_eq "a refused request is not logged" "0" "$(($(log_count) - _check_refused_before))"
  assert_eq "the same POST with the secret is logged" "/api/token/ 403 user=- client=other" \
    "$(logged /api/token/ -A curl)"
}

check_switch_off() {
  printf 'default 0;\n' >"$WORK/activity.map"
  docker exec "$TAG-proxy" nginx -s reload >/dev/null 2>&1
  sleep 1
  _check_switch_off_before="$(log_count)"
  public_post /api/token/ >/dev/null
  public_post /api/token/refresh/ >/dev/null
  public_get "$CALLBACK/google?case=signin" >/dev/null
  public_get /api/metadata/ >/dev/null
  sleep 1
  assert_eq "switch off after reload: nothing logged" "0" "$(($(log_count) - _check_switch_off_before))"
}

check_activity() {
  check_subjects
  check_client firefox "$UA_FIREFOX"
  check_client edge "$UA_EDGE"
  check_client chrome "$UA_CHROME"
  check_client safari "$UA_SAFARI"
  check_client notifier "$UA_NOTIFIER"
  check_client firefox "$UA_FIREFOX $UA_NOTIFIER"
  check_unlogged
  check_callbacks
  check_app_loads
  check_refused
  check_switch_off
}

start_stack() {
  mkdir -p "$WORK/tls" "$WORK/log"
  printf 'default 1;\n' >"$WORK/activity.map"
  openssl req -x509 -newkey rsa:2048 -nodes -subj /CN=origin.example.org -days 1 \
    -keyout "$WORK/tls/privkey.pem" -out "$WORK/tls/fullchain.pem" 2>/dev/null
  printf '"%s" 1;\n"%s" 1;\ndefault 0;\n' "$SECRET" "$EXTRA" >"$WORK/origin-secret.map"
  printf 'default 1;\n' >"$WORK/origin-enforce.map"
  cat >"$WORK/app.conf" <<'CONF'
server {
    listen 5000;
    location = /api/token/ {
        return 403;
    }
    location = /api/metadata/ {
        if ($arg_case = refused) {
            return 401;
        }
        return 200 "{}";
    }
    location ~ ^/api/oidc/callback/ {
        if ($arg_case = signin) {
            return 302 "https://origin.example.org/oidc/complete#code=gramps-one-time-code";
        }
        if ($arg_case = link) {
            return 302 "https://origin.example.org/oidc/complete#link_code=gramps-link-code";
        }
        if ($arg_case = linkfail) {
            return 302 "https://origin.example.org/oidc/complete#error=link_failed";
        }
        if ($arg_case = refused) {
            return 401;
        }
        if ($arg_case = review) {
            return 200 "Account Under Review";
        }
        return 404;
    }
    location / {
        return 200 "app saw secret=[$http_x_origin_verify]";
    }
}
CONF
  # "Remote" callers come from a public-looking subnet, "local" ones from a
  # private bridge: neither may skip the secret on 443.
  docker network create --subnet 198.51.100.0/24 "$TAG-remote" >/dev/null
  docker network create "$TAG-local" >/dev/null
  docker run -d --name "$TAG-app" --network "$TAG-local" --network-alias grampsweb \
    -v "$WORK/app.conf:/etc/nginx/conf.d/default.conf:ro" "$IMAGE" >/dev/null
  docker run -d --name "$TAG-proxy" --network "$TAG-local" \
    -v "$BUNDLE/nginx-main.conf:/etc/nginx/nginx.conf:ro" \
    -v "$BUNDLE/nginx.conf:/etc/nginx/conf.d/default.conf:ro" \
    -v "$BUNDLE/activity.js:/etc/nginx/activity.js:ro" \
    -v "$WORK/activity.map:/etc/nginx/activity.map:ro" \
    -v "$WORK/log:/var/log/gramps" \
    -v "$WORK/origin-secret.map:/etc/nginx/origin-secret.map:ro" \
    -v "$WORK/origin-enforce.map:/etc/nginx/origin-enforce.map:ro" \
    -v "$WORK/tls:/etc/gramps/tls:ro" "$IMAGE" >/dev/null
  docker network connect "$TAG-remote" "$TAG-proxy"
}

address() {
  docker inspect -f "{{(index .NetworkSettings.Networks \"$TAG-$1\").IPAddress}}" "$TAG-proxy"
}

# Waits for the proxy to answer on the plain listener.
wait_ready() {
  _wait_ready_i=0
  while [ "$_wait_ready_i" -lt 20 ]; do
    [ "$(probe "$TAG-local" "http://$LOCAL_IP:8080/")" = 200 ] && return 0
    _wait_ready_i=$((_wait_ready_i + 1))
    sleep 1
  done
  docker logs "$TAG-proxy" >&2 || true
  return 1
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
  start_stack
  LOCAL_IP="$(address local)"
  REMOTE_IP="$(address remote)"
  wait_ready || {
    echo "FAIL: the proxy did not start" >&2
    FAILURES=$((FAILURES + 1))
    finish
  }

  assert_eq "443, no secret, public-looking source: 403" "403" "$(probe "$TAG-remote" "https://$REMOTE_IP/")"
  assert_eq "443, wrong secret: 403" "403" "$(probe "$TAG-remote" -H 'X-Origin-Verify: nope' "https://$REMOTE_IP/")"
  assert_eq "443, no secret, private source: 403" "403" "$(probe "$TAG-local" "https://$LOCAL_IP/")"
  assert_eq "443, right secret: served" "200" "$(probe "$TAG-remote" -H "X-Origin-Verify: $SECRET" "https://$REMOTE_IP/")"
  assert_eq "the app never receives the secret" "app saw secret=[]" \
    "$(body "$TAG-remote" -H "X-Origin-Verify: $SECRET" "https://$REMOTE_IP/")"
  assert_eq "443, an extra accepted secret: served" "200" "$(probe "$TAG-remote" -H "X-Origin-Verify: $EXTRA" "https://$REMOTE_IP/")"
  assert_eq "8080, no secret: served (loopback health listener)" "200" "$(probe "$TAG-local" "http://$LOCAL_IP:8080/")"
  assert_eq "the public log line records the result" "yes" \
    "$(docker logs "$TAG-proxy" 2>&1 | grep -q 'origin_secret=0 enforce=1 403' && echo yes || echo no)"
  check_activity

  # Log mode, switched the way the deploy does it: rewrite in place, reload.
  printf 'default 0;\n' >"$WORK/origin-enforce.map"
  docker exec "$TAG-proxy" nginx -s reload >/dev/null 2>&1
  sleep 1
  assert_eq "log mode after reload, no secret: served, not 403" "200" "$(probe "$TAG-remote" "https://$REMOTE_IP/")"
  assert_eq "log mode, wrong secret: served" "200" "$(probe "$TAG-remote" -H 'X-Origin-Verify: nope' "https://$REMOTE_IP/")"
  assert_eq "log mode records the mismatch without denying it" "yes" \
    "$(docker logs "$TAG-proxy" 2>&1 | grep -q 'origin_secret=0 enforce=0 200' && echo yes || echo no)"
  assert_eq "log mode records a matching secret" "yes" \
    "$(probe "$TAG-remote" -H "X-Origin-Verify: $SECRET" "https://$REMOTE_IP/" >/dev/null; docker logs "$TAG-proxy" 2>&1 | grep -q 'origin_secret=1 enforce=0 200' && echo yes || echo no)"
  finish
}

main "$@"
