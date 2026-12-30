import datetime
import html
import re
import urllib.error
import urllib.parse
from unittest import mock

import notifier
import post
import pytest
import tree

TODAY = datetime.date(2027, 1, 3)
PASSWORD = "hunter2-invented"
ENV = {
    "SITE_URL": "https://example.org",
    "SITE_TITLE": "Velji, Dhanani family",
    "FROM_ADDRESS": "no-reply@example.org",
    "USERNAME": "notifier",
    "PASSWORD_PARAMETER": "/gramps-web/test/notifier-password",
    "TIMEZONE": "America/Toronto",
    "HOUR": "8",
    "SHARE_DAYS": "SUN, WED",
    "ROOTS": "I0001",
    "RECIPIENTS": "one@example.org, two@example.org",
    "INCLUDE_DECEASED": "false",
    "EVENT_TYPES": "Birth,Marriage",
    "ASKS": "",
}
SHARE = {"mode": "share"}
FOOTER = (
    "Sent to the people who post for Velji, Dhanani family. "
    "Opening the post needs a sign-in at example.org."
)


def config(**changes):
    return notifier._config({**ENV, **changes})


def clients():
    ssm = mock.MagicMock()
    ssm.get_parameter.return_value = {"Parameter": {"Value": PASSWORD}}
    return ssm, mock.MagicMock()


def family(build, given="Amina", photo=False):
    build.person("I0001", given, birth=(4, 1, 1990))
    if photo:
        build.person("I0002", "Noor", death=(1, 7, 1975), photos=["m1"])
        build.family("f1", children=["I0001", "I0002"])
    return build.tree()


def run(loaded, event=SHARE, ses=None, today=TODAY, **changes):
    ssm, fresh = clients()
    ses = ses or fresh
    with (
        mock.patch.object(tree, "sign_in", return_value="token") as sign_in,
        mock.patch.object(tree, "load", return_value=loaded) as load,
    ):
        notifier.run(config(**changes), ssm, ses, event, today)
    return mock.Mock(ssm=ssm, ses=ses, sign_in=sign_in, load=load)


def sent(ran):
    return ran.ses.send_email.call_args.kwargs


def parts(ran):
    body = sent(ran)["Content"]["Simple"]["Body"]
    return body["Html"]["Data"], body["Text"]["Data"]


def test_sends_both_parts_to_the_recipients(build):
    ran = run(family(build, photo=True))
    message = sent(ran)
    assert message["FromEmailAddress"] == (
        '"Velji, Dhanani family" <no-reply@example.org>'
    )
    assert message["Destination"] == {
        "ToAddresses": ["one@example.org", "two@example.org"]
    }
    simple = message["Content"]["Simple"]
    assert simple["Subject"] == {
        "Data": "Family post for 3 to 5 January",
        "Charset": "UTF-8",
    }
    assert {part["Charset"] for part in simple["Body"].values()} == {"UTF-8"}
    page, plain = parts(ran)
    assert "<h1" in page and "Post for 3 to 5 January</h1>" in page
    assert "Mon 4 Jan: Amina Velji" in page
    assert "Mon 4 Jan: Amina Velji" in plain
    assert 'href="https://example.org/_share/#m=m1&amp;t=' in page
    assert "\nOpen to share:\nhttps://example.org/_share/#m=m1&t=" in plain
    assert (
        page.count("<a href=") == 1 and plain.count("https://example.org/_share/") == 1
    )
    assert FOOTER in page and FOOTER in plain
    assert ">Open it to share or copy the post with its photo.</p>" in page


def test_signs_in_with_the_stored_password_and_loads_the_window(build):
    ran = run(family(build))
    ran.ssm.get_parameter.assert_called_once_with(
        Name=ENV["PASSWORD_PARAMETER"], WithDecryption=True
    )
    ran.sign_in.assert_called_once_with("https://example.org", "notifier", PASSWORD)
    since = ran.load.call_args.args[2]
    assert since.isoformat() == "2026-12-30T08:00:00-05:00"


def test_without_a_photo_nothing_speaks_of_one(build):
    page, plain = parts(run(family(build)))
    for part in (page, plain):
        assert "photo" not in part.lower()
        assert FOOTER in part
    assert 'href="https://example.org/_share/#t=' in page


def test_names_are_escaped_in_the_html_and_raw_in_the_text(build):
    given = "<Amina & 'Co'>"
    page, plain = parts(run(family(build, given=given), SITE_TITLE="A <& B"))
    assert given not in page
    assert html.escape(given) in page
    assert "A &lt;&amp; B" in page
    assert given in plain
    assert "A <& B" in plain


def test_html_keeps_the_post_line_by_line(build):
    page, plain = parts(run(family(build)))
    post_text = plain.split("\n\nOpen to share:")[0]
    joined = "<br>\n".join(html.escape(line) for line in post_text.split("\n"))
    bold = re.sub(r"\*([^*]+)\*", r"<strong>\1</strong>", joined)
    assert f">{bold}</div>" in page
    assert "<br>\n<br>\n" in joined


