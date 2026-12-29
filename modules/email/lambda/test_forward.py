import email
import email.policy
import io
from unittest import mock

import forward
import pytest

SOURCE = "privacy@example.org"
ADMIN = "ops@example.net"
BUCKET = "mail-bucket"
MESSAGE_ID = "o3vrnil0e2ic28trm7dfhrc2v0clambda4nbp0g1"
ORIGINAL_ID = "ge5m8jhcmu8b5omka1rs78d9n9dsb2grngeovc81"
SITE_TITLE = "Example Family"
ADMIN_FROM = f"Pat Admin <{ADMIN}>"

BODY = (
    b"\r\n"
    b"--sep\r\n"
    b'Content-Type: text/plain; charset="utf-8"\r\n'
    b"Content-Transfer-Encoding: 8bit\r\n"
    b"\r\n"
    b"Caf\xc3\xa9, please remove me.\r\n"
    b"\r\n"
    b"From: a body line that looks like a header\r\n"
    b"--sep\r\n"
    b"Content-Type: application/octet-stream\r\n"
    b"Content-Transfer-Encoding: base64\r\n"
    b"\r\n"
    b"AAECAwQFBgcICQ==\r\n"
    b"--sep--\r\n"
)


def message(*headers, body=BODY):
    return b"".join(h.encode() + b"\r\n" for h in headers) + body


ORIGINAL = message(
    "Return-Path: <bounce@sender.test>",
    "DKIM-Signature: v=1; a=rsa-sha256; d=sender.test;\r\n\tbh=abc=;\r\n b=def=",
    "From: Ann Writer <ann@sender.test>",
    "Sender: list@sender.test",
    "To: privacy@example.org",
    "Subject: Remove my account",
    "Date: Mon, 28 Dec 2026 12:00:00 +0000",
    "dkim-signature: v=1; d=other.test; b=ghi=",
    'Content-Type: multipart/mixed; boundary="sep"',
)


def labelled(label):
    return f"privacy+{label}@example.org"


def rewrite(raw):
    return forward.rewrite_headers(raw, SOURCE, MESSAGE_ID)


def header_block(raw):
    return raw.split(b"\r\n\r\n", 1)[0]


def parsed(raw):
    return email.message_from_bytes(raw, policy=email.policy.default)


def display_name(raw):
    [address] = parsed(raw)["From"].addresses
    assert address.addr_spec == SOURCE
    return address.display_name


def event(
    spam="PASS",
    virus="PASS",
    source="ann@sender.test",
    writers=("Ann <ann@sender.test>",),
    recipients=(SOURCE,),
    dmarc="PASS",
):
    return {
        "Records": [
            {
                "ses": {
                    "mail": {
                        "messageId": MESSAGE_ID,
                        "source": source,
                        "commonHeaders": {"from": list(writers)},
                    },
                    "receipt": {
                        "recipients": list(recipients),
                        "dmarcVerdict": {"status": dmarc},
                        "spamVerdict": {"status": spam},
                        "virusVerdict": {"status": virus},
                    },
                }
            }
        ]
    }


def fake_clients(raw=ORIGINAL):
    s3 = mock.MagicMock()
    s3.get_object.return_value = {"Body": io.BytesIO(raw)}
    ses = mock.MagicMock()
    ses.send_raw_email.return_value = {"MessageId": "sent-1"}
    return s3, ses


def run(s3, ses, received, site_title=SITE_TITLE):
    forward.run(BUCKET, SOURCE, ADMIN, site_title, s3, ses, received)


def test_from_names_the_writer_and_reply_to_is_labelled_with_the_message():
    result = rewrite(ORIGINAL)

    assert result.startswith(
        b'From: "Ann Writer (ann at sender.test) via example.org"'
        b" <privacy@example.org>\r\n"
    )
    assert parsed(result).get_all("Reply-To") == [labelled(MESSAGE_ID)]


def test_a_writers_own_reply_to_is_replaced():
    raw = message(
        "Reply-To: desk@sender.test",
        "From: ann@sender.test",
        "reply-to: other@sender.test",
    )

    result = rewrite(raw)

    assert parsed(result).get_all("Reply-To") == [labelled(MESSAGE_ID)]
    assert b"@sender.test" not in header_block(result)


