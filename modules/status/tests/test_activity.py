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


TOKEN = "/api/token/"
GOOGLE = "/api/oidc/callback/google"
MICROSOFT = "/api/oidc/callback/microsoft"
UNCOUNTED = " The weekly post's own sign-ins are not counted."
BOTH = ("google", "microsoft")


def sign_in_line(uri, status, n, client="other"):
    return {"uri": uri, "status": status, "client": client, "n": str(n)}


def fake_logs(last=(), sign_ins=(), state="Complete"):
    """A Logs client answering the two queries from (user, last) and
    (uri, status, n[, client])."""
    results = {
        activity.LAST_ACTIVE_QUERY: [{"user": u, "last": at} for u, at in last],
        activity.SIGN_IN_QUERY: [sign_in_line(*line) for line in sign_ins],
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


def collect(
    client=None, users=(), token="tok", providers=(), notifier=False, **urlopen
):
    urlopen = urlopen or {"return_value": respond(list(users))}
    with (
        mock.patch.object(activity, "logs_client", return_value=client or fake_logs()),
        mock.patch.object(activity.urllib.request, "urlopen", **urlopen) as m,
    ):
        configured = {"providers": providers} if providers else {}
        if notifier:
            configured["notifier"] = True
        facts = activity.collect(GROUP, token, SITE_URL, ROLE_NAMES, NOW, **configured)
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


def test_only_successful_refreshes_and_app_loads_of_a_known_user_count_as_activity():
    assert (
        'filter uri in ["/api/token/refresh/", "/api/metadata/"]'
        ' and status = "200"' in activity.LAST_ACTIVE_QUERY
    )
    assert 'user != "-"' in activity.LAST_ACTIVE_QUERY


@pytest.mark.parametrize("query", ["LAST_ACTIVE_QUERY", "SIGN_IN_QUERY"])
def test_no_query_filters_on_the_client_a_request_names(query):
    assert "filter client" not in getattr(activity, query)


@pytest.mark.parametrize("notifier", [True, False])
def test_a_refused_sign_in_marked_notifier_counts_as_failed(notifier):
    client = fake_logs(sign_ins=[(TOKEN, "403", 3, "notifier")])
    *_, failed = sign_in_rows(client=client, notifier=notifier)
    assert failed["value"] == 3


@pytest.mark.parametrize("notifier, expected", [(True, 9), (False, 11)])
def test_an_accepted_notifier_sign_in_is_left_out_only_with_a_notifier(
    notifier, expected
):
    client = fake_logs(sign_ins=[(TOKEN, "200", 9), (TOKEN, "200", 2, "notifier")])
    accepted, *_ = sign_in_rows(client=client, notifier=notifier)
    assert accepted["value"] == expected


def test_a_provider_sign_in_marked_notifier_is_counted():
    client = fake_logs(sign_ins=[(GOOGLE, "302", 2, "notifier")])
    accepted, *_ = sign_in_rows(client=client, providers=("google",), notifier=True)
    assert accepted["value"] == 2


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


def sign_in_rows(**kwargs):
    """The card's sign-in rows: accepted first, failed last."""
    facts, _ = collect(**kwargs)
    return [r for r in facts["rows"] if "ign-ins" in r["label"]]


def row(label, value, caption):
    return {"label": label, "value": value, "caption": caption}


def held_row(value, split):
    return row(
        "Sign-ins held for approval in 30 days",
        value,
        f"Attempts on an account an owner had not yet enabled: {split}.",
    )


def test_without_providers_the_rows_are_password_only():
    client = fake_logs(
        sign_ins=[(TOKEN, "200", 12), (TOKEN, "403", 3), (TOKEN, "429", 7)]
    )
    assert sign_in_rows(client=client) == [
        row(
            "Sign-ins in 30 days",
            12,
            "Password sign-ins the site accepted.",
        ),
        row(
            "Failed sign-ins in 30 days",
            3,
            "Password sign-ins the site refused.",
        ),
    ]


def test_sign_in_counts_are_zero_without_lines():
    assert [r["value"] for r in sign_in_rows()] == [0, 0]


def test_configured_providers_without_lines_show_zeros():
    assert sign_in_rows(providers=BOTH) == [
        row(
            "Sign-ins in 30 days",
            0,
            "Accepted by the site: 0 by password, 0 with Google, 0 with Microsoft.",
        ),
        held_row(0, "0 with Google, 0 with Microsoft"),
        row(
            "Failed sign-ins in 30 days",
            0,
            "Refused or failed: 0 by password, 0 with Google, 0 with Microsoft.",
        ),
    ]


def test_totals_cover_every_method_and_the_captions_split_them():
    client = fake_logs(
        sign_ins=[
            (MICROSOFT, "302", 2),
            (TOKEN, "200", 9),
            (TOKEN, "403", 1),
            (TOKEN, "429", 5),
            (GOOGLE, "302", 3),
            (MICROSOFT, "401", 2),
            (MICROSOFT, "200", 1),
        ]
    )
    assert sign_in_rows(client=client, providers=BOTH) == [
        row(
            "Sign-ins in 30 days",
            14,
            "Accepted by the site: 9 by password, 3 with Google, 2 with Microsoft.",
        ),
        held_row(1, "0 with Google, 1 with Microsoft"),
        row(
            "Failed sign-ins in 30 days",
            3,
            "Refused or failed: 1 by password, 0 with Google, 2 with Microsoft.",
        ),
    ]


@pytest.mark.parametrize("status", ["400", "401", "429"])
def test_every_other_callback_status_is_a_failure(status):
    client = fake_logs(sign_ins=[(GOOGLE, status, 4)])
    rows = sign_in_rows(client=client, providers=("google",))
    assert [r["value"] for r in rows] == [0, 0, 4]


def test_a_callback_answered_200_is_held_for_approval_and_is_not_a_failure():
    client = fake_logs(sign_ins=[(GOOGLE, "200", 2), (GOOGLE, "401", 1)])
    accepted, held, failed = sign_in_rows(client=client, providers=("google",))
    assert accepted["value"] == 0
    assert held == held_row(2, "2 with Google")
    assert failed["value"] == 1
    assert failed["caption"] == "Refused or failed: 0 by password, 1 with Google."


def test_the_held_row_sits_between_accepted_and_failed():
    facts, _ = collect(providers=("google",))
    assert [r["label"] for r in facts["rows"]] == [
        *COUNT_LABELS[:5],
        "Sign-ins held for approval in 30 days",
        *COUNT_LABELS[5:],
    ]


def test_without_providers_there_is_no_held_row():
    facts, _ = collect()
    assert [r["label"] for r in facts["rows"]] == COUNT_LABELS


def test_the_held_caption_splits_over_the_providers():
    client = fake_logs(sign_ins=[(GOOGLE, "200", 2)])
    _, held, _ = sign_in_rows(client=client, providers=BOTH)
    assert held == held_row(2, "2 with Google, 0 with Microsoft")


def test_the_held_caption_groups_thousands_like_the_value():
    client = fake_logs(sign_ins=[(GOOGLE, "200", 1200), (MICROSOFT, "200", 3400)])
    _, held, _ = sign_in_rows(client=client, providers=BOTH)
    assert held == held_row(4600, "1,200 with Google, 3,400 with Microsoft")


def test_a_held_line_alone_does_not_list_an_unconfigured_provider():
    client = fake_logs(sign_ins=[(GOOGLE, "200", 2)])
    assert [r["caption"] for r in sign_in_rows(client=client)] == [
        "Password sign-ins the site accepted.",
        "Password sign-ins the site refused.",
    ]


def test_provider_lines_are_counted_after_the_provider_is_removed():
    client = fake_logs(sign_ins=[(GOOGLE, "302", 3)])
    accepted, *_, failed = sign_in_rows(client=client)
    assert accepted["value"] == 3
    assert accepted["caption"] == (
        "Accepted by the site: 0 by password, 3 with Google."
    )
    assert failed["caption"] == "Refused or failed: 0 by password, 0 with Google."


def test_unconfigured_providers_follow_the_configured_ones():
    client = fake_logs(
        sign_ins=[("/api/oidc/callback/github", "302", 1), (GOOGLE, "302", 2)]
    )
    accepted, *_ = sign_in_rows(client=client, providers=("microsoft",))
    assert accepted["value"] == 3
    assert accepted["caption"] == (
        "Accepted by the site: 0 by password, 0 with Microsoft,"
        " 1 with github, 2 with Google."
    )


def test_a_probed_callback_leaves_the_password_rows_alone():
    client = fake_logs(
        sign_ins=[(TOKEN, "200", 9), (TOKEN, "403", 1), (GOOGLE, "404", 500)]
    )
    assert sign_in_rows(client=client) == [
        row("Sign-ins in 30 days", 9, "Password sign-ins the site accepted."),
        row(
            "Failed sign-ins in 30 days",
            1,
            "Password sign-ins the site refused.",
        ),
    ]


def test_a_removed_provider_keeps_its_failures_beside_its_sign_ins():
    client = fake_logs(sign_ins=[(GOOGLE, "302", 3), (GOOGLE, "401", 2)])
    *_, failed = sign_in_rows(client=client)
    assert failed["value"] == 2
    assert failed["caption"] == "Refused or failed: 0 by password, 2 with Google."


def test_caption_counts_group_thousands_like_the_values():
    client = fake_logs(sign_ins=[(TOKEN, "200", 48213), (GOOGLE, "302", 1000)])
    accepted, *_ = sign_in_rows(client=client, providers=("google",))
    assert accepted["caption"] == (
        "Accepted by the site: 48,213 by password, 1,000 with Google."
    )


def test_the_weekly_post_is_not_mentioned_on_a_site_without_one():
    facts, _ = collect(providers=BOTH)
    assert not any(UNCOUNTED in r.get("caption", "") for r in facts["rows"])


def test_with_the_notifier_only_the_accepted_caption_says_it_is_not_counted():
    assert [r["caption"] for r in sign_in_rows(notifier=True)] == [
        "Password sign-ins the site accepted." + UNCOUNTED,
        "Password sign-ins the site refused.",
    ]


def test_with_the_notifier_only_the_accepted_split_caption_says_it():
    assert [r["caption"] for r in sign_in_rows(providers=BOTH, notifier=True)] == [
        "Accepted by the site: 0 by password, 0 with Google, 0 with Microsoft."
        + UNCOUNTED,
        "Attempts on an account an owner had not yet enabled: 0 with Google, 0 with Microsoft.",
        "Refused or failed: 0 by password, 0 with Google, 0 with Microsoft.",
    ]


def test_sign_in_query_covers_password_and_provider_lines():
    assert 'uri = "/api/token/"' in activity.SIGN_IN_QUERY
    assert 'uri like "/api/oidc/callback/"' in activity.SIGN_IN_QUERY
    assert "by uri, status, client" in activity.SIGN_IN_QUERY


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
