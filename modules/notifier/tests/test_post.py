import datetime
import urllib.parse

import post
import pytest
import tree

ALL = ["Birth", "Marriage", "Death"]
TODAY = datetime.date(2027, 1, 3)


def week(today=TODAY, days=("SUN",)):
    return post.window(today, list(days), 8, "America/Toronto")


def everyone(build):
    return sorted(build.people.values(), key=lambda p: p["gramps_id"])


def sample(build):
    """The family behind the post in the design."""
    build.person(
        "i0012",
        "Noor Mohamed",
        birth=(1, 6, 1901),
        death=(1, 7, 1975),
        photos=["m1"],
    )
    build.person("i0013", "Amina", birth=(4, 1, 1990))
    build.person("i0014", "Sultan", birth=(8, 1, 1920), death=(2, 5, 1998))
    build.person("i0015", "Karim", "Dhanani", birth=(1, 6, 1988))
    build.person("i0016", "Fatma", birth=(1, 3, 1905), death=(9, 1, 1980))
    build.family(
        "f1",
        father="i0015",
        mother="i0013",
        events=[build.event("Marriage", (6, 1, 2015))],
    )
    for handle in ("i0013", "i0014", "i0015"):
        build.change("Person", handle)
    for number in range(2, 7):
        build.change("Media", build.media(f"m{number}"))
    return build


def text(build, event_types=ALL, include_deceased=True, window=None, pick=True):
    loaded = build.tree()
    people = everyone(build)
    chosen = post.archive_pick(loaded, people, 0) if pick else None
    return post.text(
        loaded,
        people,
        window or week(),
        chosen,
        "example.org",
        event_types,
        include_deceased,
    )


ASKS = ["birthday", "story", "photo", "wedding_date", "invitation"]
INVITATION = "Photos, stories and corrections are always welcome."


def ask(build, kinds, number=0, people=None):
    loaded = build.tree()
    people = everyone(build) if people is None else people
    pick = post.archive_pick(loaded, people, number)
    return post.ask(loaded, people, pick, number, kinds)


def asked_text(build, kinds):
    loaded, people = build.tree(), everyone(build)
    pick = post.archive_pick(loaded, people, 0)
    asked = post.ask(loaded, people, pick, 0, kinds)
    return post.text(
        loaded, people, week(), pick, "example.org", ALL, True, asked=asked
    )


def test_text_is_the_designed_post(build):
    assert text(sample(build)).split("\n") == [
        "*From the family archive*",
        "Noor Mohamed Velji (1901-1975)",
        "https://example.org/person/I0012",
        "",
        "*Birthdays, 3 to 9 January*",
        "Mon 4 Jan: Amina Velji",
        "Fri 8 Jan: Sultan Velji (1920-1998)",
        "",
        "*Wedding anniversaries*",
        "Wed 6 Jan: Karim Dhanani and Amina Velji",
        "",
        "*Remembering*",
        "Sat 9 Jan: Fatma Velji (1905-1980)",
        "",
        "New since 27 December: 3 people, 5 photos",
        "",
        "The family tree: https://example.org",
    ]


@pytest.mark.parametrize(
    "event_type, heading",
    [
        ("Birth", "Birthdays"),
        ("Marriage", "Wedding anniversaries"),
        ("Death", "Remembering"),
    ],
)
def test_each_event_type_switches_its_section(build, event_type, heading):
    sample(build)
    others = [kind for kind in ALL if kind != event_type]
    assert heading in text(build, event_types=[event_type])
    assert heading not in text(build, event_types=others)


def test_without_the_deceased_birthdays_name_the_living_only(build):
    lines = post.birthdays(sample(build).tree(), everyone(build), week(), False)
    assert lines == ["Mon 4 Jan: Amina Velji"]


def test_every_section_empty_is_no_post(build):
    build.person("i1", "one")
    assert text(build) is None


def test_empty_sections_are_dropped(build):
    build.person("i1", "one", birth=(4, 1, 1990))
    build.change("Person", "i1")
    assert text(build).split("\n") == [
        "*Birthdays, 3 to 9 January*",
        "Mon 4 Jan: one Velji",
        "",
        "New since 27 December: 1 person",
        "",
        "The family tree: https://example.org",
    ]