def test_the_address_stands_in_for_a_missing_display_name():
    result = rewrite(message("From: ann@sender.test"))

    assert display_name(result) == "ann at sender.test via example.org"


def test_a_message_without_a_writer_uses_the_site_domain_and_no_reply_to():
    result = rewrite(message("Subject: hello"))

    assert display_name(result) == "example.org"
    assert parsed(result)["Reply-To"] is None


@pytest.mark.parametrize(
    "headers, shown",
    [
        (
            ["From: Ann Writer <ann@sender.test>", "Reply-To: desk@sender.test"],
            "Ann Writer (desk at sender.test)",
        ),
        (
            ["From: ann@sender.test", "Reply-To: bo@sender.test, cy@sender.test"],
            "bo at sender.test",
        ),
        (["Reply-To: desk@sender.test"], "desk at sender.test"),
        (
            ["From: Ann <ann@sender.test>", f"Reply-To: {SOURCE}, {labelled('x')}"],
            "Ann (ann at sender.test)",
        ),
    ],
)
def test_from_shows_the_one_address_a_reply_will_reach(headers, shown):
    result = rewrite(message(*headers))

    assert display_name(result) == shown + " via example.org"
    assert parsed(result).get_all("Reply-To") == [labelled(MESSAGE_ID)]


@pytest.mark.parametrize(
    "address",
    [SOURCE, labelled("x"), "ren\u00e9e@sender.test", "a" * 250 + "@sender.test"],
)
def test_an_address_no_reply_can_reach_is_shown_without_a_reply_to(address):
    result = rewrite(message(f"From: Ann <{address}>"))

    assert address.replace("@", " at ")[:200] in display_name(result)
    assert parsed(result)["Reply-To"] is None


def test_headers_ses_would_reject_are_removed_with_their_continuations():
    result = rewrite(ORIGINAL)

    headers = result.split(b"\r\n\r\n", 1)[0].lower()
    for gone in (b"return-path", b"sender:", b"dkim-signature", b"bh=abc", b"b=def"):
        assert gone not in headers


def test_other_headers_are_byte_for_byte_unchanged():
    result = rewrite(ORIGINAL)

    for line in (
        b"To: privacy@example.org\r\n",
        b"Subject: Remove my account\r\n",
        b"Date: Mon, 28 Dec 2026 12:00:00 +0000\r\n",
        b'Content-Type: multipart/mixed; boundary="sep"\r\n',
    ):
        assert line in result


@pytest.mark.parametrize("newline", [b"\r\n", b"\n"])
def test_the_body_and_line_endings_are_unchanged(newline):
    raw = ORIGINAL.replace(b"\r\n", newline)

    result = rewrite(raw)

    body = BODY.replace(b"\r\n", newline)
    assert result.endswith(newline + body)
    header = result[: -len(body)]
    assert header.count(b"\n") == header.count(newline)
    if newline == b"\n":
        assert b"\r" not in result


def test_folded_headers_are_kept_and_a_folded_from_is_read():
    raw = message(
        "Subject: a long\r\n subject",
        "From: Ann\r\n Writer\r\n\t<ann@sender.test>",
    )

    result = rewrite(raw)

    assert b"Subject: a long\r\n subject\r\n" in result
    assert display_name(result) == "Ann Writer (ann at sender.test) via example.org"


@pytest.mark.parametrize(
    "header, name",
    [
        ("=?utf-8?q?Ren=C3=A9e?= <r@sender.test>", "Renée (r at sender.test)"),
        ("=?iso-8859-1?b?UmVu6WU=?= <r@sender.test>", "Renée (r at sender.test)"),
        ('"Writer, Ann" <ann@sender.test>', "Writer, Ann (ann at sender.test)"),
        (
            r'"Ann \"A\" Writer" <ann@sender.test>',
            'Ann "A" Writer (ann at sender.test)',
        ),
    ],
)
def test_awkward_display_names_stay_one_valid_address(header, name):
    result = rewrite(message("From: " + header))

    assert display_name(result) == name + " via example.org"
    assert result.split(b"\r\n\r\n", 1)[0].isascii()


