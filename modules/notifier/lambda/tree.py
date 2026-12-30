"""Reads the family tree from Gramps Web and answers who is in it.

The service user sees private records, so every answer leaves them out.
"""

import collections
import json
import urllib.parse
import urllib.request

USER_AGENT = "gramps-web-notifier"
TIMEOUT_S = 30

PERSON_KEYS = (
    "handle",
    "gramps_id",
    "private",
    "primary_name",
    "birth_ref_index",
    "death_ref_index",
    "event_ref_list",
    "parent_family_list",
    "media_list",
)
FAMILY_KEYS = (
    "handle",
    "private",
    "type",
    "father_handle",
    "mother_handle",
    "event_ref_list",
)
EVENT_KEYS = ("handle", "private", "type", "date")
MEDIA_KEYS = ("handle", "private", "mime")
# A blank date means today.
ALIVE_RULES = {"rules": [{"name": "ProbablyAlive", "values": [""]}]}

# Records by handle; alive is the rule's handles; history is its transactions.
Tree = collections.namedtuple("Tree", "people families events media alive history")


class TreeError(Exception):
    pass


def _request(url, headers, data=None):
    request = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json", **headers},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return json.loads(response.read().decode("utf-8"))


def sign_in(site_url, username, password):
    """An access token for the user."""
    body = json.dumps({"username": username, "password": password}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    return _request(f"{site_url}/api/token/", headers, body)["access_token"]


def _get(site_url, token, path, params):
    """Every row of a list endpoint, which returns all of them without a page."""
    url = f"{site_url}/api/{path}?{urllib.parse.urlencode(params)}"
    rows = _request(url, {"Authorization": f"Bearer {token}"})
    if not isinstance(rows, list):
        raise TreeError(f"/api/{path} did not return a list")
    return rows


def _records(site_url, token, path, keys):
    rows = _get(site_url, token, path, {"keys": ",".join(keys)})
    return {row["handle"]: row for row in rows}


def load(site_url, token, since):
    """The tree, with the changes made after the given aware datetime."""
    alive_params = {"rules": json.dumps(ALIVE_RULES), "keys": "handle"}
    return Tree(
        people=_records(site_url, token, "people/", PERSON_KEYS),
        families=_records(site_url, token, "families/", FAMILY_KEYS),
        events=_records(site_url, token, "events/", EVENT_KEYS),
        media=_records(site_url, token, "media/", MEDIA_KEYS),
        alive={p["handle"] for p in _get(site_url, token, "people/", alive_params)},
        history=_get(
            site_url, token, "transactions/history/", {"after": since.timestamp()}
        ),
    )


def public(record):
    return not record.get("private")


def visible(person):
    """Whether the person may be named."""
    return public(person) and public(person["primary_name"])


def parents(family):
    handles = (family["father_handle"], family["mother_handle"])
    return [handle for handle in handles if handle]


def _ancestors(tree, handle):
    """The person, their ancestors, and each ancestral family naming no parent."""
    found, pending = set(), [handle]
    while pending:
        current = pending.pop()
        if current in found or current not in tree.people:
            continue
        found.add(current)
        for family_handle in tree.people[current]["parent_family_list"]:
            family = tree.families.get(family_handle)
            if family and parents(family):
                pending += parents(family)
            elif family:
                found.add(family_handle)
    return found


def _children(tree):
    """Each parent's children, and those of each family naming no parent."""
    children = collections.defaultdict(list)
    for handle, person in tree.people.items():
        for family_handle in person["parent_family_list"]:
            family = tree.families.get(family_handle)
            if family:
                for above in parents(family) or [family_handle]:
                    children[above].append(handle)
    return children


def _descendants(tree, ancestors):
    """Everyone descending from one of the ancestors, the people among them included."""
    children = _children(tree)
    found, pending = set(), list(ancestors)
    while pending:
        current = pending.pop()
        if current not in found:
            found.add(current)
            pending += children.get(current, ())
    return {handle for handle in found if handle in tree.people}


def _root_handle(tree, gramps_id):
    for handle, person in tree.people.items():
        if person["gramps_id"] == gramps_id:
            return handle
    raise TreeError(f"no person has the root ID {gramps_id}")


def related(tree, roots):
    """Handles of everyone sharing an ancestor with a root, and their partners."""
    shared = set()
    for gramps_id in roots:
        shared |= _ancestors(tree, _root_handle(tree, gramps_id))
    blood = _descendants(tree, shared)
    partners = {
        partner
        for family in tree.families.values()
        if blood.intersection(parents(family))
        for partner in parents(family)
        if partner in tree.people
    }
    return blood | partners


def nameable(tree, person):
    """Whether the post may name the person at all.

    Someone whose death is private is left out: listing them as living is wrong,
    and listing them as dead tells it.
    """
    hidden_death = (
        person["death_ref_index"] >= 0
        and vital(tree, person, "death_ref_index") is None
    )
    return visible(person) and not hidden_death


def scope(tree, roots):
    """The related people who may be named, ordered by Gramps ID."""
    people = (tree.people[handle] for handle in related(tree, roots))
    return sorted(
        (person for person in people if nameable(tree, person)),
        key=lambda person: person["gramps_id"],
    )


def living(tree, person):
    """The rule calls some people with a death event alive."""
    return person["handle"] in tree.alive and person["death_ref_index"] < 0


def name(person):
    primary = person["primary_name"]
    parts = [primary["first_name"]]
    for surname in primary["surname_list"]:
        parts += [surname["prefix"], surname["surname"], surname["connector"]]
    parts.append(primary["suffix"])
    return " ".join(part for part in parts if part)


def _event(tree, ref):
    """The referenced event, unless it or the reference is private."""
    event = tree.events.get(ref["ref"])
    return event if event and public(ref) and public(event) else None


def events(tree, record, kind):
    """A person's or family's public events of one type."""
    found = (_event(tree, ref) for ref in record["event_ref_list"])
    return [event for event in found if event and event["type"] == kind]


def vital(tree, person, index_key):
    """The birth_ref_index or death_ref_index event, or None."""
    index = person[index_key]
    if index < 0:
        return None
    return _event(tree, person["event_ref_list"][index])


def _exact_date(event):
    """[day, month, year, slash] of a Gregorian date without modifier or quality."""
    if not event:
        return None
    date = event["date"]
    if date["calendar"] or date["modifier"] or date["quality"]:
        return None
    return date["dateval"]


def month_day(event):
    """(month, day) of an exact date holding both, else None."""
    date = _exact_date(event)
    if not date or not date[0] or not date[1]:
        return None
    return date[1], date[0]


def year(event):
    date = _exact_date(event)
    return date[2] or None if date else None


def lifespan(tree, person):
    """ " (born-died)", one year said in words when the other is unknown."""
    born = year(vital(tree, person, "birth_ref_index"))
    died = year(vital(tree, person, "death_ref_index"))
    if born and died:
        return f" ({born}-{died})"
    if born:
        return f" (born {born})"
    return f" (died {died})" if died else ""