def test_one_photo_alone_is_singular(build):
    build.change("Media", build.media("m1"))
    assert text(build).splitlines()[0] == "New since 27 December: 1 photo"


def test_additions_count_only_public_additions(build):
    build.person("i1", "one")
    build.person("i2", "two", private=True)
    build.person("i3", "three")
    build.change("Person", "i1")
    build.change("Person", "i1")
    build.change("Person", "i2")
    build.change("Person", "i3", trans_type=1)
    build.change("Person", "gone")
    build.change("7", "i1")
    build.change("Media", build.media("m1"))
    build.change("Media", build.media("m2", private=True))
    build.change("Media", build.media("m3", mime="application/pdf"))
    assert post.additions(build.tree()) == (1, 1)


def test_window_runs_to_the_day_before_the_next_share_day():
    window = week()
    assert (window.first, window.last) == (TODAY, datetime.date(2027, 1, 9))
    assert window.since.isoformat() == "2026-12-27T08:00:00-05:00"
    assert post.date_range(window) == "3 to 9 January"


@pytest.mark.parametrize(
    "today, last, since",
    [
        (datetime.date(2027, 1, 3), datetime.date(2027, 1, 5), "2026-12-30"),
        (datetime.date(2027, 1, 6), datetime.date(2027, 1, 9), "2027-01-03"),
        (datetime.date(2027, 1, 7), datetime.date(2027, 1, 9), "2027-01-06"),
    ],
)
def test_window_with_two_share_days(today, last, since):
    window = week(today, ["SUN", "WED"])
    assert (window.first, window.last) == (today, last)
    assert window.since.date().isoformat() == since


def test_window_across_a_year_end(build):
    window = week(datetime.date(2026, 12, 27))
    assert window.last == datetime.date(2027, 1, 2)
    assert post.date_range(window) == "27 December to 2 January"
    build.person("i1", "one", birth=(1, 1, 1990))
    build.person("i2", "two", birth=(30, 12, 1990))
    assert post.birthdays(build.tree(), everyone(build), window, False) == [
        "Wed 30 Dec: two Velji",
        "Fri 1 Jan: one Velji",
    ]


def test_a_window_of_one_day_names_one_date():
    window = week(TODAY, post.DAYS)
    assert post.date_range(window) == "3 January"


@pytest.mark.parametrize(
    "today, line",
    [
        (datetime.date(2027, 2, 28), "Sun 28 Feb: one Velji"),
        (datetime.date(2028, 2, 27), "Tue 29 Feb: one Velji"),
    ],
)
def test_29_february(build, today, line):
    build.person("i1", "one", birth=(29, 2, 1992))
    lines = post.birthdays(build.tree(), everyone(build), week(today), False)
    assert lines == [line]


def test_an_inexact_date_is_skipped(build):
    build.person("i1", "one", birth=(4, 1, 1990))
    build.events["e0"]["date"]["quality"] = 1
    assert post.birthdays(build.tree(), everyone(build), week(), True) == []


def test_private_events_are_left_out(build):
    sample(build)
    for event in build.events.values():
        event["private"] = True
    loaded, people = build.tree(), everyone(build)
    assert post.birthdays(loaded, people, week(), True) == []
    assert post.anniversaries(loaded, people, week(), True) == []
    assert post.remembrances(loaded, people, week()) == []


def test_private_people_are_left_out(build):
    sample(build)
    for person in build.people.values():
        person["private"] = True
    assert tree.scope(build.tree(), ["I0012"]) == []
    assert post.anniversaries(build.tree(), everyone(build), week(), True) == []


@pytest.mark.parametrize("include_deceased", [True, False])
@pytest.mark.parametrize("partner", ["father_handle", "mother_handle"])
@pytest.mark.parametrize("hidden", ["event", "reference"])
def test_a_private_death_leaves_the_person_out_of_every_section(
    build, hidden, partner, include_deceased
):
    build.person("i1", "Hidden", birth=(4, 1, 1950), death=(5, 1, 2000), photos=["m1"])
    build.person("i2", "Partner")
    couple = {"father_handle": "i2", "mother_handle": "i2", partner: "i1"}
    build.family(
        "f1",
        father=couple["father_handle"],
        mother=couple["mother_handle"],
        events=[build.event("Marriage", (6, 1, 1970))],
    )
    build.hide_death("i1", hidden)
    build.change("Person", "i1")
    loaded = build.tree()
    people = tree.scope(loaded, ["I2"])
    pick = post.archive_pick(loaded, people, 0)
    written = post.text(
        loaded, people, week(), pick, "example.org", ALL, include_deceased
    )
    assert written is None


