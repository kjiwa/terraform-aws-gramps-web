import datetime
import json
import random
import time
import urllib.parse
from unittest import mock

import pytest
import tree

SITE = "https://example.org"


def response(payload):
    body = mock.MagicMock()
    body.__enter__.return_value.read.return_value = json.dumps(payload).encode()
    return body


def requests_of(urlopen):
    return [call.args[0] for call in urlopen.call_args_list]


def ids(people):
    return [person["gramps_id"] for person in people]


def test_sign_in_posts_the_credentials_as_the_notifier():
    with mock.patch.object(tree.urllib.request, "urlopen") as urlopen:
        urlopen.return_value = response({"access_token": "a", "refresh_token": "r"})
        assert tree.sign_in(SITE, "notifier", "secret") == "a"
    (request,) = requests_of(urlopen)
    assert request.full_url == f"{SITE}/api/token/"
    assert request.get_method() == "POST"
    assert request.get_header("User-agent") == "gramps-web-notifier"
    assert json.loads(request.data) == {"username": "notifier", "password": "secret"}


def test_load_reads_the_tree_by_handle():
    since = datetime.datetime(2026, 12, 27, 8, tzinfo=datetime.UTC)
    answers = [
        [{"handle": "p1"}],
        [{"handle": "f1"}],
        [{"handle": "e1"}],
        [{"handle": "m1"}],
        [{"handle": "p1"}],
        [{"changes": []}],
    ]
    with mock.patch.object(tree.urllib.request, "urlopen") as urlopen:
        urlopen.side_effect = [response(answer) for answer in answers]
        loaded = tree.load(SITE, "a", since)
    assert loaded == tree.Tree(
        {"p1": {"handle": "p1"}},
        {"f1": {"handle": "f1"}},
        {"e1": {"handle": "e1"}},
        {"m1": {"handle": "m1"}},
        {"p1"},
        [{"changes": []}],
    )
    urls = [urllib.parse.urlsplit(r.full_url) for r in requests_of(urlopen)]
    queries = [dict(urllib.parse.parse_qsl(u.query)) for u in urls]
    assert [u.path for u in urls] == [
        "/api/people/",
        "/api/families/",
        "/api/events/",
        "/api/media/",
        "/api/people/",
        "/api/transactions/history/",
    ]
    assert "primary_name" in queries[0]["keys"].split(",")
    assert json.loads(queries[4]["rules"]) == {
        "rules": [{"name": "ProbablyAlive", "values": [""]}]
    }
    assert float(queries[5]["after"]) == since.timestamp()
    assert all(
        r.get_header("Authorization") == "Bearer a" for r in requests_of(urlopen)
    )


def test_load_asks_for_the_family_type():
    with mock.patch.object(tree.urllib.request, "urlopen") as urlopen:
        urlopen.side_effect = lambda *args, **kwargs: response([])
        tree.load(SITE, "a", datetime.datetime.now(datetime.UTC))
    families = urllib.parse.urlsplit(requests_of(urlopen)[1].full_url)
    assert "type" in dict(urllib.parse.parse_qsl(families.query))["keys"].split(",")


def test_load_rejects_a_response_that_is_not_a_list():
    with mock.patch.object(tree.urllib.request, "urlopen") as urlopen:
        urlopen.return_value = response({"error": "no"})
        with pytest.raises(tree.TreeError):
            tree.load(SITE, "a", datetime.datetime.now(datetime.UTC))


def test_scope_is_shared_ancestors_and_their_partners(build):
    for handle in ("i1", "i2", "i3", "i4", "i5", "i6", "i7", "i8"):
        build.person(handle, handle)
    build.family("f1", father="i1", children=["i2", "i3"])
    build.family("f2", father="i2", mother="i4", children=["i5"])
    build.family("f3", father="i6", mother="i3")
    # i4's own parents and i4's sibling share no ancestor with i3.
    build.family("f4", father="i7", children=["i4", "i8"])
    assert ids(tree.scope(build.tree(), ["I3"])) == [f"I{n}" for n in range(1, 7)]
    assert ids(tree.scope(build.tree(), ["I8"])) == ["I2", "I4", "I5", "I7", "I8"]


def test_scope_counts_a_family_with_no_parent_as_an_ancestor(build):
    for handle in ("i1", "i2", "i3", "i4"):
        build.person(handle, handle)
    build.family("f1", children=["i1", "i2"])
    build.family("f2", mother="i2", children=["i3"])
    assert ids(tree.scope(build.tree(), ["I1"])) == ["I1", "I2", "I3"]


def test_scope_takes_every_root(build):
    build.person("i1", "one")
    build.person("i2", "two")
    assert ids(tree.scope(build.tree(), ["I1", "I2"])) == ["I1", "I2"]


def test_scope_refuses_an_unknown_root(build):
    with pytest.raises(tree.TreeError, match="I9"):
        tree.scope(build.tree(), ["I9"])


def test_scope_leaves_out_private_people_but_passes_through_them(build):
    build.person("i1", "one")
    build.person("i2", "two", private=True)
    build.person("i3", "three")
    build.person("i4", "four")
    build.people["i4"]["primary_name"]["private"] = True
    build.family("f1", father="i2", children=["i1", "i3", "i4"])
    assert ids(tree.scope(build.tree(), ["I1"])) == ["I1", "I3"]


