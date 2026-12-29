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


def rewrite(raw):
    return forward.rewrite_headers(raw, SOURCE)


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


def run(s3, ses, received):
    forward.run(BUCKET, SOURCE, ADMIN, s3, ses, received)


def test_from_names_the_writer_and_reply_to_addresses_them():
    result = rewrite(ORIGINAL)

    assert result.startswith(
        b'From: "Ann Writer via example.org" <privacy@example.org>\r\n'
    )
    assert b"\r\nReply-To: Ann Writer <ann@sender.test>\r\n" in result


def test_an_existing_reply_to_is_kept():
    raw = message("From: ann@sender.test", "Reply-To: desk@sender.test")

    result = rewrite(raw)

    assert parsed(result).get_all("Reply-To") == ["desk@sender.test"]


def test_the_address_stands_in_for_a_missing_display_name():
    result = rewrite(message("From: ann@sender.test"))

    assert display_name(result) == "ann@sender.test via example.org"


def test_a_message_without_from_uses_the_site_domain_and_no_reply_to():
    result = rewrite(message("Subject: hello"))

    assert display_name(result) == "example.org"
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
    assert b"Reply-To: Ann\r\n Writer\r\n\t<ann@sender.test>\r\n" in result
    assert display_name(result) == "Ann Writer via example.org"


@pytest.mark.parametrize(
    "header, name",
    [
        ("=?utf-8?q?Ren=C3=A9e?= <r@sender.test>", "Renée"),
        ("=?iso-8859-1?b?UmVu6WU=?= <r@sender.test>", "Renée"),
        ('"Writer, Ann" <ann@sender.test>', "Writer, Ann"),
        (r'"Ann \"A\" Writer" <ann@sender.test>', 'Ann "A" Writer'),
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
    environ = {"MAIL_BUCKET": BUCKET, "FORWARD_FROM": SOURCE, "FORWARD_TO": ADMIN}

    with (
        mock.patch.dict("os.environ", environ),
        mock.patch.dict("sys.modules", {"boto3": boto3}),
    ):
        forward.handler(event(), None)

    assert ses.send_raw_email.call_args.kwargs["Destinations"] == [ADMIN]