def test_headings_are_bold_in_the_html_and_marked_in_the_text(build):
    page, plain = parts(run(family(build)))
    heading = "Birthdays, 3 to 5 January"
    assert f"<strong>{heading}</strong><br>\n" in page
    assert f"*{heading}*" not in page
    assert f"*{heading}*\n" in plain
    link = plain.split("Open to share:\n")[1].split("\n")[0]
    fragment = urllib.parse.urlsplit(link).fragment
    assert urllib.parse.parse_qs(fragment)["t"][0].startswith(f"*{heading}*\n")


def test_only_a_wholly_marked_line_is_bold():
    window = post.window(TODAY, ["SUN"], 8, "UTC")
    body = "*<A & B>*\nMon 4 Jan: *one*\n*one* and *two*"
    message = notifier.render_email("Velji", "example.org", window, body, None)
    assert (
        "<strong>&lt;A &amp; B&gt;</strong><br>\n"
        "Mon 4 Jan: *one*<br>\n"
        "*one* and *two*</div>"
    ) in message.html


def test_prints_counts_only(build, capsys):
    run(family(build))
    out = capsys.readouterr().out
    assert out == "sent the post: 1 people in scope, 3 lines, 2 recipients, no ask\n"
    assert PASSWORD not in out


def test_an_ask_is_sent_and_its_kind_logged(build, capsys):
    page, plain = parts(run(family(build), ASKS="invitation"))
    line = "Photos, stories and corrections are always welcome."
    assert f"*Can you help?*\n{line}\n" in plain
    assert f"<strong>Can you help?</strong><br>\n{line}<br>\n" in page
    assert capsys.readouterr().out == (
        "sent the post: 1 people in scope, 5 lines, 2 recipients, ask invitation\n"
    )


@pytest.mark.parametrize(
    "value, expected",
    [("", []), ("birthday, story", ["birthday", "story"])],
)
def test_the_asks_are_parsed(value, expected):
    assert config(ASKS=value).asks == expected


def test_an_empty_post_sends_nothing(build, capsys):
    build.person("I0001", "Amina")
    ran = run(build.tree())
    ran.ses.send_email.assert_not_called()
    assert capsys.readouterr().out == (
        "nothing to post for 3 to 5 January; sent nothing\n"
    )


def test_a_date_in_the_event_replaces_today(build):
    ran = run(family(build), {"mode": "share", "date": "2027-01-03"}, today=None)
    assert sent(ran)["Content"]["Simple"]["Subject"]["Data"] == (
        "Family post for 3 to 5 January"
    )


@pytest.mark.parametrize("event", [{}, {"mode": "birthdays"}])
def test_an_unknown_mode_raises_before_any_call(build, event):
    ssm, ses = clients()
    with pytest.raises(ValueError, match="unknown mode"):
        notifier.run(config(), ssm, ses, event, TODAY)
    assert not ssm.mock_calls and not ses.mock_calls


def test_a_failed_sign_in_raises_and_sends_nothing(capsys):
    ssm, ses = clients()
    error = urllib.error.HTTPError("u", 401, "Unauthorized", {}, None)
    with (
        mock.patch.object(tree.urllib.request, "urlopen", side_effect=error),
        pytest.raises(urllib.error.HTTPError) as raised,
    ):
        notifier.run(config(), ssm, ses, SHARE, TODAY)
    assert not ses.mock_calls
    assert PASSWORD not in str(raised.value) + capsys.readouterr().out


def test_a_failed_send_raises(build, capsys):
    ses = mock.MagicMock()
    ses.send_email.side_effect = RuntimeError("rejected")
    with pytest.raises(RuntimeError, match="rejected"):
        run(family(build), ses=ses)
    assert capsys.readouterr().out == ""


def test_env_lists_and_boolean_are_parsed():
    parsed = config(INCLUDE_DECEASED="true")
    assert parsed.share_days == ["SUN", "WED"]
    assert parsed.roots == ["I0001"]
    assert parsed.recipients == ["one@example.org", "two@example.org"]
    assert parsed.event_types == ["Birth", "Marriage"]
    assert parsed.hour == 8
    assert parsed.include_deceased is True
    assert config().include_deceased is False


def test_a_boolean_that_is_neither_raises():
    with pytest.raises(KeyError):
        config(INCLUDE_DECEASED="yes")


def test_handler_builds_the_clients_and_passes_today(monkeypatch):
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    boto3 = mock.MagicMock()
    with (
        mock.patch.dict("sys.modules", {"boto3": boto3}),
        mock.patch.object(notifier, "run") as run_mock,
    ):
        notifier.handler(SHARE, None)
    assert [c.args for c in boto3.client.call_args_list] == [("ssm",), ("sesv2",)]
    passed, _, _, event, today = run_mock.call_args.args
    assert (passed, event) == (config(), SHARE)
    assert isinstance(today, datetime.date)


def test_the_subject_uses_the_posts_date_range():
    window = post.window(TODAY, ["SUN"], 8, "UTC")
    message = notifier.render_email("Velji", "example.org", window, "Hello", None)
    assert message.subject == "Family post for 3 to 9 January"
