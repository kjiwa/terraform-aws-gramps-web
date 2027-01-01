"""The status page's Activity card: who used the site, from the proxy's log of
token requests, app loads and provider sign-ins, and the site's own user list.
"""

import collections
import concurrent.futures
import datetime
import http.client
import json
import time
import urllib.request

LOOKBACK_DAYS = 365
SIGN_IN_DAYS = 30
WINDOW_DAYS = {"24 hours": 1, "7 days": 7, "30 days": 30, "365 days": LOOKBACK_DAYS}
# A result this size may be cut off.
ROW_LIMIT = 10000
POLL_S = 0.25
# Shared by both queries; the Lambda times out at 20 s, after authenticate().
WAIT_S = 8
USERS_TIMEOUT_S = 4

TOKEN_PATH = "/api/token/"
CALLBACK_PATH = "/api/oidc/callback/"
REFRESH_PATH = "/api/token/refresh/"
APP_LOAD_PATH = "/api/metadata/"
PASSWORD = "password"
PROVIDER_NAMES = {"google": "Google", "microsoft": "Microsoft"}
ACCEPTED = "accepted"
HELD = "held"
FAILED = "failed"
# The app answers 200, with its "Account Under Review" page, for an account no owner
# has enabled.
CALLBACK_OUTCOMES = {"302": ACCEPTED, "200": HELD}
PASSWORD_OUTCOMES = {"200": ACCEPTED, "403": FAILED}
# (outcome, label, caption with password alone, caption lead-in over methods)
SIGN_IN_ROWS = (
    (
        ACCEPTED,
        "Sign-ins",
        "Password sign-ins the site accepted.",
        "Accepted by the site",
    ),
    (
        HELD,
        "Sign-ins held for approval",
        None,
        "Attempts on an account an owner had not yet enabled",
    ),
    (
        FAILED,
        "Failed sign-ins",
        "Password sign-ins the site refused.",
        "Refused or failed",
    ),
)
# The weekly post signs in as a user; the proxy marks its lines by User-Agent. Any client
# can send that, so only an accepted password sign-in is ever left out.
NOTIFIER_CLIENT = "notifier"
UNCOUNTED = "The weekly post's own sign-ins are not counted."

# The proxy's log line (build/app/bundle/nginx.conf).
PARSE_LINE = 'parse @message "* * * user=* client=*" as at, uri, status, user, client'
# The subject is read unverified, so only a request the app accepted counts.
LAST_ACTIVE_QUERY = (
    f"{PARSE_LINE}"
    f' | filter uri in ["{REFRESH_PATH}", "{APP_LOAD_PATH}"]'
    ' and status = "200" and user != "-"'
    " | stats max(@timestamp) as last by user"
)
SIGN_IN_QUERY = (
    f"{PARSE_LINE}"
    f' | filter uri = "{TOKEN_PATH}" or uri like "{CALLBACK_PATH}"'
    " | stats count(*) as n by uri, status, client"
)

ACTIVE_CAPTION = (
    "Users who opened the site, or whose signed-in session renewed, in the window."
)
USERS_UNAVAILABLE = {
    "label": "Users",
    "value": "Unavailable",
    "caption": "The site's user list could not be read.",
}

_logs = None


def logs_client():
    global _logs
    if _logs is None:
        import boto3

        _logs = boto3.client("logs")
    return _logs


def collect(log_group, token, site_url, role_names, now, providers=(), notifier=False):
    """The card's Facts dict; a failed query raises, a failed user list does not."""
    last_active, sign_ins = read_log(log_group, now, notifier)
    users = fetch_users(token, site_url)
    active, inactive = (
        ([USERS_UNAVAILABLE], [])
        if users is None
        else user_rows(users, last_active, role_names)
    )
    return {
        "title": "Activity",
        "rows": window_rows(last_active, now)
        + sign_in_rows(sign_ins, providers, notifier)
        + active,
        "groups": inactive_groups(inactive),
    }


def read_log(log_group, now, notifier):
    """({user: last active}, sign-in counts) from two concurrent queries."""
    logs = logs_client()
    deadline = time.monotonic() + WAIT_S
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        last, sign_ins = (
            pool.submit(run_query, logs, log_group, query, days, now, deadline)
            for query, days in (
                (LAST_ACTIVE_QUERY, LOOKBACK_DAYS),
                (SIGN_IN_QUERY, SIGN_IN_DAYS),
            )
        )
    return parse_last_active(last.result()), parse_sign_ins(sign_ins.result(), notifier)


def run_query(logs, log_group, query, days, now, deadline):
    query_id = logs.start_query(
        logGroupName=log_group,
        startTime=int((now - datetime.timedelta(days=days)).timestamp()),
        endTime=int(now.timestamp()),
        queryString=query,
        limit=ROW_LIMIT,
    )["queryId"]
    rows = wait_for_results(logs, query_id, log_group, deadline)
    if len(rows) >= ROW_LIMIT:
        raise RuntimeError(f"{log_group}: query reached the {ROW_LIMIT} row limit")
    return [{f["field"]: f["value"] for f in row} for row in rows]


