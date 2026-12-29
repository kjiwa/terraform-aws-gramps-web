"""Passes mail between writers to the privacy contact address and the admin.

A forward to the admin has a Reply-To labelled with the stored message's ID, and
a From that shows the one address a reply will reach. The admin's reply to the
labelled address is rebuilt and sent to that address as the privacy address,
without the admin's own.
"""

import email.errors
import email.utils
import os
import re
from email.header import Header, decode_header, make_header

VERDICTS = ("spamVerdict", "virusVerdict")
DAEMON = "mailer-daemon"
# Keep the rewritten From, which is written unfolded, inside SMTP's line limit.
WRITER_LENGTH = 100
ADDRESS_LENGTH = 254
LINE_LENGTH = 998
DROPPED_HEADERS = {b"return-path", b"sender", b"dkim-signature", b"reply-to"}
BULK_PRECEDENCES = ("bulk", "junk", "auto_reply")
REPLY_HEADERS = (
    b"subject",
    b"date",
    b"mime-version",
    b"content-type",
    b"content-transfer-encoding",
)
# Tells a stored message's label from any other, so only such a one is a key.
STORED_ID = re.compile(r"[a-z0-9]{20,}")
MESSAGE_ID_TOKEN = re.compile(rb"<[!-;=?-~]+>")
BEFORE_BLANK_LINE = re.compile(rb"\r?\n(?=\r?\n)")
FIELD_START = re.compile(rb"(?m)^(?![ \t])")
FOLD = re.compile(r"\r?\n(?=[ \t])")


class UndeliveredForward(Exception):
    pass


class ReplyNotRelayed(Exception):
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


def _unfold(value):
    return FOLD.sub("", value.decode("utf-8", "replace")).strip()


def _label(address, forward_from):
    """What follows the + when the address is a labelled form of forward_from."""
    local, _, domain = forward_from.lower().rpartition("@")
    user, _, host = address.lower().rpartition("@")
    if host != domain or not user.startswith(f"{local}+"):
        return None
    return user[len(local) + 1 :]


def _labelled(forward_from, label):
    local, _, domain = forward_from.rpartition("@")
    return f"{local}+{label}@{domain}"


def _decode_words(text):
    try:
        return str(make_header(decode_header(text)))
    except (LookupError, UnicodeError, ValueError, email.errors.HeaderParseError):
        return text


def _one_line(text):
    """Drops the control characters an encoded word can carry into a header."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def _values(fields, name):
    return [_value(f) for f in fields if _name(f) == name and _value(f).strip()]


def _addresses(values):
    """Each address the values hold, as written.

    The parser closes up white space inside an address, so one that is not in
    the text is left out. One call for each value, so that a malformed one
    voids only itself.
    """
    return [
        address
        for value in values
        for _, address in email.utils.getaddresses([value])
        if address in value
    ]


def _can_be_answered(address, forward_from):
    """Whether a reply can go to it without coming back to the privacy address."""
    return (
        "@" in address
        and len(address) <= ADDRESS_LENGTH
        and address.isascii()
        and address.isprintable()
        and address.lower() != forward_from.lower()
        and _label(address, forward_from) is None
    )


def _reply_address(fields, forward_from):
    """The one address a reply goes to: the first usable of Reply-To, then From.

    The forward shows it and the relay sends to it, so the admin sees where a
    reply goes whatever the writer's Reply-To holds.
    """
    values = _values(fields, b"reply-to") + _values(fields, b"from")
    addresses = _addresses(_unfold(value) for value in values)
    usable = (a for a in addresses if _can_be_answered(a, forward_from))
    return next(usable, None)


def _display_name(fields, reply_address, site_domain):
    from_value = next(iter(_values(fields, b"from")), b"")
    name, address = email.utils.parseaddr(_unfold(from_value))
    name = _one_line(_decode_words(name))[:WRITER_LENGTH].rstrip()
    # "at" keeps a second address out of the display name.
    shown = _one_line(reply_address or address)[:ADDRESS_LENGTH].replace("@", " at ")
    writer = f"{name} ({shown})" if name and shown else name or shown
    return f"{writer} via {site_domain}" if writer else site_domain


def _from_field(display_name, forward_from, newline):
    if display_name.isascii():
        address = email.utils.formataddr((display_name, forward_from))
    else:
        encoded = Header(display_name, "utf-8", header_name="From")
        address = f"{encoded.encode(linesep=newline.decode())} <{forward_from}>"
    return b"From: " + address.encode("ascii") + newline


def _sender_fields(fields, forward_from, message_id, newline):
    """The new From, and a Reply-To that leads back to this message's writer."""
    reply_address = _reply_address(fields, forward_from)
    site_domain = forward_from.rpartition("@")[2]
    display_name = _display_name(fields, reply_address, site_domain)
    added = [_from_field(display_name, forward_from, newline)]
    if reply_address:
        reply_to = _labelled(forward_from, message_id)
        added.append(b"Reply-To: " + reply_to.encode("ascii") + newline)
    return added