def anniversary(build, divorced=False, private=False, death=None, partner=""):
    build.person("i1", "one", death=death)
    build.person("i2", "two", private=partner == "private")
    events = [build.event("Marriage", (6, 1, 1970))]
    if divorced:
        events.append(build.event("Divorce", private=True))
    build.family(
        "f1",
        father="i1",
        mother="" if partner == "missing" else "i2",
        events=events,
        private=private,
    )
    return build.tree(), [build.people["i1"]]


def test_an_anniversary_needs_one_partner_in_scope(build):
    loaded, people = anniversary(build)
    assert post.anniversaries(loaded, people, week(), False) == [
        "Wed 6 Jan: one Velji and two Velji"
    ]
    assert post.anniversaries(loaded, [], week(), False) == []


@pytest.mark.parametrize(
    "arguments",
    [
        {"divorced": True},
        {"private": True},
        {"partner": "private"},
        {"partner": "missing"},
        {"death": (1, 1, 2000)},
    ],
)
def test_anniversaries_left_out(build, arguments):
    loaded, people = anniversary(build, **arguments)
    assert post.anniversaries(loaded, people, week(), False) == []


def test_an_anniversary_with_a_dead_partner_shows_the_year(build):
    loaded, people = anniversary(build, death=(1, 1, 2000))
    assert post.anniversaries(loaded, people, week(), True) == [
        "Wed 6 Jan: one Velji and two Velji (married 1970)"
    ]


def test_archive_rotates_over_people_then_photos(build):
    build.person("i1", "one", death=(1, 1, 1990), photos=["a1", "a2"])
    build.person("i2", "two", death=(1, 1, 1990), photos=["b1"])
    build.person("i3", "living", photos=["c1"])
    build.person("i4", "no photo", death=(1, 1, 1990))
    loaded, people = build.tree(), everyone(build)
    picked = [post.archive_pick(loaded, people, n).media for n in range(6)]
    assert picked == ["a1", "b1", "a2", "b1", "a1", "b1"]


def test_archive_leaves_out_private_and_other_media(build):
    person = build.person("i1", "one", death=(1, 1, 1990))
    build.media("secret", private=True)
    build.media("scan", mime="application/pdf")
    person["media_list"] = [
        build.media_ref("secret"),
        build.media_ref("scan"),
        build.media_ref("hidden", private=True),
    ]
    assert post.archive_pick(build.tree(), everyone(build), 0) is None
    person["media_list"].append(build.media_ref("open"))
    assert post.archive_pick(build.tree(), everyone(build), 0).media == "open"


@pytest.mark.parametrize(
    "rect, expected",
    [
        ([10, 20, 30, 40], (10, 20, 30, 40)),
        ([], None),
        (None, None),
        ([0, 0, 0, 0], None),
    ],
)
def test_archive_crop(build, rect, expected):
    person = build.person("i1", "one", death=(1, 1, 1990), photos=["m1"])
    person["media_list"][0]["rect"] = rect
    assert post.archive_pick(build.tree(), everyone(build), 0).rect == expected


def test_post_number_counts_share_days():
    days = ["SUN", "WED"]
    numbers = [
        post.post_number(TODAY + datetime.timedelta(days=offset), days)
        for offset in (0, 2, 3, 7)
    ]
    assert numbers == [numbers[0] + extra for extra in (0, 0, 1, 2)]


def fragment(url):
    parts = urllib.parse.urlsplit(url)
    assert (parts.netloc, parts.path, parts.query) == ("example.org", "/_share/", "")
    return dict(urllib.parse.parse_qsl(parts.fragment, strict_parsing=True))


AWKWARD = "A & B = 50% + #1?\nnext line"