def test_an_encoded_line_break_in_a_name_cannot_add_a_header():
    raw = message("From: =?utf-8?q?Ann=0D=0ABcc:_evil@sender.test?= <ann@sender.test>")

    result = rewrite(raw)

    assert parsed(result)["Bcc"] is None


def test_an_unknown_charset_still_forwards():
    result = rewrite(message("From: =?no-such-charset?q?Ann?= <ann@sender.test>"))

    assert parsed(result)["From"].addresses[0].addr_spec == SOURCE


def test_a_malformed_encoded_word_still_forwards():
    result = rewrite(message("From: =?utf-8?b?a?= <ann@sender.test>"))

    assert parsed(result)["From"].addresses[0].addr_spec == SOURCE


def test_a_long_display_name_stays_within_the_line_limit():
    name = "Ann " * 300
    result = rewrite(message(f"From: {name}<ann@sender.test>"))

    from_line = next(
        line for line in result.split(b"\r\n") if line.startswith(b"From:")
    )
    assert len(from_line) < 998
    assert display_name(result).startswith("Ann Ann")


@pytest.mark.parametrize("name", ["Ann " * 300, "Ren\u00e9e " * 300])
def test_a_long_name_and_address_stay_within_the_line_limit(name):
    address = "a" * 63 + "@" + ".".join(["b" * 61] * 3) + ".test"
    assert len(address) == 254

    result = rewrite(message(f"From: {name}<{address}>"))

    assert all(len(line) <= 998 for line in header_block(result).split(b"\r\n"))
    assert address.replace("@", " at ") in display_name(result)


def test_an_overlong_address_stays_within_the_line_limit():
    result = rewrite(message(f"From: <{'a' * 2000}@sender.test>"))

    assert all(len(line) <= 998 for line in header_block(result).split(b"\r\n"))


@pytest.mark.parametrize(
    "sender",
    [
        {"source": ""},
        {"source": "<>"},
        {"source": "MAILER-DAEMON@amazonses.com"},
        {"writers": ["Mail Delivery Subsystem <mailer-daemon@mail.test>"]},
    ],
)
def test_a_delivery_notice_is_reported_and_not_forwarded(sender):
    s3, ses = fake_clients()

    with pytest.raises(forward.UndeliveredForward, match=MESSAGE_ID):
        run(s3, ses, event(**sender))

    ses.send_raw_email.assert_not_called()


def test_a_message_without_a_from_header_is_still_sent():
    s3, ses = fake_clients()

    run(s3, ses, event(writers=()))

    ses.send_raw_email.assert_called_once()


@pytest.mark.parametrize(
    "verdicts, failed",
    [({"spam": "FAIL"}, "spamVerdict"), ({"virus": "FAIL"}, "virusVerdict")],
)
def test_a_failed_verdict_sends_nothing_and_logs_one_line(verdicts, failed, capsys):
    s3, ses = fake_clients()

    run(s3, ses, event(**verdicts))

    ses.send_raw_email.assert_not_called()
    [line] = capsys.readouterr().out.splitlines()
    assert MESSAGE_ID in line
    assert failed in line


@pytest.mark.parametrize("status", ["PASS", "GRAY", "PROCESSING_FAILED"])
def test_a_message_without_a_fail_verdict_is_sent_to_the_admin(status, capsys):
    s3, ses = fake_clients()

    run(s3, ses, event(spam=status, virus=status))

    s3.get_object.assert_called_once_with(Bucket=BUCKET, Key=MESSAGE_ID)
    ses.send_raw_email.assert_called_once_with(
        Source=SOURCE,
        Destinations=[ADMIN],
        RawMessage={"Data": rewrite(ORIGINAL)},
    )
    [line] = capsys.readouterr().out.splitlines()
    assert MESSAGE_ID in line
    assert "sent-1" in line


