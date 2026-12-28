#!/bin/sh
# Tests for the activity log switch on the instance: after_install.sh renders
# the nginx map from the SSM parameter beside the frontend config, off unless
# the parameter is exactly `on`. The function is cut out of after_install.sh
# (the script runs main on load).
set -eu

TESTS_DIR="$(
  unset CDPATH
  cd -- "$(dirname -- "$0")" && pwd
)"
readonly TESTS_DIR
readonly HOOK="$TESTS_DIR/../../build/app/bundle/scripts/after_install.sh"
# shellcheck source=lib.sh
. "$TESTS_DIR/lib.sh"

WORK="$(mktemp -d "${TMPDIR:-/tmp}/gramps-test.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

# render CODE: runs render_user_activity with ssm_optional defined by CODE.
render() {
  _render_fn="$(awk '/^render_user_activity\(\) \{/ { p = 1 } p { print } p && /^}/ { exit }' "$HOOK")"
  sh -c "set -eu
log() { :; }
COMPOSE_DIR='$WORK'
SSM_FRONTEND_CONFIG_PARAM=/gramps-web/prod/frontend-config
$1
$_render_fn
render_user_activity"
}

# render_value VALUE: the map rendered for the parameter value VALUE.
render_value() {
  rm -f "$WORK/activity.map"
  render "ssm_optional() { printf '%s' '$1'; }" >/dev/null 2>&1 || true
  cat "$WORK/activity.map" 2>/dev/null || true
}

inode() {
  # shellcheck disable=SC2012 # the name is fixed
  ls -i "$WORK/activity.map" 2>/dev/null | awk '{ print $1 }'
}

main() {
  assert_eq "on logs" "default 1;" "$(render_value on)"
  assert_eq "off does not" "default 0;" "$(render_value off)"
  assert_eq "a missing parameter renders off" "default 0;" "$(render_value '')"
  assert_eq "any other value renders off" "default 0;" "$(render_value On)"

  # shellcheck disable=SC2016 # the stub body is code for the child shell
  render 'ssm_optional() { [ "$1" = /gramps-web/prod/user-activity ] && echo on; }' >/dev/null 2>&1 || true
  assert_eq "the parameter sits beside the frontend config" "default 1;" "$(cat "$WORK/activity.map" 2>/dev/null || true)"

  _main_inode="$(inode)"
  render 'ssm_optional() { :; }' >/dev/null 2>&1 || true
  assert_eq "a re-render keeps the inode: the proxy's single-file bind mount follows it" \
    "${_main_inode:-missing}" "$(inode)"

  assert_status "a failed read fails the deploy" 1 render 'ssm_optional() { return 1; }'
  assert_eq "after_install renders the switch" "1" "$(grep -c '^  render_user_activity$' "$HOOK" || true)"
  finish
}

main "$@"
