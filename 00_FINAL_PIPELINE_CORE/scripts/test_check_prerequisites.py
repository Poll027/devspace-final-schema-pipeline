#!/usr/bin/env python3
"""Offline test of check_prerequisites.py on a tiny made-up path. No network, no batches needed.

    python3 test_check_prerequisites.py
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_prerequisites import check  # noqa: E402


def lesson(tile, concepts, nxt, text="", up_next=""):
    blocks = [{"type": "prose", "text": text}, {"type": "up_next", "text": up_next}]
    return {"tile_id": tile, "path_id": "p", "concept_ids": concepts, "completion": {"next_tile_id": nxt},
            "steps": [{"blocks": blocks}]}


GOOD = {
    "order": ["t1", "t2", "t3"],
    "names": {"a.one": "Counting rows in tables", "a.two": "Averaging values in columns", "a.three": "Grouping rows together"},
    "bundles": {"a.one": {"prerequisites": []}, "a.two": {"prerequisites": ["a.one"]}, "a.three": {"prerequisites": ["a.two"]}},
    "lessons": {"t1": lesson("t1", ["a.one"], "t2"), "t2": lesson("t2", ["a.two"], "t3"), "t3": lesson("t3", ["a.three"], None)},
    "copies": {},
}


def errors_of(mutate):
    path = copy.deepcopy(GOOD)
    mutate(path)
    return check(path)[0]


def has(errors, *words):
    return any(all(w in e for w in words) for e in errors)


def test():
    assert check(GOOD) == ([], []), check(GOOD)

    assert has(errors_of(lambda p: p["order"].reverse()), "needs", "taught later")
    assert has(errors_of(lambda p: p["bundles"]["a.two"].update(prerequisites=["a.nope"])), "not a known concept")
    assert has(errors_of(lambda p: p["lessons"]["t3"].update(concept_ids=["a.three", "a.ghost"])), "no glossary bundle")
    assert has(errors_of(lambda p: p["lessons"].pop("t3")), "no lesson exists")
    assert has(errors_of(lambda p: p["lessons"]["t1"]["completion"].update(next_tile_id=None)), "next_tile_id")
    assert has(errors_of(lambda p: p["bundles"]["a.one"].update(prerequisites=["a.three"])), "cycle")

    def orphan(p):
        p["bundles"]["a.four"] = {"prerequisites": []}

    assert has(errors_of(orphan), "no lesson teaches")

    # the text check: a teaser in "up next" is fine, the same words in the body are warned about
    teaser = copy.deepcopy(GOOD)
    teaser["lessons"]["t1"] = lesson("t1", ["a.one"], "t2", up_next="Next: grouping rows together")
    assert check(teaser)[1] == []
    body = copy.deepcopy(GOOD)
    body["lessons"]["t1"] = lesson("t1", ["a.one"], "t2", text="First, grouping rows together is useful.")
    assert any("grouping rows together" in w for w in check(body)[1])
    # a name shared with a concept taught in the same lesson is not a later concept
    shared = copy.deepcopy(GOOD)
    shared["names"]["b.one"] = "Counting rows in tables"
    shared["bundles"]["b.one"] = {"prerequisites": []}
    shared["lessons"]["t3"]["concept_ids"].append("b.one")
    shared["lessons"]["t1"] = lesson("t1", ["a.one"], "t2", text="counting rows in tables")
    assert check(shared)[1] == []
    print("check_prerequisites: all scenarios pass")


if __name__ == "__main__":
    test()