def rewrite_headers(raw, forward_from, message_id):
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
    senders = _sender_fields(fields, forward_from, message_id, newline)
    return b"".join(before + senders + after) + rest


def _header_fields(raw):
    header_block = _split_message(raw)[0]
    return _fields(header_block, _newline(header_block))


def _message_ids(fields, name):
    longest = LINE_LENGTH - len("In-Reply-To: ")
    return [
        token
        for value in _values(fields, name)
        for token in MESSAGE_ID_TOKEN.findall(value)
        if len(token) <= longest
    ]


def _threading_fields(original_fields, newline):
    own = _message_ids(original_fields, b"message-id")[:1]
    if not own:
        return []
    references = _message_ids(original_fields, b"references") + own
    while len(b"References: " + b" ".join(references)) > LINE_LENGTH:
        del references[0]
    return [
        b"In-Reply-To: " + own[0] + newline,
        b"References: " + b" ".join(references) + newline,
    ]


def relayed_message(reply, original_fields, writer, forward_from, site_title):
    """The admin's reply under headers that hold nothing that names the admin."""
    header_block, rest = _split_message(reply)
    newline = _newline(header_block)
    fields = _fields(header_block, newline)
    copied = [
        next((f for f in fields if _name(f) == name), b"") for name in REPLY_HEADERS
    ]
    headers = [
        _from_field(_one_line(site_title), forward_from, newline),
        b"To: " + writer.encode("ascii") + newline,
        *copied,
        *_threading_fields(original_fields, newline),
    ]
    return b"".join(headers) + rest


def _failed_verdicts(receipt):
    return [v for v in VERDICTS if receipt[v]["status"] == "FAIL"]


def _local_part(address):
    return email.utils.parseaddr(address)[1].partition("@")[0].lower()


def _is_delivery_notice(mail):
    """Whether a mail system sent this, not a person.

    Only forwards and relayed replies are sent as the privacy address, so a
    notice that reaches it reports one that failed, and forwarding it could
    fail the same way and come back again.
    """
    writers = mail["commonHeaders"].get("from", [])
    return _local_part(mail["source"]) in ("", DAEMON) or any(
        _local_part(writer) == DAEMON for writer in writers
    )


def _ends_in(value, address):
    """Whether the text of a From names this address last, written exactly."""
    text = value.strip().lower()
    return text == address or text.endswith(f"<{address}>")


def _is_from_admin(received, fields, forward_to):
    """Whether From is the admin alone, in SES's reading and in the stored header.

    The DMARC verdict vouches for one From as SES read it, so a second field or
    address, or an address that only a lenient parser reads as the admin's, is
    unchecked. SES's reading is matched by its text alone, since a comma in the
    display name may arrive there unquoted.
    """
    admin = forward_to.lower()
    stored = [_unfold(_value(f)) for f in fields if _name(f) == b"from"]
    reported = received["mail"]["commonHeaders"].get("from", [])
    return (
        len(stored) == 1
        and len(reported) == 1
        and _ends_in(stored[0], admin)
        and _ends_in(reported[0], admin)
        and [a.lower() for _, a in email.utils.getaddresses(stored)] == [admin]
        and received["receipt"]["dmarcVerdict"]["status"] == "PASS"
    )