def by_definition(loaded, roots):
    """Everyone whose own ancestors include one of a root's, and their partners."""

    def ancestors(handle):
        found, pending = set(), [handle]
        while pending:
            current = pending.pop()
            if current in found or current not in loaded.people:
                continue
            found.add(current)
            for family_handle in loaded.people[current]["parent_family_list"]:
                family = loaded.families.get(family_handle)
                if family and tree.parents(family):
                    pending += tree.parents(family)
                elif family:
                    found.add(family_handle)
        return found

    shared = set().union(*(ancestors(root) for root in roots))
    blood = {handle for handle in loaded.people if ancestors(handle) & shared}
    return blood | {
        partner
        for family in loaded.families.values()
        if blood.intersection(tree.parents(family))
        for partner in tree.parents(family)
        if partner in loaded.people
    }


def random_family_tree(build, seed):
    """Families with no, one or two parents, and handles that lead nowhere."""
    chance = random.Random(seed)
    handles = [f"i{n}" for n in range(300)]
    for handle in handles:
        build.person(handle, handle)
    for number in range(160):
        father, mother = (
            chance.choice([*chance.sample(handles, 3), "", "", "gone"])
            for _ in range(2)
        )
        children = chance.sample(handles, chance.choice([0, 1, 1, 2, 3]))
        build.family(f"f{number}", father, mother, children)
    for handle in chance.sample(handles, 20):
        build.people[handle]["parent_family_list"].append("nowhere")
    return chance.sample(handles, chance.choice([1, 2, 3]))


@pytest.mark.parametrize("seed", range(40))
def test_related_matches_its_definition(build, seed):
    roots = random_family_tree(build, seed)
    loaded = build.tree()
    gramps_ids = [root.upper() for root in roots]
    assert tree.related(loaded, gramps_ids) == by_definition(loaded, roots)


def test_related_stays_fast_on_a_large_tree(build):
    # A line of 5,000 generations, each parent with three more children.
    for generation in range(5000):
        line = f"i{generation}"
        fan = [f"i{generation}x{n}" for n in range(3)]
        for handle in (line, *fan):
            build.person(handle, handle)
        if generation:
            build.family(
                f"f{generation}", father=f"i{generation - 1}", children=[line, *fan]
            )
    loaded = build.tree()
    started = time.monotonic()
    assert len(tree.related(loaded, ["I4999"])) == len(loaded.people) - 3
    assert time.monotonic() - started < 5


@pytest.mark.parametrize("hidden", ["event", "reference"])
def test_scope_leaves_out_a_person_whose_death_is_private(build, hidden):
    build.person("i1", "one")
    build.person("i2", "two", death=(1, 2, 1990))
    build.person("i3", "three", death=(1, 2, 1990))
    build.family("f1", children=["i1", "i2", "i3"])
    build.hide_death("i2", hidden)
    assert ids(tree.scope(build.tree(), ["I1"])) == ["I1", "I3"]


@pytest.mark.parametrize(
    "alive, death, expected",
    [
        (True, None, True),
        (False, None, False),
        (True, (1, 2, 1990), False),
        (False, (1, 2, 1990), False),
    ],
)
def test_living_needs_the_rule_and_no_death_event(build, alive, death, expected):
    person = build.person("i1", "one", death=death, alive=alive)
    assert tree.living(build.tree(), person) is expected


def test_name_joins_its_parts(build):
    person = build.person("i1", "Noor Mohamed", "Velji")
    person["primary_name"]["suffix"] = "Jr."
    person["primary_name"]["surname_list"] = [
        {"prefix": "van", "surname": "Velji", "connector": "y"},
        {"prefix": "", "surname": "Dhanani", "connector": ""},
    ]
    assert tree.name(person) == "Noor Mohamed van Velji y Dhanani Jr."


@pytest.mark.parametrize(
    "birth, death, expected",
    [
        ((1, 2, 1901), (3, 4, 1975), " (1901-1975)"),
        ((0, 0, 1901), None, " (born 1901)"),
        (None, (0, 0, 1975), " (died 1975)"),
        (None, None, ""),
    ],
)
def test_lifespan(build, birth, death, expected):
    person = build.person("i1", "one", birth=birth, death=death)
    assert tree.lifespan(build.tree(), person) == expected


def test_lifespan_omits_private_and_inexact_years(build):
    person = build.person("i1", "one", birth=(1, 2, 1901), death=(3, 4, 1975))
    build.events["e0"]["private"] = True
    build.events["e1"]["date"]["modifier"] = 3
    assert tree.lifespan(build.tree(), person) == ""


def test_a_private_event_reference_hides_the_event(build):
    person = build.person("i1", "one", birth=(1, 2, 1901))
    person["event_ref_list"][0]["private"] = True
    assert tree.vital(build.tree(), person, "birth_ref_index") is None
    assert tree.events(build.tree(), person, "Birth") == []


@pytest.mark.parametrize(
    "date, modifier, quality, expected",
    [
        ((4, 1, 1950), 0, 0, (1, 4)),
        ((4, 1, 0), 0, 0, (1, 4)),
        ((0, 1, 1950), 0, 0, None),
        ((4, 0, 1950), 0, 0, None),
        ((4, 1, 1950), 1, 0, None),
        ((4, 1, 1950), 3, 0, None),
        ((4, 1, 1950), 4, 0, None),
        ((4, 1, 1950), 0, 1, None),
        ((4, 1, 1950), 0, 2, None),
    ],
)
def test_month_day_needs_an_exact_day_and_month(
    build, date, modifier, quality, expected
):
    ref = build.event("Birth", date, modifier=modifier, quality=quality)
    assert tree.month_day(build.events[ref["ref"]]) == expected


def test_a_date_in_another_calendar_is_not_exact(build):
    ref = build.event("Birth", (4, 1, 1369), calendar=3)
    event = build.events[ref["ref"]]
    assert tree.month_day(event) is None
    assert tree.year(event) is None