def test_a_send_error_propagates():
    s3, ses = fake_clients()
    ses.send_raw_email.side_effect = RuntimeError("MessageRejected")

    with pytest.raises(RuntimeError, match="MessageRejected"):
        run(s3, ses, event())


def test_the_handler_reads_its_addresses_and_bucket_from_the_environment():
    s3, ses = fake_clients()
    boto3 = mock.MagicMock()
    boto3.client.side_effect = {"s3": s3, "ses": ses}.get
    environ = {
        "MAIL_BUCKET": BUCKET,
        "FORWARD_FROM": SOURCE,
        "FORWARD_TO": ADMIN,
        "SITE_TITLE": SITE_TITLE,
    }

    with (
        mock.patch.dict("os.environ", environ),
        mock.patch.dict("sys.modules", {"boto3": boto3}),
    ):
        forward.handler(event(), None)

    assert ses.send_raw_email.call_args.kwargs["Destinations"] == [ADMIN]


def test_the_handler_passes_the_site_title_to_a_relayed_reply():
    s3, ses = relay_clients()
    boto3 = mock.MagicMock()
    boto3.client.side_effect = {"s3": s3, "ses": ses}.get
    environ = {
        "MAIL_BUCKET": BUCKET,
        "FORWARD_FROM": SOURCE,
        "FORWARD_TO": ADMIN,
        "SITE_TITLE": SITE_TITLE,
    }

    with (
        mock.patch.dict("os.environ", environ),
        mock.patch.dict("sys.modules", {"boto3": boto3}),
    ):
        forward.handler(reply_event(), None)

    assert display_name(sent_data(ses)) == SITE_TITLE


STORED = message(
    "From: Ann Writer <ann@sender.test>",
    "To: privacy@example.org",
    "Subject: Remove my account",
    "Message-ID: <original@sender.test>",
    "References: <first@sender.test>\r\n <second@sender.test>",
)

REPLY = message(
    "Received: from mail.example.net (ops@example.net)",
    "Return-Path: <ops@example.net>",
    "DKIM-Signature: v=1; d=example.net; b=abc=",
    "X-Gm-Message-State: ops@example.net",
    "MIME-Version: 1.0",
    f"From: {ADMIN_FROM}",
    "Sender: ops@example.net",
    f"Reply-To: {ADMIN_FROM}",
    "Cc: Pat Admin <ops@example.net>",
    "Bcc: ops@example.net",
    "Message-ID: <reply@mail.example.net>",
    "In-Reply-To: <forward@amazonses.test>",
    "References: <forward@amazonses.test>",
    "User-Agent: Pat Admin's client",
    "List-Unsubscribe: <mailto:ops@example.net>",
    "Date: Tue, 29 Dec 2026 12:00:00 +0000",
    "Subject: Re: Remove\r\n my account",
    f"To: Ann Writer <{labelled(ORIGINAL_ID)}>",
    'Content-Type: multipart/mixed;\r\n boundary="sep"',
    "Content-Transfer-Encoding: 7bit",
)


class AwsError(Exception):
    """Carries its code where botocore's ClientError does."""

    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


def relay_clients(original=STORED, reply=REPLY):
    objects = {MESSAGE_ID: reply, ORIGINAL_ID: original}

    def get_object(Bucket, Key):
        assert Bucket == BUCKET
        if Key not in objects:
            raise AwsError("NoSuchKey")
        return {"Body": io.BytesIO(objects[Key])}

    s3, ses = fake_clients()
    s3.get_object.side_effect = get_object
    if original is None:
        del objects[ORIGINAL_ID]
    return s3, ses


def reply_event(**overrides):
    fields = {
        "source": ADMIN,
        "writers": [ADMIN_FROM],
        "recipients": [labelled(ORIGINAL_ID)],
    }
    return event(**{**fields, **overrides})


def sent_data(ses):
    return ses.send_raw_email.call_args.kwargs["RawMessage"]["Data"]


def relay(original=STORED, reply=REPLY, **overrides):
    s3, ses = relay_clients(original, reply)
    run(s3, ses, reply_event(**overrides))
    return ses


