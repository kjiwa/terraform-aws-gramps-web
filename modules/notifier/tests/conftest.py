"""Puts the notifier sources on sys.path and builds invented family trees."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambda"))


class Builder:
    """Records shaped like the API's, under handles the test chooses."""

    def __init__(self):
        self.people = {}
        self.families = {}
        self.events = {}
        self.media_objects = {}
        self.alive = set()
        self.changes = []

    def event(self, kind, date=None, private=False, modifier=0, quality=0, calendar=0):
        handle = f"e{len(self.events)}"
        day, month, year = date or (0, 0, 0)
        self.events[handle] = {
            "handle": handle,
            "private": private,
            "type": kind,
            "date": {
                "calendar": calendar,
                "modifier": modifier,
                "quality": quality,
                "dateval": [day, month, year, False],
            },
        }
        return {"ref": handle, "private": False}

    def media(self, handle, mime="image/jpeg", private=False):
        self.media_objects[handle] = {
            "handle": handle,
            "mime": mime,
            "private": private,
        }
        return handle

    def person(
        self,
        handle,
        given,
        surname="Velji",
        birth=None,
        death=None,
        alive=None,
        private=False,
        photos=(),
    ):
        refs = []
        indices = {"birth_ref_index": -1, "death_ref_index": -1}
        for key, kind, date in (
            ("birth_ref_index", "Birth", birth),
            ("death_ref_index", "Death", death),
        ):
            if date:
                indices[key] = len(refs)
                refs.append(self.event(kind, date))
        self.people[handle] = {
            "handle": handle,
            "gramps_id": handle.upper(),
            "private": private,
            "primary_name": {
                "private": False,
                "first_name": given,
                "suffix": "",
                "surname_list": [{"prefix": "", "surname": surname, "connector": ""}],
            },
            "event_ref_list": refs,
            "parent_family_list": [],
            "media_list": [self.media_ref(photo) for photo in photos],
            **indices,
        }
        if alive if alive is not None else not death:
            self.alive.add(handle)
        return self.people[handle]

    def media_ref(self, photo, rect=(), private=False):
        if photo not in self.media_objects:
            self.media(photo)
        return {"ref": photo, "private": private, "rect": list(rect)}

    def family(
        self,
        handle,
        father="",
        mother="",
        children=(),
        events=(),
        private=False,
        type="Married",
    ):
        self.families[handle] = {
            "handle": handle,
            "type": type,
            "private": private,
            "father_handle": father,
            "mother_handle": mother,
            "event_ref_list": list(events),
        }
        for child in children:
            self.people[child]["parent_family_list"].append(handle)
        return self.families[handle]

    def hide_death(self, handle, hidden):
        """Makes the person's death event, or their reference to it, private."""
        person = self.people[handle]
        ref = person["event_ref_list"][person["death_ref_index"]]
        record = ref if hidden == "reference" else self.events[ref["ref"]]
        record["private"] = True

    def change(self, obj_class, handle, trans_type=0):
        self.changes.append(
            {"obj_class": obj_class, "obj_handle": handle, "trans_type": trans_type}
        )

    def tree(self):
        import tree

        return tree.Tree(
            self.people,
            self.families,
            self.events,
            self.media_objects,
            self.alive,
            [{"changes": self.changes}],
        )


@pytest.fixture
def build():
    return Builder()
