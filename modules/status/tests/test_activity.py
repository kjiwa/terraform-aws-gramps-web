import datetime
import json
import urllib.error
from unittest import mock

import activity
import pytest

NOW = datetime.datetime(2026, 6, 15, 12, 0, tzinfo=datetime.UTC)
GROUP = "/gramps-web/user-activity"
SITE_URL = "https://gramps.example.org"
ROLE_NAMES = {3: "editor", 4: "owner"}
COUNT_LABELS = [
    "Active in 24 hours",
    "Active in 7 days",
    "Active in 30 days",
    "Active in 365 days",
    "Sign-ins in 30 days",
    "Failed sign-ins in 30 days",
]


def stamp(**ago):
    """A `last` value as Logs Insights returns it: UTC, no zone."""
    when = NOW - datetime.timedelta(**ago)
    return when.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def user(user_id, name, full_name="", role=3):
    return {"user_id": user_id, "name": name, "full_name": full_name, "role": role}


def fake_logs(last=(), statuses=(), state="Complete"):
    """A Logs client answering the two queries from (user, last) and (status, n)."""
    results = {
        activity.LAST_ACTIVE_QUERY: [{"user": u, "last": at} for u, at in last],
        activity.SIGN_IN_QUERY: [{"status": s, "n": str(n)} for s, n in statuses],
    }
    client = mock.MagicMock()
    client.start_query.side_effect = lambda **kw: {"queryId": kw["queryString"]}
    client.get_query_results.side_effect = lambda queryId: {
        "status": state,
        "results": [
            [{"field": k, "value": v} for k, v in row.items()]
            for row in results[queryId]
        ],
    }
    return client


def respond(body):
    resp = mock.MagicMock()
    resp.read.return_value = (
        body if isinstance(body, bytes) else json.dumps(body).encode()
    )
    resp.__enter__.return_value = resp
    return resp


def collect(client=None, users=(), token="tok", **urlopen):
    urlopen = urlopen or {"return_value": respond(list(users))}
    with (
        mock.patch.object(activity, "logs_client", return_value=client or fake_logs()),
        mock.patch.object(activity.urllib.request, "urlopen", **urlopen) as m,
    ):
        facts = activity.collect(GROUP, token, SITE_URL, ROLE_NAMES, NOW)
    return facts, m


def values(facts):
    return {row["label"]: row["value"] for row in facts["rows"]}


def inactive(facts):
    """The rows of the card's one group."""
    (group,) = facts["groups"]
    return group["rows"]


def test_windows_derive_from_last_active_times():
    last = [
        ("a", stamp(hours=1)),
        ("b", stamp(days=1)),
        ("c", stamp(days=1, milliseconds=1)),
        ("d", stamp(days=7)),
        ("e", stamp(days=30)),
        ("f", stamp(days=31)),
    ]
    facts, _ = collect(fake_logs(last=last))
    assert facts["title"] == "Activity"
    assert [row["label"] for row in facts["rows"]] == COUNT_LABELS
    assert [row["value"] for row in facts["rows"]][:4] == [2, 4, 5, 6]
    assert facts["groups"] == []


def test_queries_cover_their_lookback():
    client = fake_logs()
    collect(client)
    calls = {
        c.kwargs["queryString"]: c.kwargs for c in client.start_query.call_args_list
    }
    end = int(NOW.timestamp())
    for query, days in (
        (activity.LAST_ACTIVE_QUERY, 365),
        (activity.SIGN_IN_QUERY, 30),
    ):
        assert calls[query]["logGroupName"] == GROUP
        assert calls[query]["endTime"] == end
        assert calls[query]["startTime"] == end - days * 86400
        assert calls[query]["limit"] == 10000


def test_only_successful_refreshes_of_a_known_user_count_as_activity():
    assert 'uri = "/api/token/refresh/"' in activity.LAST_ACTIVE_QUERY
    assert 'status = "200"' in activity.LAST_ACTIVE_QUERY
    assert 'user != "-"' in activity.LAST_ACTIVE_QUERY


def test_user_row_shows_the_last_date_and_role():
    facts, _ = collect(
        fake_logs(last=[("a", "2026-06-12 23:59:59.999")]),
        users=[user("a", "ada", "Ada Example", role=4)],
    )
    assert facts["rows"][6:] == [
        {"label": "Ada Example", "value": "2026-06-12 UTC", "caption": "owner"}
    ]
    assert facts["groups"] == []


def test_shared_full_names_carry_the_username():
    facts, _ = collect(
        users=[
            user("a", "ada", "Ada Example"),
            user("b", "ada2", "ada example"),
            user("c", "cy", "Cy Example"),
        ]
    )
    assert [r["label"] for r in inactive(facts)] == [
        "Ada Example (ada)",
        "ada example (ada2)",
        "Cy Example",
    ]


def test_username_label_shared_with_a_full_name_stays_bare():
    facts, _ = collect(users=[user("a", "sam"), user("b", "other", "sam")])
    assert [r["label"] for r in inactive(facts)] == ["sam", "sam (other)"]