@pytest.mark.parametrize(
    "headers, writer",
    [
        (["From: Ann Writer <ann@sender.test>"], "ann@sender.test"),
        (
            ["From: ann@sender.test", "Reply-To: Desk <desk@sender.test>"],
            "desk@sender.test",
        ),
        (
            ['Reply-To: "Writer, Ann" <ann@sender.test>,\r\n bo@sender.test'],
            "ann@sender.test",
        ),
        (
            ["From: bo@sender.test", "Reply-To: cy@sender.test", "Reply-To: x@y.test"],
            "cy@sender.test",
        ),
        (
            [f"Reply-To: {SOURCE}, {labelled('x')}, ann@sender.test"],
            "ann@sender.test",
        ),
        (
            ["From: ann@sender.test", f"Reply-To: {labelled(ORIGINAL_ID)}"],
            "ann@sender.test",
        ),
        (["From: ann@sender.test", "Reply-To: not an address"], "ann@sender.test"),
        (["From: ann@sender.test", "Reply-To: bo@send er.test"], "ann@sender.test"),
    ],
)
def test_a_reply_goes_to_the_one_address_the_forward_showed(headers, writer):
    original = message(*headers)

    ses = relay(original=original)

    ses.send_raw_email.assert_called_once()
    assert ses.send_raw_email.call_args.kwargs["Source"] == SOURCE
    assert ses.send_raw_email.call_args.kwargs["Destinations"] == [writer]
    assert parsed(sent_data(ses)).get_all("To") == [writer]
    assert writer.replace("@", " at ") in display_name(rewrite(original))


def test_a_relayed_reply_carries_only_the_rebuilt_headers():
    result = sent_data(relay())

    assert header_block(result) == (
        b"From: Example Family <privacy@example.org>\r\n"
        b"To: ann@sender.test\r\n"
        b"Subject: Re: Remove\r\n my account\r\n"
        b"Date: Tue, 29 Dec 2026 12:00:00 +0000\r\n"
        b"MIME-Version: 1.0\r\n"
        b'Content-Type: multipart/mixed;\r\n boundary="sep"\r\n'
        b"Content-Transfer-Encoding: 7bit\r\n"
        b"In-Reply-To: <original@sender.test>\r\n"
        b"References: <first@sender.test> <second@sender.test>"
        b" <original@sender.test>"
    )


def test_a_relayed_header_block_never_names_the_admin():
    headers = header_block(sent_data(relay()))

    for hidden in (ADMIN.encode(), b"Pat Admin", b"example.net"):
        assert hidden not in headers


@pytest.mark.parametrize("newline", [b"\r\n", b"\n"])
def test_a_relayed_body_and_line_endings_are_unchanged(newline):
    result = sent_data(relay(reply=REPLY.replace(b"\r\n", newline)))

    body = BODY.replace(b"\r\n", newline)
    assert result.endswith(newline + body)
    header = result[: -len(body)]
    assert header.count(b"\n") == header.count(newline)
    if newline == b"\n":
        assert b"\r" not in result


def test_a_relay_logs_message_ids_and_no_address(capsys):
    relay()

    [line] = capsys.readouterr().out.splitlines()
    assert line == f"relayed {MESSAGE_ID} to the writer of {ORIGINAL_ID} as sent-1"


@pytest.mark.parametrize("threading", [[], ["Message-ID: not-an-id"]])
def test_an_original_without_a_message_id_adds_no_threading_headers(threading):
    original = message("From: ann@sender.test", "References: <a@b.test>", *threading)

    result = parsed(sent_data(relay(original=original)))

    assert result["In-Reply-To"] is None
    assert result["References"] is None


def test_only_well_formed_ids_are_threaded():
    original = message(
        "From: ann@sender.test",
        "Message-ID: <original@sender.test>",
        "References: junk <a b@c.test> <ok@sender.test> <caf\u00e9@c.test> <>",
    )

    result = header_block(sent_data(relay(original=original)))

    assert result.endswith(b"References: <ok@sender.test> <original@sender.test>")


