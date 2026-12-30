"""Writes the weekly share post and its links from a loaded tree."""

import collections
import datetime
import urllib.parse
import zoneinfo

import tree as family_tree

# Fixed tables: the post's language does not follow the locale.
DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
ONE_DAY = datetime.timedelta(days=1)
# Post numbers count share days from this Sunday.
EPOCH = datetime.date(2000, 1, 2)
ADDED = 0
INVITATION = "Photos, stories and corrections are always welcome."

Window = collections.namedtuple("Window", "first last since")
Pick = collections.namedtuple("Pick", "person media rect")
Ask = collections.namedtuple("Ask", "kind line")


def _share_day_beside(date, days, step):
    """The nearest share day after (step 1) or before (step -1) the date."""
    for offset in range(1, 8):
        day = date + offset * step * ONE_DAY
        if DAYS[day.weekday()] in days:
            return day
    raise ValueError(f"no share day in {days}")


def window(today, days, hour, timezone):
    """The dates a post covers, and the time its additions are counted from."""
    following = _share_day_beside(today, days, 1)
    previous = _share_day_beside(today, days, -1)
    since = datetime.datetime.combine(
        previous, datetime.time(hour), zoneinfo.ZoneInfo(timezone)
    )
    return Window(today, following - ONE_DAY, since)


def _day_month(date):
    return f"{date.day} {MONTHS[date.month - 1]}"


def date_range(window):
    first, last = window.first, window.last
    if first == last:
        return _day_month(last)
    start = first.day if first.month == last.month else _day_month(first)
    return f"{start} to {_day_month(last)}"


def post_number(date, days):
    """How many share days fall after EPOCH, up to and including the date."""
    weeks, rest = divmod((date - EPOCH).days, 7)
    partial = sum(
        DAYS[(EPOCH + offset * ONE_DAY).weekday()] in days
        for offset in range(1, rest + 1)
    )
    return weeks * len(set(days)) + partial


def _is_photo(media):
    return bool(media) and family_tree.public(media) and media["mime"][:6] == "image/"


def _photos(tree, person):
    """The person's public references to public images."""
    return [
        ref
        for ref in person["media_list"]
        if family_tree.public(ref) and _is_photo(tree.media.get(ref["ref"]))
    ]


def _crop(ref):
    """The reference's rectangle in percent, or None for none or an unusable one."""
    rect = ref.get("rect") or []
    if len(rect) != 4:
        return None
    x1, y1, x2, y2 = rect = tuple(int(value) for value in rect)
    return rect if 0 <= x1 < x2 <= 100 and 0 <= y1 < y2 <= 100 else None


def archive_pick(tree, people, number):
    """One deceased person's photo: over the people, then over each one's photos."""
    entries = [
        (person, _photos(tree, person))
        for person in people
        if not family_tree.living(tree, person)
    ]
    entries = [(person, refs) for person, refs in entries if refs]
    if not entries:
        return None
    turn, index = divmod(number, len(entries))
    person, refs = entries[index]
    ref = refs[turn % len(refs)]
    return Pick(person, ref["ref"], _crop(ref))


def _dates(window):
    """The window's dates by (month, day); 29 February shares the 28th."""
    dates = {}
    date = window.first
    while date <= window.last:
        dates[date.month, date.day] = date
        if (date.month, date.day) == (2, 28) and (date + ONE_DAY).month == 3:
            dates[2, 29] = date
        date += ONE_DAY
    return dates


def _dated_lines(window, entries):
    """A line for each ((month, day), label) in the window, in date order."""
    dates = _dates(window)
    due = [(dates[key], label) for key, label in entries if key in dates]
    return [
        f"{WEEKDAYS[date.weekday()]} {date.day} {MONTHS[date.month - 1][:3]}: {label}"
        for date, label in sorted(due, key=lambda entry: entry[0])
    ]


