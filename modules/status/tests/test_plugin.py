import io
import json
import urllib.error
from unittest import mock

import plugin
import pytest


def respond(body):
    resp = mock.MagicMock()
    resp.read.return_value = (
        body if isinstance(body, bytes) else json.dumps(body).encode()
    )
    resp.__enter__.return_value = resp
    return resp


def http_error(code):
    return urllib.error.HTTPError("u", code, "err", {}, io.BytesIO(b""))


def authenticate(token="tok", min_role=None, **urlopen):
    headers = {"x-gramps-token": token} if token is not None else {}
    with (
        mock.patch.object(plugin.urllib.request, "urlopen", **urlopen) as m,
        mock.patch.object(plugin, "MIN_ROLE", min_role or plugin.MIN_ROLE),
    ):
        return plugin.authenticate(headers), m


def test_role_at_or_above_min_returns_name():
    name, m = authenticate(return_value=respond({"role": 3}))
    assert name == "editor"
    req = m.call_args.args[0]
    assert req.full_url == "https://gramps.example.org/api/users/-/"
    assert req.get_header("Authorization") == "Bearer tok"
    assert m.call_args.kwargs["timeout"] == 4


def test_role_exactly_min_is_allowed():
    name, _ = authenticate(return_value=respond({"role": 1}))
    assert name == "member"


def test_missing_token_is_none_without_a_call():
    name, m = authenticate(token=None)
    assert name is None
    m.assert_not_called()


@pytest.mark.parametrize("code", [401, 403])
def test_http_error_is_none(code):
    name, _ = authenticate(side_effect=http_error(code))
    assert name is None


@pytest.mark.parametrize(
    "exc", [urllib.error.URLError("down"), TimeoutError(), OSError("x")]
)
def test_transport_errors_are_none(exc):
    name, _ = authenticate(side_effect=exc)
    assert name is None


@pytest.mark.parametrize(
    "body", [b"not json", [1], {"role": "admin"}, {"role": None}, {}, 3]
)
def test_bad_payload_is_none(body):
    name, _ = authenticate(return_value=respond(body))
    assert name is None


def test_role_below_min_raises():
    with pytest.raises(PermissionError):
        authenticate(return_value=respond({"role": 0}))


def test_unconfirmed_and_disabled_are_below_guest():
    with pytest.raises(PermissionError):
        authenticate(return_value=respond({"role": -2}), min_role="guest")
    with pytest.raises(PermissionError):
        authenticate(return_value=respond({"role": -1}), min_role="guest")


def test_nobody_locks_every_role():
    with pytest.raises(PermissionError):
        authenticate(return_value=respond({"role": 5}), min_role="nobody")


def test_unknown_min_role_locks():
    with pytest.raises(PermissionError):
        authenticate(return_value=respond({"role": 5}), min_role="wizard")


def test_release_section_reports_the_version():
    facts = plugin.sections()["release"]()
    assert facts["title"] == "Release"
    assert facts["rows"][0]["value"] == "v26.1.0"
    assert facts["rows"][0]["caption"]


def test_release_value_is_null_when_version_unset():
    with mock.patch.object(plugin, "GRAMPS_WEB_VERSION", ""):
        assert plugin.release()["rows"][0]["value"] is None


@pytest.fixture
def no_token():
    with mock.patch.object(plugin, "_caller_token", None):
        yield


def test_authenticate_keeps_the_token_on_success(no_token):
    authenticate(return_value=respond({"role": 5}))
    assert plugin._caller_token == "tok"


def test_authenticate_drops_the_token_when_it_returns_none(no_token):
    authenticate(side_effect=http_error(401))
    assert plugin._caller_token is None


def test_authenticate_drops_the_token_when_the_role_is_too_low(no_token):
    with pytest.raises(PermissionError):
        authenticate(return_value=respond({"role": 0}))
    assert plugin._caller_token is None


def test_activity_section_passes_the_callers_token(no_token):
    authenticate(return_value=respond({"role": 5}))
    with mock.patch.object(plugin.activity, "collect") as collect:
        plugin.sections()["activity"]()
    group, token, site_url, role_names, now = collect.call_args.args
    assert group == "/gramps-web/user-activity"
    assert token == "tok"
    assert site_url == "https://gramps.example.org"
    assert role_names[4] == "owner"
    assert now.tzinfo is not None
    assert collect.call_args.kwargs == {
        "providers": ["google", "microsoft"],
        "notifier": False,
    }


def test_no_oidc_providers_reach_collect_as_an_empty_list():
    with (
        mock.patch.object(plugin, "OIDC_PROVIDERS", ""),
        mock.patch.object(plugin.activity, "collect") as collect,
    ):
        plugin.sections()["activity"]()
    assert collect.call_args.kwargs["providers"] == []


@pytest.mark.parametrize(("value", "expected"), [("", False), ("1", True)])
def test_the_notifier_setting_reaches_collect(value, expected):
    with (
        mock.patch.object(plugin, "NOTIFIER", value),
        mock.patch.object(plugin.activity, "collect") as collect,
    ):
        plugin.sections()["activity"]()
    assert collect.call_args.kwargs["notifier"] is expected


def test_activity_section_is_absent_without_a_log_group():
    with mock.patch.object(plugin, "USER_ACTIVITY_LOG_GROUP", ""):
        assert list(plugin.sections()) == ["release"]