def test_long_references_drop_the_oldest_ids():
    ids = [f"<{n:03}{'x' * 40}@sender.test>" for n in range(100)]
    original = message(
        "From: ann@sender.test",
        "Message-ID: <original@sender.test>",
        "References: " + "\r\n ".join(ids),
    )

    result = header_block(sent_data(relay(original=original)))

    line = result.split(b"\r\n")[-1]
    assert line.startswith(b"References: ")
    assert 900 < len(line) <= 998
    assert line.endswith(f"{ids[-1]} <original@sender.test>".encode())
    assert ids[0].encode() not in line


@pytest.mark.parametrize("title", ["Fam\u00edlia Ren\u00e9e", 'The "A, B" Family'])
def test_the_site_title_yields_one_valid_from_address(title):
    s3, ses = relay_clients()

    run(s3, ses, reply_event(), site_title=title)

    assert display_name(sent_data(ses)) == title
    assert header_block(sent_data(ses)).isascii()


def test_an_empty_site_title_gives_the_bare_address():
    s3, ses = relay_clients()

    run(s3, ses, reply_event(), site_title="")

    assert sent_data(ses).startswith(b"From: privacy@example.org\r\n")


@pytest.mark.parametrize(
    "overrides",
    [
        {"recipients": ["Privacy+" + ORIGINAL_ID.upper() + "@Example.ORG"]},
        {"recipients": [SOURCE, labelled(ORIGINAL_ID)]},
        {"writers": ["Pat Admin <OPS@Example.net>"]},
    ],
)
def test_a_reply_is_recognised(overrides, capsys):
    relay(**overrides)

    assert capsys.readouterr().out.startswith("relayed ")


@pytest.mark.parametrize(
    "overrides",
    [
        {"writers": ["Mallory <mallory@example.net>"]},
        {"writers": []},
        {"writers": [ADMIN_FROM, "mallory@sender.test"]},
        {"writers": [f"{ADMIN}, mallory@sender.test"]},
        {"dmarc": "FAIL"},
        {"dmarc": "GRAY"},
        {"dmarc": "PROCESSING_FAILED"},
        {"recipients": [SOURCE]},
        {"recipients": [labelled("short123")]},
        {"recipients": [labelled("AMAZON_SES_SETUP_NOTIFICATION")]},
        {"recipients": [labelled(ORIGINAL_ID + ".x")]},
        {"recipients": [f"privacy+{ORIGINAL_ID}@other.test"]},
        {"recipients": [f"other+{ORIGINAL_ID}@example.org"]},
    ],
)
def test_other_mail_to_a_labelled_address_is_forwarded(overrides, capsys):
    s3, ses = relay_clients()

    run(s3, ses, reply_event(**overrides))

    s3.get_object.assert_called_once_with(Bucket=BUCKET, Key=MESSAGE_ID)
    assert ses.send_raw_email.call_args.kwargs["Destinations"] == [ADMIN]
    assert parsed(sent_data(ses))["Reply-To"] == labelled(MESSAGE_ID)
    assert capsys.readouterr().out.startswith("forwarded ")


def reply_from(*from_fields):
    return REPLY.replace(
        f"From: {ADMIN_FROM}\r\n".encode(),
        "".join(f"From: {value}\r\n" for value in from_fields).encode(),
    )


@pytest.mark.parametrize(
    "from_fields",
    [
        ["Mallory <mallory@sender.test>"],
        [ADMIN_FROM, "mallory@sender.test"],
        ["mallory@sender.test", ADMIN_FROM],
        [ADMIN_FROM, ""],
        [f"{ADMIN_FROM}, mallory@sender.test"],
        [f"{ADMIN} <mallory@sender.test>"],
        [f"mallory@sender.test <{ADMIN}>"],
        ["ops@exam ple.net"],
        [f'"{ADMIN}" <ops@exam ple.net>'],
        [f"mallory@sen der.test, {ADMIN_FROM}"],
        [],
    ],
)
def test_a_stored_from_that_is_not_only_the_admin_is_forwarded(from_fields, capsys):
    s3, ses = relay_clients(reply=reply_from(*from_fields))

    run(s3, ses, reply_event())

    assert ses.send_raw_email.call_args.kwargs["Destinations"] == [ADMIN]
    assert capsys.readouterr().out.startswith("forwarded ")


