"""Forwards mail SES received for the privacy contact address to the admin.

SES sends only From a verified identity, so the forward comes from the privacy
address and the writer moves to Reply-To.
"""

import email.errors
import email.utils
import os
import re
from email.header import Header, decode_header, make_header

VERDICTS = ("spamVerdict", "virusVerdict")
DAEMON = "mailer-daemon"
# Keeps the rewritten From, which is written unfolded, inside SMTP's line limit.
WRITER_LENGTH = 100
DROPPED_HEADERS = {b"return-path", b"sender", b"dkim-signature"}
BEFORE_BLANK_LINE = re.compile(rb"\r?\n(?=\r?\n)")
FIELD_START = re.compile(rb"(?m)^(?![ \t])")
FOLD = re.compile(r"\r?\n(?=[ \t])")


class UndeliveredForward(Exception):
    pass


def _split_message(raw):
    end = BEFORE_BLANK_LINE.search(raw)
    cut = end.end() if end else len(raw)
    return raw[:cut], raw[cut:]


def _newline(header_block):
    return b"\r\n" if header_block.split(b"\n", 1)[0].endswith(b"\r") else b"\n"


def _fields(header_block, newline):
    """Each header with its continuation lines and line ending."""
    if not header_block.endswith(b"\n"):
        header_block += newline
    return [field for field in FIELD_START.split(header_block) if field]


def _name(field):
    return field.partition(b":")[0].strip().lower()


def _value(field):
    return field.partition(b":")[2]


def _decode_words(text):
    try:
        return str(make_header(decode_header(text)))
    except (LookupError, UnicodeError, ValueError, email.errors.HeaderParseError):
        return text


def _one_line(text):
    """Drops the control characters an encoded word can carry into a header."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def _display_name(from_value, site_domain):
    unfolded = FOLD.sub("", from_value.decode("utf-8", "replace")).strip()
    name, address = email.utils.parseaddr(unfolded)
    writer = _one_line(_decode_words(name) or address)[:WRITER_LENGTH].rstrip()
    return f"{writer} via {site_domain}" if writer else site_domain


def _from_field(display_name, forward_from, newline):
    if display_name.isascii():
        address = email.utils.formataddr((display_name, forward_from))
    else:
        encoded = Header(display_name, "utf-8", header_name="From")
        address = f"{encoded.encode(linesep=newline.decode())} <{forward_from}>"
    return b"From: " + address.encode("ascii") + newline


def _sender_fields(fields, forward_from, newline):
    """The new From, and a Reply-To for the writer when the message has none."""
    original = next((f for f in fields if _name(f) == b"from"), None)
    site_domain = forward_from.rpartition("@")[2]
    value = _value(original) if original else b""
    added = [_from_field(_display_name(value, site_domain), forward_from, newline)]
    if original and not any(_name(f) == b"reply-to" for f in fields):
        added.append(b"Reply-To:" + value)
    return added


def rewrite_headers(raw, forward_from):
    header_block, rest = _split_message(raw)
    newline = _newline(header_block)
    fields = _fields(header_block, newline)
    kept = [f for f in fields if _name(f) not in DROPPED_HEADERS]
    position = next(
        (i for i, f in enumerate(kept) if _name(f) == b"from"),
        len(kept),
    )
    before = kept[:position]
    after = [f for f in kept[position:] if _name(f) != b"from"]
    senders = _sender_fields(fields, forward_from, newline)
    return b"".join(before + senders + after) + rest


def _failed_verdicts(receipt):
    return [v for v in VERDICTS if receipt[v]["status"] == "FAIL"]


def _local_part(address):
    return email.utils.parseaddr(address)[1].partition("@")[0].lower()


def _is_delivery_notice(mail):
    """Whether a mail system sent this, not a person.

    Only forwards are sent as the privacy address, so a notice that reaches
    it reports a forward that failed, and forwarding it would fail the same
    way and come back again.
    """
    writers = mail["commonHeaders"].get("from", [])
    return _local_part(mail["source"]) in ("", DAEMON) or any(
        _local_part(writer) == DAEMON for writer in writers
    )


def run(bucket, forward_from, forward_to, s3, ses, event):
    received = event["Records"][0]["ses"]
    message_id = received["mail"]["messageId"]
    if _is_delivery_notice(received["mail"]):
        raise UndeliveredForward(
            f"{message_id} is a delivery notice for an earlier forward"
        )
    failed = _failed_verdicts(received["receipt"])
    if failed:
        print(f"dropped {message_id}: {', '.join(failed)} FAIL")
        return
    raw = s3.get_object(Bucket=bucket, Key=message_id)["Body"].read()
    sent = ses.send_raw_email(
        Source=forward_from,
        Destinations=[forward_to],
        RawMessage={"Data": rewrite_headers(raw, forward_from)},
    )
    print(f"forwarded {message_id} as {sent['MessageId']}")


def handler(event, context):
    import boto3

    run(
        os.environ["MAIL_BUCKET"],
        os.environ["FORWARD_FROM"],
        os.environ["FORWARD_TO"],
        boto3.client("s3"),
        boto3.client("ses"),
        event,
    )