def _is_automatic(fields):
    """Whether a program wrote it, such as a vacation responder (RFC 3834)."""
    submitted = [
        _unfold(v).partition(";")[0] for v in _values(fields, b"auto-submitted")
    ]
    precedences = [_unfold(v) for v in _values(fields, b"precedence")]
    return (
        any(value.strip().lower() != "no" for value in submitted)
        or any(value.lower() in BULK_PRECEDENCES for value in precedences)
        or bool(_values(fields, b"x-autoreply"))
    )


def _answered_id(recipients, forward_from):
    """The stored message a reply to one of these addresses answers, or None."""
    labels = (_label(recipient, forward_from) for recipient in recipients)
    return next((lb for lb in labels if lb and STORED_ID.fullmatch(lb)), None)


def _read(s3, bucket, key):
    return s3.get_object(Bucket=bucket, Key=key)["Body"].read()


def _error_code(error):
    return getattr(error, "response", {}).get("Error", {}).get("Code")


def _read_original(s3, bucket, answered, message_id):
    try:
        return _read(s3, bucket, answered)
    except Exception as error:
        if _error_code(error) != "NoSuchKey":
            raise
        raise ReplyNotRelayed(
            f"{message_id} answers {answered}, which is no longer held"
        ) from error


def _forward(raw, forward_from, forward_to, ses, message_id):
    sent = ses.send_raw_email(
        Source=forward_from,
        Destinations=[forward_to],
        RawMessage={"Data": rewrite_headers(raw, forward_from, message_id)},
    )
    print(f"forwarded {message_id} as {sent['MessageId']}")


def _relay(reply, bucket, forward_from, site_title, s3, ses, message_id, answered):
    original = _header_fields(_read_original(s3, bucket, answered, message_id))
    writer = _reply_address(original, forward_from)
    if not writer:
        raise ReplyNotRelayed(f"{message_id} answers {answered}, which names no writer")
    data = relayed_message(reply, original, writer, forward_from, site_title)
    sent = ses.send_raw_email(
        Source=forward_from,
        Destinations=[writer],
        RawMessage={"Data": data},
    )
    print(f"relayed {message_id} to the writer of {answered} as {sent['MessageId']}")


def run(bucket, forward_from, forward_to, site_title, s3, ses, event):
    received = event["Records"][0]["ses"]
    message_id = received["mail"]["messageId"]
    if _is_delivery_notice(received["mail"]):
        raise UndeliveredForward(
            f"{message_id} is a delivery notice for an earlier forward or reply"
        )
    raw = _read(s3, bucket, message_id)
    fields = _header_fields(raw)
    from_admin = _is_from_admin(received, fields, forward_to)
    recipients = received["receipt"]["recipients"]
    answered = _answered_id(recipients, forward_from) if from_admin else None
    failed = _failed_verdicts(received["receipt"])
    verdicts = f"{', '.join(failed)} FAIL"
    if from_admin and _is_automatic(fields):
        # A vacation response is neither an answer to relay nor mail the admin lacks.
        print(f"dropped {message_id}: an automatic reply from the admin")
    elif answered and failed:
        # The admin is waiting on this one, so a silent drop would lose it.
        raise ReplyNotRelayed(f"{message_id} answers {answered} but has {verdicts}")
    elif answered:
        _relay(raw, bucket, forward_from, site_title, s3, ses, message_id, answered)
    elif failed:
        print(f"dropped {message_id}: {verdicts}")
    else:
        _forward(raw, forward_from, forward_to, ses, message_id)


def handler(event, context):
    import boto3

    run(
        os.environ["MAIL_BUCKET"],
        os.environ["FORWARD_FROM"],
        os.environ["FORWARD_TO"],
        os.environ["SITE_TITLE"],
        boto3.client("s3"),
        boto3.client("ses"),
        event,
    )
