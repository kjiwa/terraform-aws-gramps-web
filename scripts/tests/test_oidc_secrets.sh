#!/bin/sh
# Tests for the sign-in provider secrets on the instance: after_install.sh
# appends to secrets.env the client secret of each provider app.env names, from
# the SSM parameter beside the frontend config, and fails while one still holds
# Terraform's placeholder or cannot be written single-quoted. The function is
# cut out of after_install.sh (the script runs main on load).
set -eu

TESTS_DIR="$(
  unset CDPATH
  cd -- "$(dirname -- "$0")" && pwd
)"
readonly TESTS_DIR
readonly HOOK="$TESTS_DIR/../../build/app/bundle/scripts/after_install.sh"
readonly SSM_TF="$TESTS_DIR/../../modules/compute/ssm.tf"
# shellcheck source=lib.sh
. "$TESTS_DIR/lib.sh"

WORK="$(mktemp -d "${TMPDIR:-/tmp}/gramps-test.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

readonly GOOGLE_ID='GRAMPSWEB_OIDC_GOOGLE_CLIENT_ID="google-id"'
readonly MICROSOFT_ID='GRAMPSWEB_OIDC_MICROSOFT_CLIENT_ID="microsoft-id"'
readonly BEFORE='GRAMPSWEB_SECRET_KEY=key'
# Echoes the parameter name as the value, so a line shows what was read.
# shellcheck disable=SC2016 # the stub body is code for the child shell
readonly ECHO_STUB='ssm_value() { printf "%s\n" "$1" >>"$WORK/reads"; printf "value-of-%s" "$1"; }'

placeholder() {
  sed -n 's/^readonly OIDC_SECRET_PLACEHOLDER="\(.*\)"$/\1/p' "$HOOK"
}

# render CODE APP_ENV_LINE...: runs write_oidc_secrets with ssm_value defined
# by CODE over an app.env holding the lines.
render() {
  _render_code="$1"
  shift
  printf '%s\n' 'GRAMPSWEB_TREE="main"' "$@" >"$WORK/app.env"
  printf '%s\n' "$BEFORE" >"$WORK/secrets.env"
  rm -f "$WORK/reads" "$WORK/log"
  _render_fn="$(awk '/^write_oidc_secrets\(\) \{/ { p = 1 } p { print } p && /^}/ { exit }' "$HOOK")"
  WORK="$WORK" sh -c "set -eu
log() { printf '%s\n' \"\$*\" >>\"\$WORK/log\"; }
COMPOSE_DIR=\"\$WORK\"
SSM_FRONTEND_CONFIG_PARAM=/gramps-web/prod/frontend-config
OIDC_SECRET_PLACEHOLDER='$(placeholder)'
$_render_code
$_render_fn
write_oidc_secrets"
}

secrets_env() {
  cat "$WORK/secrets.env"
}

main() {
  assert_status "no provider succeeds" 0 render "$ECHO_STUB"
  assert_eq "no provider reads nothing" "" "$(cat "$WORK/reads" 2>/dev/null || true)"
  assert_eq "no provider leaves secrets.env alone" "$BEFORE" "$(secrets_env)"

  assert_status "a provider succeeds" 0 render "$ECHO_STUB" "$GOOGLE_ID"
  assert_eq "a provider appends its secret, read beside the frontend config" \
    "$BEFORE
GRAMPSWEB_OIDC_GOOGLE_CLIENT_SECRET='value-of-/gramps-web/prod/oidc-google-client-secret'" \
    "$(secrets_env)"

  assert_status "both providers succeed" 0 render "$ECHO_STUB" "$GOOGLE_ID" "$MICROSOFT_ID"
  assert_eq "both providers append both secrets" \
    "$BEFORE
GRAMPSWEB_OIDC_GOOGLE_CLIENT_SECRET='value-of-/gramps-web/prod/oidc-google-client-secret'
GRAMPSWEB_OIDC_MICROSOFT_CLIENT_SECRET='value-of-/gramps-web/prod/oidc-microsoft-client-secret'" \
    "$(secrets_env)"

  # shellcheck disable=SC2016 # the stub body is code for the child shell
  _main_stub='ssm_value() { case "$1" in *microsoft*) printf "%s" "'"$(placeholder)"'" ;; *) printf secret ;; esac; }'
  assert_status "the placeholder fails the deploy" 1 render "$_main_stub" "$GOOGLE_ID" "$MICROSOFT_ID"
  assert_eq "the placeholder appends nothing" "$BEFORE" "$(secrets_env)"
  assert_eq "the error names the parameter" "1" \
    "$(grep -c '^ERROR: .*/gramps-web/prod/oidc-microsoft-client-secret' "$WORK/log" 2>/dev/null || true)"

  for _main_bad in "it's" "two
lines"; do
    assert_status "a secret secrets.env cannot carry fails the deploy" 1 \
      render "ssm_value() { printf '%s' \"$_main_bad\"; }" "$GOOGLE_ID"
    assert_eq "and appends nothing" "$BEFORE" "$(secrets_env)"
    assert_eq "and the error names the parameter" "1" \
      "$(grep -c '^ERROR: /gramps-web/prod/oidc-google-client-secret' "$WORK/log" 2>/dev/null || true)"
  done

  assert_status "a failed read fails the deploy" 1 render 'ssm_value() { return 1; }' "$GOOGLE_ID"
  assert_eq "a failed read appends nothing" "$BEFORE" "$(secrets_env)"

  assert_eq "the hook and Terraform agree on the placeholder" \
    "$(sed -n '/^resource "aws_ssm_parameter" "oidc_client_secret"/,/^}/s/^  value *= "\(.*\)"$/\1/p' "$SSM_TF")" \
    "$(placeholder)"
  assert_eq "the placeholder is set" "1" "$([ -n "$(placeholder)" ] && echo 1 || echo 0)"
  assert_eq "after_install appends the secrets after writing secrets.env" "write_oidc_secrets" \
    "$(awk '/^  write_env_file / { getline; print $1; exit }' "$HOOK")"
  finish
}

main "$@"