def test_an_admin_name_that_ses_reports_unquoted_is_still_the_admin(capsys):
    relay(
        reply=reply_from(f'"Admin, Pat" <{ADMIN}>'),
        writers=[f"Admin, Pat <{ADMIN}>"],
    )

    assert capsys.readouterr().out.startswith("relayed ")


AUTOMATIC = [
    "Auto-Submitted: auto-replied",
    "auto-submitted: Auto-Generated; reason=vacation",
    "Precedence: bulk",
    "Precedence: junk",
    "precedence: Auto_Reply",
    "X-Autoreply: yes",
]


@pytest.mark.parametrize("header", AUTOMATIC)
@pytest.mark.parametrize("recipient", [labelled(ORIGINAL_ID), SOURCE])
def test_an_automatic_reply_from_the_admin_is_dropped(header, recipient, capsys):
    s3, ses = relay_clients(reply=header.encode() + b"\r\n" + REPLY)

    run(s3, ses, reply_event(recipients=[recipient]))

    ses.send_raw_email.assert_not_called()
    [line] = capsys.readouterr().out.splitlines()
    assert line.startswith(f"dropped {MESSAGE_ID}: ")
    assert "@" not in line


@pytest.mark.parametrize("header", ["Auto-Submitted: no", "Precedence: first-class"])
def test_a_reply_a_person_wrote_is_relayed(header, capsys):
    relay(reply=header.encode() + b"\r\n" + REPLY)

    assert capsys.readouterr().out.startswith("relayed ")


@pytest.mark.parametrize("header", AUTOMATIC)
def test_automatic_mail_from_anyone_else_is_forwarded(header, capsys):
    s3, ses = fake_clients(header.encode() + b"\r\n" + ORIGINAL)

    run(s3, ses, event())

    assert ses.send_raw_email.call_args.kwargs["Destinations"] == [ADMIN]
    assert capsys.readouterr().out.startswith("forwarded ")


def test_a_reply_to_an_expired_original_is_reported_without_addresses():
    s3, ses = relay_clients(original=None)

    with pytest.raises(forward.ReplyNotRelayed, match="no longer held") as raised:
        run(s3, ses, reply_event())

    assert MESSAGE_ID in str(raised.value)
    assert ORIGINAL_ID in str(raised.value)
    assert "@" not in str(raised.value)
    ses.send_raw_email.assert_not_called()


def test_another_read_error_propagates_unchanged():
    s3, ses = relay_clients()
    s3.get_object.side_effect = AwsError("AccessDenied")

    with pytest.raises(AwsError, match="AccessDenied"):
        run(s3, ses, reply_event())

    ses.send_raw_email.assert_not_called()


@pytest.mark.parametrize(
    "headers",
    [
        ["Subject: no writer"],
        ["From: undisclosed"],
        [f"From: {SOURCE}"],
        [f"From: {labelled('x')}", f"Reply-To: {SOURCE}"],
        ["From: ren\u00e9e@sender.test"],
        [f"From: {'a' * 250}@sender.test"],
    ],
)
def test_an_original_without_a_usable_writer_is_reported(headers):
    s3, ses = relay_clients(original=message(*headers))

    with pytest.raises(forward.ReplyNotRelayed, match=MESSAGE_ID) as raised:
        run(s3, ses, reply_event())

    assert "@" not in str(raised.value)
    ses.send_raw_email.assert_not_called()


@pytest.mark.parametrize(
    "verdicts, failed",
    [({"spam": "FAIL"}, "spamVerdict"), ({"virus": "FAIL"}, "virusVerdict")],
)
def test_a_reply_with_a_failed_verdict_is_reported(verdicts, failed):
    s3, ses = relay_clients()

    with pytest.raises(forward.ReplyNotRelayed, match=failed) as raised:
        run(s3, ses, reply_event(**verdicts))

    assert MESSAGE_ID in str(raised.value)
    assert "@" not in str(raised.value)
    ses.send_raw_email.assert_not_called()