def test_share_url_carries_photo_crop_and_text():
    pick = post.Pick({}, "abc123", (10, 20, 30, 40))
    url = post.share_url("example.org", AWKWARD, pick)
    assert fragment(url) == {"m": "abc123", "r": "10,20,30,40", "t": AWKWARD}


def test_share_url_without_crop_or_photo():
    uncropped = post.share_url("example.org", "x", post.Pick({}, "abc", None))
    assert fragment(uncropped) == {"m": "abc", "t": "x"}
    assert fragment(post.share_url("example.org", "x")) == {"t": "x"}


def test_the_ask_sits_between_the_additions_and_the_link(build):
    lines = asked_text(sample(build), ["invitation"]).split("\n")
    assert lines[-6:] == [
        "New since 27 December: 3 people, 5 photos",
        "",
        "*Can you help?*",
        INVITATION,
        "",
        "The family tree: https://example.org",
    ]


def test_without_asks_the_post_does_not_change(build):
    sample(build)
    assert ask(build, []) is None
    assert asked_text(build, []) == text(build)


def test_an_ask_alone_is_no_post(build):
    build.person("i1", "one")
    assert ask(build, ["invitation"]) == ("invitation", INVITATION)
    assert asked_text(build, ["invitation"]) is None


def test_asks_rotate_over_kinds_then_within_a_kind(build):
    build.person("i1", "one")
    build.person("i2", "two")
    build.person("i3", "three", death=(1, 1, 1990))
    # Listed out of order; with no archive photo or family, two kinds pass.
    kinds = ["invitation", "wedding_date", "photo", "story", "birthday"]
    asks = [ask(build, kinds, number) for number in range(11)]
    assert [a.kind for a in asks[:6]] == [
        "birthday",
        "photo",
        "photo",
        "invitation",
        "invitation",
        "birthday",
    ]
    assert [a.line.split(" Velji")[0].split()[-1] for a in asks[::5]] == [
        "one",
        "two",
        "one",
    ]


def test_a_kind_with_nothing_to_ask_leaves_the_other_turns_alone(build):
    build.person("i1", "one")
    kinds = ["birthday", "photo", "invitation"]
    before = [ask(build, kinds, number).kind for number in range(3)]
    build.person("i2", "two", death=(1, 1, 1990))
    after = [ask(build, kinds, number).kind for number in range(3)]
    assert before == ["birthday", "invitation", "invitation"]
    assert after == ["birthday", "photo", "invitation"]


def test_a_kind_not_listed_is_not_looked_for(build):
    couple(build)
    del build.families["f1"]["type"]
    assert ask(build, []) is None
    assert ask(build, ["invitation"]).kind == "invitation"


@pytest.mark.parametrize("kind", ["birthday", "story", "photo", "wedding_date"])
def test_a_person_without_a_name_is_not_asked_about(build, kind):
    build.person("i1", "", surname="", death=(1, 1, 1990))
    build.person("i2", "", surname="")
    build.person("i3", "three", birth=(4, 1, 1990))
    build.person("i4", "", surname="", death=(1, 1, 1990), photos=["m1"])
    build.family("f1", father="i2", mother="i3")
    assert ask(build, [kind]) is None


def test_only_a_configured_kind_is_asked(build):
    build.person("i1", "one")
    build.person("i3", "three", death=(1, 1, 1990))
    assert {ask(build, ["photo"], number).kind for number in range(4)} == {"photo"}


@pytest.mark.parametrize(
    "birth, inexact",
    [
        (None, {}),
        ((0, 0, 1990), {}),
        ((4, 1, 1990), {"modifier": 3}),
        ((4, 1, 1990), {"quality": 1}),
    ],
)
def test_a_birthday_is_asked_for(build, birth, inexact):
    build.person("i1", "one", birth=birth)
    for event in build.events.values():
        event["date"].update(inexact)
    assert ask(build, ["birthday"]) == (
        "birthday",
        "We don't have a birthday for one Velji. Do you know the day and month?",
    )


@pytest.mark.parametrize("hidden", ["event", "reference"])
def test_a_private_birth_is_not_asked_for(build, hidden):
    person = build.person("i1", "one", birth=(0, 0, 1990))
    ref = person["event_ref_list"][0]
    record = ref if hidden == "reference" else build.events[ref["ref"]]
    record["private"] = True
    assert ask(build, ["birthday"]) is None