def birthdays(tree, people, window, include_deceased):
    entries = []
    for person in people:
        alive = family_tree.living(tree, person)
        if not alive and not include_deceased:
            continue
        label = family_tree.name(person)
        if not alive:
            label += family_tree.lifespan(tree, person)
        birth = family_tree.vital(tree, person, "birth_ref_index")
        entries.append((family_tree.month_day(birth), label))
    return _dated_lines(window, entries)


def _divorced(tree, family):
    """A private divorce counts too: it must not bring the anniversary back."""
    refs = family["event_ref_list"]
    return any(tree.events.get(r["ref"], {}).get("type") == "Divorce" for r in refs)


def _couple(tree, family):
    """Both partners of a family whose anniversary may be listed, else None."""
    if not family_tree.public(family) or _divorced(tree, family):
        return None
    couple = [
        tree.people.get(family[key]) for key in ("father_handle", "mother_handle")
    ]
    if not all(person and family_tree.nameable(tree, person) for person in couple):
        return None
    return couple


def _wedding(tree, family):
    """The first marriage event with a day and a month, else None."""
    marriages = family_tree.events(tree, family, "Marriage")
    return next((e for e in marriages if family_tree.month_day(e)), None)


def anniversaries(tree, people, window, include_deceased):
    handles = {person["handle"] for person in people}
    entries = []
    for family in tree.families.values():
        couple = _couple(tree, family)
        if not couple or handles.isdisjoint(p["handle"] for p in couple):
            continue
        dead = not all(family_tree.living(tree, p) for p in couple)
        wedding = _wedding(tree, family)
        if not wedding or (dead and not include_deceased):
            continue
        label = " and ".join(family_tree.name(p) for p in couple)
        married = family_tree.year(wedding)
        if dead and married:
            label += f" (married {married})"
        entries.append((family_tree.month_day(wedding), label))
    return _dated_lines(window, entries)


def remembrances(tree, people, window):
    entries = [
        (
            family_tree.month_day(family_tree.vital(tree, person, "death_ref_index")),
            family_tree.name(person) + family_tree.lifespan(tree, person),
        )
        for person in people
        if not family_tree.living(tree, person)
    ]
    return _dated_lines(window, entries)


def additions(tree):
    """(people, photos) added by the loaded history that may still be seen."""
    added = {
        (change["obj_class"], change["obj_handle"])
        for transaction in tree.history
        for change in transaction["changes"]
        if change["trans_type"] == ADDED
    }
    people = sum(
        kind == "Person"
        and handle in tree.people
        and family_tree.nameable(tree, tree.people[handle])
        for kind, handle in added
    )
    photos = sum(
        kind == "Media" and _is_photo(tree.media.get(handle)) for kind, handle in added
    )
    return people, photos


def _hidden(tree, record, kind):
    """Whether an event of the type is private or privately referenced."""
    return any(
        tree.events.get(ref["ref"], {}).get("type") == kind
        and not (
            family_tree.public(ref) and family_tree.public(tree.events[ref["ref"]])
        )
        for ref in record["event_ref_list"]
    )


def _birthday_asks(tree, people):
    return [
        f"We don't have a birthday for {family_tree.name(person)}. "
        "Do you know the day and month?"
        for person in people
        if family_tree.name(person)
        and family_tree.living(tree, person)
        and not _hidden(tree, person, "Birth")
        and not family_tree.month_day(
            family_tree.vital(tree, person, "birth_ref_index")
        )
    ]


def _story_asks(pick):
    name = pick and family_tree.name(pick.person)
    return [f"Do you have a story about {name}, or another photo?"] if name else []


def _has_image(tree, person):
    """A private image counts: the photo exists."""
    return any(
        tree.media.get(ref["ref"], {}).get("mime", "")[:6] == "image/"
        for ref in person["media_list"]
    )


def _photo_asks(tree, people):
    return [
        f"We have no photo of {family_tree.name(person)}"
        f"{family_tree.lifespan(tree, person)}. Does anyone have one?"
        for person in people
        if family_tree.name(person)
        and not family_tree.living(tree, person)
        and not _has_image(tree, person)
    ]


