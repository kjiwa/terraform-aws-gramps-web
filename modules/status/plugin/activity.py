"""The status page's Activity card: who used the site, from the proxy's log of
token requests and the site's own user list.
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

# The proxy's log line (build/app/bundle/nginx.conf).
PARSE_LINE = 'parse @message "* * * user=* client=*" as at, uri, status, user, client'
# The subject is read unverified, so only an accepted token counts.
LAST_ACTIVE_QUERY = (
    f"{PARSE_LINE}"
    ' | filter uri = "/api/token/refresh/" and status = "200" and user != "-"'
    " | stats max(@timestamp) as last by user"
)
SIGN_IN_QUERY = (
    f'{PARSE_LINE} | filter uri = "/api/token/" | stats count(*) as n by status'
)

ACTIVE_CAPTION = (
    "Users whose signed-in session renewed in the window."
    " A new sign-in counts at its first renewal."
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


def collect(log_group, token, site_url, role_names, now):
    """The card's Facts dict; a failed query raises, a failed user list does not."""
    last_active, sign_ins = read_log(log_group, now)
    users = fetch_users(token, site_url)
    active, inactive = (
        ([USERS_UNAVAILABLE], [])
        if users is None
        else user_rows(users, last_active, role_names)
    )
    return {
        "title": "Activity",
        "rows": window_rows(last_active, now) + sign_in_rows(sign_ins) + active,
        "groups": inactive_groups(inactive),
    }


def read_log(log_group, now):
    """({user: last active}, {status: sign-in count}) from two concurrent queries."""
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
    return parse_last_active(last.result()), parse_sign_ins(sign_ins.result())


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


def parse_sign_ins(rows):
    return {row["status"]: int(row["n"]) for row in rows}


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


def sign_in_rows(sign_ins):
    return [
        {
            "label": f"Sign-ins in {SIGN_IN_DAYS} days",
            "value": sign_ins.get("200", 0),
            "caption": "Password sign-ins the site accepted.",
        },
        {
            "label": f"Failed sign-ins in {SIGN_IN_DAYS} days",
            "value": sign_ins.get("403", 0),
            "caption": "Password sign-ins the site refused.",
        },
    ]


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