@pytest.mark.parametrize(
    "arguments", [{"birth": (4, 1, 1990)}, {"death": (1, 1, 2000)}]
)
def test_birthdays_not_asked_for(build, arguments):
    build.person("i1", "one", **arguments)
    assert ask(build, ["birthday"]) is None


@pytest.mark.parametrize("document", [False, True])
def test_a_photo_is_asked_for(build, document):
    photos = [build.media("scan", mime="application/pdf")] if document else []
    build.person("i1", "one", birth=(0, 0, 1901), death=(0, 0, 1975), photos=photos)
    assert ask(build, ["photo"]) == (
        "photo",
        "We have no photo of one Velji (1901-1975). Does anyone have one?",
    )


@pytest.mark.parametrize("hidden", ["image", "reference", None])
def test_a_person_with_any_image_is_not_asked_for_a_photo(build, hidden):
    person = build.person("i1", "one", death=(1, 1, 1990))
    build.media("m1", private=hidden == "image")
    person["media_list"] = [build.media_ref("m1", private=hidden == "reference")]
    assert ask(build, ["photo"]) is None


def test_a_photo_of_the_living_is_not_asked_for(build):
    build.person("i1", "one")
    assert ask(build, ["photo"]) is None


def test_a_story_is_asked_about_the_archive_person(build):
    build.person("i1", "one", death=(1, 1, 1990), photos=["a1"])
    build.person("i2", "two", death=(1, 1, 1990), photos=["b1"])
    assert ask(build, ["story"], 1) == (
        "story",
        "Do you have a story about two Velji, or another photo?",
    )


def test_no_story_without_an_archive_photo(build):
    build.person("i1", "one", death=(1, 1, 1990))
    assert ask(build, ["story"]) is None


def couple(build, events=(), death=None, hidden=False, **family):
    build.person("i1", "one", death=death)
    build.person("i2", "two", private=hidden)
    family = {"father": "i1", "mother": "i2", **family}
    build.family("f1", events=list(events), **family)


WEDDING_ASK = (
    "wedding_date",
    "We don't have a wedding date for one Velji and two Velji. Do you know it?",
)


@pytest.mark.parametrize("date", [None, (0, 0, 1970)])
def test_a_wedding_date_is_asked_for(build, date):
    couple(build, events=[build.event("Marriage", date)] if date else [])
    assert ask(build, ["wedding_date"]) == WEDDING_ASK
    one = [build.people["i1"]]
    assert ask(build, ["wedding_date"], people=one) == WEDDING_ASK
    assert ask(build, ["wedding_date"], people=[]) is None


def test_wedding_dates_take_turns_in_handle_order(build):
    for handle in ("i1", "i2", "i3", "i4"):
        build.person(handle, handle)
    build.family("f2", father="i3", mother="i4")
    build.family("f1", father="i1", mother="i2")
    asks = [ask(build, ["wedding_date"], number) for number in range(2)]
    assert [a.line.split()[7] for a in asks] == ["i1", "i3"]


@pytest.mark.parametrize(
    "arguments",
    [
        {"type": "Unmarried"},
        {"private": True},
        {"hidden": True},
        {"mother": ""},
        {"death": (1, 1, 2000)},
    ],
)
def test_wedding_dates_not_asked_for(build, arguments):
    couple(build, **arguments)
    assert ask(build, ["wedding_date"]) is None


@pytest.mark.parametrize("private", [False, True])
def test_no_wedding_date_is_asked_for_after_a_divorce(build, private):
    couple(build, events=[build.event("Divorce", private=private)])
    assert ask(build, ["wedding_date"]) is None


def test_a_dated_wedding_is_not_asked_for(build):
    couple(build, events=[build.event("Marriage", (6, 1, 1970))])
    assert ask(build, ["wedding_date"]) is None


@pytest.mark.parametrize("hidden", ["event", "reference"])
def test_a_private_marriage_is_not_asked_about(build, hidden):
    ref = build.event("Marriage", private=hidden == "event")
    ref["private"] = hidden == "reference"
    couple(build, events=[ref])
    assert ask(build, ["wedding_date"]) is None