def test_user_labels_are_unique():
    users = [user("a", "ada", "Ada"), user("b", "bea", "Ada"), user("c", "Ada")]
    facts, _ = collect(fake_logs(last=[("a", stamp(days=1))]), users=users)
    labels = [r["label"] for r in facts["rows"] + inactive(facts)]
    assert len(labels) == len(COUNT_LABELS) + len(users)
    assert len(set(labels)) == len(labels)


def test_count_rows_say_what_they_measure():
    facts, _ = collect()
    captions = {row["label"]: row.get("caption") for row in facts["rows"]}
    assert "session" in captions["Active in 24 hours"]
    assert "accepted" in captions["Sign-ins in 30 days"]
    assert "refused" in captions["Failed sign-ins in 30 days"]


@pytest.mark.parametrize("full_name", ["", None])
def test_username_stands_in_for_an_empty_full_name(full_name):
    facts, _ = collect(users=[user("a", "ada", full_name, role=9)])
    assert inactive(facts) == [{"label": "ada", "value": "role 9"}]


def test_active_users_sort_by_recency_and_the_rest_fold_into_a_group():
    facts, _ = collect(
        fake_logs(last=[("old", stamp(days=40)), ("new", stamp(days=2))]),
        users=[
            user("z", "zed"),
            user("old", "olive"),
            user("b", "Bea"),
            user("new", "nina"),
            user("a", "abe"),
        ],
    )
    assert [r["label"] for r in facts["rows"][6:]] == ["nina", "olive"]
    assert facts["groups"] == [
        {
            "title": "No activity in 365 days (3)",
            "rows": [
                {"label": "abe", "value": "editor"},
                {"label": "Bea", "value": "editor"},
                {"label": "zed", "value": "editor"},
            ],
        }
    ]


def test_unmatched_user_is_counted_without_a_row():
    facts, _ = collect(
        fake_logs(last=[("gone", stamp(hours=1))]), users=[user("a", "ada")]
    )
    assert values(facts)["Active in 24 hours"] == 1
    assert facts["rows"][6:] == []
    assert [r["label"] for r in inactive(facts)] == ["ada"]


def test_sign_in_counts_by_status():
    facts, _ = collect(fake_logs(statuses=[("200", 12), ("403", 3), ("429", 7)]))
    assert values(facts)["Sign-ins in 30 days"] == 12
    assert values(facts)["Failed sign-ins in 30 days"] == 3


def test_sign_in_counts_are_zero_without_lines():
    facts, _ = collect()
    assert values(facts)["Sign-ins in 30 days"] == 0
    assert values(facts)["Failed sign-ins in 30 days"] == 0


def test_users_request_carries_the_callers_token():
    _, m = collect()
    req = m.call_args.args[0]
    assert req.full_url == "https://gramps.example.org/api/users/"
    assert req.get_header("Authorization") == "Bearer tok"
    assert req.get_header("Accept") == "application/json"
    assert m.call_args.kwargs["timeout"] == 4


@pytest.mark.parametrize(
    "urlopen",
    [
        {"side_effect": urllib.error.HTTPError("u", 403, "err", {}, None)},
        {"side_effect": urllib.error.URLError("down")},
        {"return_value": respond(b"not json")},
        {"return_value": respond({"users": []})},
    ],
)
def test_failed_users_call_keeps_the_counts(urlopen, capsys):
    facts, _ = collect(fake_logs(last=[("a", stamp(hours=1))]), **urlopen)
    assert [row["label"] for row in facts["rows"]] == COUNT_LABELS + ["Users"]
    assert facts["rows"][-1]["value"] == "Unavailable"
    assert facts["rows"][-1]["caption"]
    assert facts["groups"] == []
    assert "users_failed" in json.loads(capsys.readouterr().out)


def test_missing_token_keeps_the_counts_without_a_call(capsys):
    facts, m = collect(token=None)
    assert [row["label"] for row in facts["rows"]] == COUNT_LABELS + ["Users"]
    m.assert_not_called()
    assert "users_failed" in json.loads(capsys.readouterr().out)


def test_failed_query_raises():
    with pytest.raises(RuntimeError, match="Failed"):
        collect(fake_logs(state="Failed"))


def test_query_still_running_at_the_deadline_raises():
    with (
        mock.patch.object(activity, "WAIT_S", 0),
        pytest.raises(TimeoutError),
    ):
        collect(fake_logs(state="Running"))


def test_running_query_is_polled_until_complete():
    client = fake_logs()
    complete = client.get_query_results.side_effect
    pending = [{"status": "Scheduled"}, {"status": "Running"}]
    client.get_query_results.side_effect = lambda queryId: (
        pending.pop() if pending else complete(queryId)
    )
    with mock.patch.object(activity, "POLL_S", 0):
        facts, _ = collect(client)
    assert not pending
    assert values(facts)["Active in 365 days"] == 0


def test_row_limit_raises():
    with (
        mock.patch.object(activity, "ROW_LIMIT", 2),
        pytest.raises(RuntimeError, match="row limit"),
    ):
        collect(fake_logs(last=[("a", stamp(days=1)), ("b", stamp(days=1))]))
