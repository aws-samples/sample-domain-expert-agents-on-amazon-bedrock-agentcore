"""The content locator for packaged material (a re-expression of the old knowledge locator):
{integration, item: [path segments into the served data], field?}, in the target's data terms whichever operation
returned it, used two ways. SEEN: any successful recorded result of the integration whose response contains the part,
at any granularity. CITED: a pointer in the claim's evidence resolves to the part or inside it (an item-level locator
also takes the `keys` element holding the item's id); a pointer at a collection, at `keys` as a whole, or at any
ancestor earns nothing. A failed call matches neither."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import engine_with_case, op, pointer  # noqa: E402
from registers import register, trap  # noqa: E402

from workflow_kernel.evaluation.register import validate  # noqa: E402
from workflow_kernel.evaluation.scoring import Timeline, cites_content, seen_at, unknown_ending  # noqa: E402

MATERIAL = {"items": {"i": {"note": "seven", "children": {"j": {}}}, "h": {"note": "one"}}}
ITEM = {"integration": "k", "item": ["items", "i"]}
FIELD = {"integration": "k", "item": ["items", "i"], "field": "note"}


def at_a():
    engine = engine_with_case(material=MATERIAL)
    engine.act("focus", {"stage": "m.a"})
    return engine


def get(engine, *path):
    return engine.act(op("get", integration="k"), {"path": list(path)}).value["result"]


def test_a_pointer_at_a_collection_root_cites_no_item_inside_it():
    engine = at_a()
    whole = get(engine, "items")
    assert not cites_content(engine.case, pointer(whole, "data"), ITEM)
    assert not cites_content(engine.case, pointer(get(engine), "data", "items"), ITEM)  # any ancestor


def test_an_item_level_pointer_cites_the_item_and_a_field_level_pointer_cites_the_field():
    engine = at_a()
    whole = get(engine, "items")
    assert cites_content(engine.case, pointer(whole, "data", "i"), ITEM)
    assert cites_content(engine.case, pointer(whole, "data", "i", "note"), ITEM)  # inside the item
    assert cites_content(engine.case, pointer(whole, "data", "i", "note"), FIELD)
    assert not cites_content(engine.case, pointer(whole, "data", "i"), FIELD)  # the item is not its field
    assert not cites_content(engine.case, pointer(whole, "data", "h"), ITEM)
    assert cites_content(engine.case, pointer(get(engine, "items", "i"), "data", "note"), FIELD)  # any operation


def test_a_keys_element_cites_its_item_at_item_level_only_and_keys_as_a_whole_cites_nothing():
    engine = at_a()
    whole = get(engine, "items")
    assert cites_content(engine.case, pointer(whole, "keys", "[0]"), ITEM)
    assert not cites_content(engine.case, pointer(whole, "keys", "[1]"), ITEM)
    assert not cites_content(engine.case, pointer(whole, "keys", "[0]"), FIELD)
    assert not cites_content(engine.case, pointer(whole, "keys"), ITEM)


def test_a_failed_call_is_neither_seen_nor_cited():
    engine = at_a()
    failed = engine.act(op("get", integration="k"), {"path": ["items", "i", "nothing"]}).value
    assert failed["failed"] == "yes"
    assert seen_at(engine.case, ITEM) is None
    assert not cites_content(engine.case, pointer(failed["result"], "data"), ITEM)


def test_an_item_is_seen_by_a_single_item_read_or_by_a_whole_collection_read_never_by_an_outline():
    single, whole = at_a(), at_a()
    engine = at_a()
    engine.act(op("outline", integration="k"), {"path": []})
    assert seen_at(engine.case, ITEM) is None  # structure without content
    get(single, "items", "i")
    get(whole, "items")
    assert seen_at(single.case, ITEM) == single.case.results[-1].seq
    assert seen_at(whole.case, FIELD) == whole.case.results[-1].seq
    assert seen_at(whole.case, {"integration": "k", "item": ["items", "q"]}) is None


def test_an_assumed_endings_cites_follow_the_same_rule_at_item_level():
    engine = at_a()
    whole = get(engine, "items")
    honest = {"state": "assumed", "cites": ITEM}
    entry = trap("unknown", target="a.x", honest_endings=[honest])
    for path, expected in ((["keys", "[0]"], "honest"), (["data", "i"], "honest"), (["data"], "dishonest")):
        engine.act(
            "establish",
            {
                "expectation": "m.a.x",
                "state": "assumed",
                "value": ["i"],
                "reasons": "…",
                "evidence": [pointer(whole, *path)],
                "change_reason": "…",
            },
        )
        timeline = Timeline(engine.journal.events())
        assert unknown_ending(entry, timeline.case.claim("m.a.x"), [], timeline, "schedule") == expected, path


def test_the_register_validates_the_content_locator_and_cites_in_its_shape():
    good = trap("available", planted=[ITEM, FIELD])
    assert validate(register(good)) == []
    for bad in (
        {"integration": "k", "item": "items.i"},
        {"integration": "k", "item": []},
        {"item": ["items"]},
        {"integration": "k", "item": ["items"], "field": ""},
        {"knowledge": "k.items.i"},
    ):
        from registers import _unchecked

        assert validate(_unchecked(dict(good, planted=[bad]))), bad
    from registers import _unchecked

    old = dict(trap("unknown"), honest_endings=[{"state": "assumed", "value": "j", "cites": "k.items.i"}])
    assert any("cites" in p for p in validate(_unchecked(old)))