def wait_for_results(logs, query_id, log_group, deadline):
    while True:
        r = logs.get_query_results(queryId=query_id)
        state = r.get("status")
        if state == "Complete":
            return r.get("results", [])
        if state not in ("Scheduled", "Running"):
            raise RuntimeError(f"{log_group}: query {state}")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"{log_group}: query not complete in time")
        time.sleep(POLL_S)


def parse_last_active(rows):
    return {
        row["user"]: datetime.datetime.fromisoformat(row["last"]).replace(
            tzinfo=datetime.UTC
        )
        for row in rows
    }


def parse_sign_ins(rows, notifier):
    """Counter of (method, outcome), without the weekly post's own where one runs."""
    counts = collections.Counter()
    for row in rows:
        outcome = sign_in_outcome(row["uri"], row["status"])
        if outcome and not (notifier and weekly_post(row, outcome)):
            counts[outcome] += int(row["n"])
    return counts


def weekly_post(row, outcome):
    return outcome == (PASSWORD, ACCEPTED) and row.get("client") == NOTIFIER_CLIENT


def sign_in_outcome(uri, status):
    """(method, outcome) for a log line, or None for one that has no outcome."""
    if uri != TOKEN_PATH:
        return uri.removeprefix(CALLBACK_PATH), CALLBACK_OUTCOMES.get(status, FAILED)
    if status in PASSWORD_OUTCOMES:
        return PASSWORD, PASSWORD_OUTCOMES[status]
    return None


def fetch_users(token, site_url):
    """Every user from GET /api/users/, or None on any failure."""
    if not token:
        users_failed("no caller token")
        return None
    req = urllib.request.Request(
        f"{site_url}/api/users/",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=USERS_TIMEOUT_S) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, http.client.HTTPException) as e:
        users_failed(f"{type(e).__name__}: {e}")
        return None
    if not isinstance(body, list):
        users_failed("/api/users/ response is not a list")
        return None
    return body


def users_failed(reason):
    print(json.dumps({"users_failed": reason}))


def window_rows(last_active, now):
    """One count per window; the first row's caption defines them all."""
    rows = [
        {
            "label": f"Active in {window}",
            "value": sum(
                now - last <= datetime.timedelta(days=days)
                for last in last_active.values()
            ),
        }
        for window, days in WINDOW_DAYS.items()
    ]
    rows[0]["caption"] = ACTIVE_CAPTION
    return rows


def sign_in_rows(counts, providers, notifier):
    """One total per outcome; with providers, each caption splits its total."""
    methods = sign_in_methods(counts, providers)
    rows = []
    for outcome, label, password_only, lead_in in SIGN_IN_ROWS:
        # A password sign-in is never held, so password alone has no such row.
        by_method = {
            method: counts[method, outcome]
            for method in methods
            if (method, outcome) != (PASSWORD, HELD)
        }
        if not by_method:
            continue
        caption = password_only
        if methods != [PASSWORD]:
            caption = f"{lead_in}: {method_split(by_method)}."
        if notifier and outcome == ACCEPTED:
            caption = f"{caption} {UNCOUNTED}"
        rows.append(
            {
                "label": f"{label} in {SIGN_IN_DAYS} days",
                "value": sum(by_method.values()),
                "caption": caption,
            }
        )
    return rows


def sign_in_methods(counts, providers):
    """Password, the configured providers, then any other with a sign-in.

    Anyone can request an unconfigured provider's callback, so its failures
    alone do not list it.
    """
    signed_in = {
        method for (method, outcome), n in counts.items() if outcome == ACCEPTED and n
    }
    return [PASSWORD, *providers, *sorted(signed_in - {PASSWORD, *providers})]


def method_split(by_method):
    return ", ".join(
        f"{n:,} by password"
        if method == PASSWORD
        else f"{n:,} with {PROVIDER_NAMES.get(method, method)}"
        for method, n in by_method.items()
    )


def user_rows(users, last_active, role_names):
    """(Users with activity, most recent first; the rest, by label)."""
    entries = [
        (
            last_active.get(u["user_id"]),
            label,
            role_names.get(u["role"], f"role {u['role']}"),
        )
        for u, label in zip(users, user_labels(users))
    ]
    active = sorted((e for e in entries if e[0]), key=lambda e: e[0], reverse=True)
    inactive = sorted((e for e in entries if not e[0]), key=lambda e: e[1].casefold())
    return (
        [
            {"label": label, "value": f"{last:%Y-%m-%d} UTC", "caption": role}
            for last, label, role in active
        ],
        [{"label": label, "value": role} for _, label, role in inactive],
    )


def inactive_groups(rows):
    if not rows:
        return []
    return [
        {"title": f"No activity in {LOOKBACK_DAYS} days ({len(rows)})", "rows": rows}
    ]


def user_labels(users):
    """Each user's full name, or username; a name users share carries the username."""
    names = [u.get("full_name") or u["name"] for u in users]
    shared = collections.Counter(name.casefold() for name in names)
    return [
        f"{name} ({u['name']})"
        if shared[name.casefold()] > 1 and name != u["name"]
        else name
        for u, name in zip(users, names)
    ]
