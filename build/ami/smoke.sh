#!/bin/sh
# Smoke check run on the Packer builder after provisioning and before the
# snapshot, so a bad image never becomes an AMI. Fails when any of these is
# missing, naming each:
#   - docker.service is active;
#   - every image given as an argument is in the local image store;
#   - the baked scripts are installed and their units enabled;
#   - logrotate and the activity log's policy are installed.
# It does not boot the finished AMI: cloud-init, user data, the volume attach
# and the app starting are left to the first launch.
#
#   smoke.sh IMAGE...
#
# SMOKE_ROOT prefixes the installed paths (tests).
set -eu

readonly SMOKE_ROOT="${SMOKE_ROOT:-}"
readonly SCRIPTS="gramps-spot-drain gramps-health-watchdog gramps-rightsize-watchdog keel-rightsize-check"
readonly UNITS="gramps-spot-drain.service gramps-health-watchdog.timer gramps-rightsize-watchdog.timer codedeploy-agent.service amazon-ssm-agent.service logrotate.timer"

FAILURES=0

fail() {
  echo "[smoke] FAIL: $*" >&2
  FAILURES=$((FAILURES + 1))
}

check_docker() {
  systemctl is-active --quiet docker || fail "docker.service is not active"
}

check_images() {
  for _check_images_ref in "$@"; do
    docker image inspect "$_check_images_ref" >/dev/null 2>&1 || fail "image $_check_images_ref is not present"
  done
}

check_scripts() {
  for _check_scripts_name in $SCRIPTS; do
    [ -x "$SMOKE_ROOT/usr/local/bin/$_check_scripts_name" ] || fail "$_check_scripts_name is not installed"
  done
}

check_rotation() {
  [ -x "$SMOKE_ROOT/usr/sbin/logrotate" ] || fail "logrotate is not installed"
  [ -f "$SMOKE_ROOT/etc/logrotate.d/gramps-user-activity" ] || fail "/etc/logrotate.d/gramps-user-activity is not present"
}

check_units() {
  for _check_units_name in $UNITS; do
    systemctl is-enabled --quiet "$_check_units_name" || fail "$_check_units_name is not enabled"
  done
}

main() {
  if [ "$#" -eq 0 ]; then
    echo "usage: $0 IMAGE..." >&2
    exit 2
  fi
  check_docker
  check_images "$@"
  check_scripts
  check_rotation
  check_units
  if [ "$FAILURES" -ne 0 ]; then
    echo "[smoke] $FAILURES check(s) failed" >&2
    exit 1
  fi
  echo "[smoke] ok: docker active, $# image(s), $(echo "$SCRIPTS" | wc -w | tr -d ' ') scripts, $(echo "$UNITS" | wc -w | tr -d ' ') units"
}

main "$@"
