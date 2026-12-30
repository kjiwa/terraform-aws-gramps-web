"""Emails the weekly share post to the people who post it."""

import collections
import datetime
import email.utils
import html
import os
import re
import string
import urllib.parse
import zoneinfo

import post
import tree

TEMPLATE_DIR = os.path.dirname(__file__)
PHOTO_INTRO = "Open it to share or copy the post with its photo."
HEADING = re.compile(r"\*([^*]+)\*")
BOOLEANS = {"true": True, "false": False}

Config = collections.namedtuple(
    "Config",
    "site_url site_title from_address username password_parameter timezone hour "
    "share_days roots recipients include_deceased event_types asks",
)
Email = collections.namedtuple("Email", "subject html text")


def _items(value):
    return [item.strip() for item in value.split(",") if item.strip()]


def _config(env):
    return Config(
        site_url=env["SITE_URL"],
        site_title=env["SITE_TITLE"],
        from_address=env["FROM_ADDRESS"],
        username=env["USERNAME"],
        password_parameter=env["PASSWORD_PARAMETER"],
        timezone=env["TIMEZONE"],
        hour=int(env["HOUR"]),
        share_days=_items(env["SHARE_DAYS"]),
        roots=_items(env["ROOTS"]),
        recipients=_items(env["RECIPIENTS"]),
        include_deceased=BOOLEANS[env["INCLUDE_DECEASED"]],
        event_types=_items(env["EVENT_TYPES"]),
        asks=_items(env["ASKS"]),
    )


def _fill(filename, values):
    with open(os.path.join(TEMPLATE_DIR, filename), encoding="utf-8") as template:
        return string.Template(template.read()).substitute(values)


def _html_line(line):
    heading = HEADING.fullmatch(line)
    return f"<strong>{heading[1]}</strong>" if heading else line


def render_email(site_title, domain, window, body, pick):
    """The message for a post; only one with a photo invites sharing it."""
    date_range = post.date_range(window)
    values = {
        "date_range": date_range,
        "photo_intro": PHOTO_INTRO if pick else "",
        "domain": domain,
        "post": body,
        "share_url": post.share_url(domain, body, pick),
        "site_title": site_title,
    }
    escaped = {key: html.escape(value) for key, value in values.items()}
    # Outlook ignores white-space: pre-wrap.
    escaped["post"] = "<br>\n".join(map(_html_line, escaped["post"].split("\n")))
    return Email(
        f"Family post for {date_range}",
        _fill("share.html", escaped),
        _fill("share.txt", values),
    )


def _content(data):
    return {"Data": data, "Charset": "UTF-8"}


def send(ses, config, message):
    ses.send_email(
        FromEmailAddress=email.utils.formataddr(
            (config.site_title, config.from_address)
        ),
        Destination={"ToAddresses": config.recipients},
        Content={
            "Simple": {
                "Subject": _content(message.subject),
                "Body": {
                    "Html": _content(message.html),
                    "Text": _content(message.text),
                },
            }
        },
    )


def _password(ssm, name):
    return ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]


def _date(event, today):
    """The date the post is written for: today, unless a preview names another."""
    if event.get("mode") != "share":
        raise ValueError(f"unknown mode: {event.get('mode')!r}")
    return datetime.date.fromisoformat(event["date"]) if "date" in event else today


def run(config, ssm, ses, event, today):
    window = post.window(
        _date(event, today), config.share_days, config.hour, config.timezone
    )
    token = tree.sign_in(
        config.site_url, config.username, _password(ssm, config.password_parameter)
    )
    loaded = tree.load(config.site_url, token, window.since)
    people = tree.scope(loaded, config.roots)
    number = post.post_number(window.first, config.share_days)
    pick = post.archive_pick(loaded, people, number)
    asked = post.ask(loaded, people, pick, number, config.asks)
    domain = urllib.parse.urlsplit(config.site_url).netloc
    body = post.text(
        loaded,
        people,
        window,
        pick,
        domain,
        config.event_types,
        config.include_deceased,
        asked,
    )
    if body is None:
        print(f"nothing to post for {post.date_range(window)}; sent nothing")
        return
    send(ses, config, render_email(config.site_title, domain, window, body, pick))
    lines = sum(map(bool, body.split("\n")))
    print(
        f"sent the post: {len(people)} people in scope, {lines} lines, "
        f"{len(config.recipients)} recipients, "
        f"{f'ask {asked.kind}' if asked else 'no ask'}"
    )


def handler(event, context):
    import boto3

    config = _config(os.environ)
    today = datetime.datetime.now(zoneinfo.ZoneInfo(config.timezone)).date()
    run(config, boto3.client("ssm"), boto3.client("sesv2"), event, today)