def _lacks_wedding_date(tree, family):
    return (
        family["type"] == "Married"
        and not _wedding(tree, family)
        and not _hidden(tree, family, "Marriage")
    )


def _wedding_date_asks(tree, people):
    handles = {person["handle"] for person in people}
    lines = []
    # A fixed order, so the turns do not depend on the order the API answers in.
    for family in sorted(tree.families.values(), key=lambda f: f["handle"]):
        couple = _couple(tree, family)
        if not couple or handles.isdisjoint(p["handle"] for p in couple):
            continue
        names = [family_tree.name(p) for p in couple]
        living = all(family_tree.living(tree, p) for p in couple)
        if all(names) and living and _lacks_wedding_date(tree, family):
            names = " and ".join(names)
            lines.append(f"We don't have a wedding date for {names}. Do you know it?")
    return lines


def ask(tree, people, pick, number, kinds):
    """One request of the family, or None.

    Each listed kind has a turn, and one with nothing to ask gives its turn to
    the next, so the other kinds keep theirs.
    """
    lines_of = {
        "birthday": lambda: _birthday_asks(tree, people),
        "story": lambda: _story_asks(pick),
        "photo": lambda: _photo_asks(tree, people),
        "wedding_date": lambda: _wedding_date_asks(tree, people),
        "invitation": lambda: [INVITATION],
    }
    listed = [kind for kind in lines_of if kind in kinds]
    if not listed:
        return None
    turn, first = divmod(number, len(listed))
    for kind in listed[first:] + listed[:first]:
        lines = lines_of[kind]()
        if lines:
            return Ask(kind, lines[turn % len(lines)])
    return None


def _heading(title):
    """WhatsApp's bold, which the email and the share page render."""
    return f"*{title}*"


def _archive_section(tree, pick, domain):
    if not pick:
        return []
    person = pick.person
    return [
        _heading("From the family archive"),
        family_tree.name(person) + family_tree.lifespan(tree, person),
        f"https://{domain}/person/{person['gramps_id']}",
    ]


def _listing(heading, lines):
    return [_heading(heading), *lines] if lines else []


def _additions_section(tree, window):
    people, photos = additions(tree)
    counts = []
    if people:
        counts.append(f"{people} {'person' if people == 1 else 'people'}")
    if photos:
        counts.append(f"{photos} {'photo' if photos == 1 else 'photos'}")
    if not counts:
        return []
    return [f"New since {_day_month(window.since)}: {', '.join(counts)}"]


def text(tree, people, window, pick, domain, event_types, include_deceased, asked=None):
    """The post, or None when every section but the ask is empty."""
    sections = [_archive_section(tree, pick, domain)]
    if "Birth" in event_types:
        lines = birthdays(tree, people, window, include_deceased)
        sections.append(_listing(f"Birthdays, {date_range(window)}", lines))
    if "Marriage" in event_types:
        lines = anniversaries(tree, people, window, include_deceased)
        sections.append(_listing("Wedding anniversaries", lines))
    if "Death" in event_types:
        lines = remembrances(tree, people, window)
        sections.append(_listing("Remembering", lines))
    sections.append(_additions_section(tree, window))
    filled = ["\n".join(section) for section in sections if section]
    if not filled:
        return None
    if asked:
        filled.append("\n".join([_heading("Can you help?"), asked.line]))
    return "\n\n".join([*filled, f"The family tree: https://{domain}"])


def _encoded(value):
    return urllib.parse.quote(value, safe="")


def share_url(domain, text, pick=None):
    """The share page's link; its fragment never reaches the server."""
    fields = []
    if pick:
        fields.append(f"m={_encoded(pick.media)}")
    if pick and pick.rect:
        fields.append(f"r={','.join(map(str, pick.rect))}")
    fields.append(f"t={_encoded(text)}")
    return f"https://{domain}/_share/#{'&'.join(fields)}"
