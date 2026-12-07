"""§2 Syntax: a method is a folder holding method.yaml and the files it refers to."""

import pytest
from helpers import example, rp

from workflow_kernel.kernel.statics import validate

clause = pytest.mark.clause


@clause("§2")
def test_the_specifications_own_example_is_a_valid_method(write):
    result = validate(write(example()))
    assert result.violations == ()
    assert result.method is not None and result.method.name == "m"


@clause("§2")
def test_a_method_is_a_folder_holding_method_yaml(tmp_path):
    folder = tmp_path / "m"
    folder.mkdir()
    result = validate(folder)
    assert (1, "") in rp(result)
    assert result.method is None


@clause("§2")
def test_text_may_be_a_string_or_a_file_in_the_folder(write):
    doc = example()
    doc["guidance"] = {"file": "guidance/g.md"}
    doc["stages"]["a"]["guidance"] = "…"
    result = validate(write(doc, files={"guidance/g.md": "how the expert thinks"}))
    assert result.violations == ()
    assert result.method.guidance.value == "how the expert thinks"
    assert result.method.guidance.file == "guidance/g.md"
    assert result.method.stage("a").guidance.value == "…"


@clause("§2")
def test_a_text_file_must_be_inside_the_methods_folder(write):
    doc = example()
    doc["guidance"] = {"file": "../g.md"}
    assert (1, "guidance.file") in rp(validate(write(doc)))


@clause("§2")
def test_a_text_value_is_a_string_or_a_file_map_and_nothing_else(write):
    doc = example()
    doc["purpose"] = {"file": "p.md", "also": "x"}
    doc["guidance"] = ["…"]
    pairs = rp(validate(write(doc, files={"p.md": "…"})))
    assert (1, "purpose.also") in pairs
    assert (1, "guidance") in pairs


@clause("§2")
def test_a_name_is_lowercase_letters_digits_and_underscore(write):
    doc = example()
    doc["roles"]["R-1"] = "…"
    doc["stages"]["B"] = {"goal": "…"}
    pairs = rp(validate(write(doc)))
    assert (1, "roles.R-1") in pairs
    assert (1, "stages.B") in pairs


@clause("§2")
def test_a_ref_is_stage_dot_expectation(write):
    doc = example()
    doc["stages"]["b"]["establish"]["y"]["for_each"] = "a"
    pairs = rp(validate(write(doc)))
    assert (1, "stages.b.establish.y.for_each") in pairs


@clause("§2")
def test_a_ref_into_a_used_method_is_prefixed_with_its_name(write):
    n = {
        "method": "n",
        "purpose": "…",
        "integrations": {"k": {"system": "k", "read": ["get"]}},
        "stages": {"a": {"goal": "…", "establish": {"x": {"fact": "…", "type": "list", "item_of": "k"}}}},
    }
    used = validate(write(n, name="n"))
    assert used.violations == ()
    m = {
        "method": "m",
        "purpose": "…",
        "uses": ["n"],
        "stages": {
            "a": {
                "goal": "…",
                "establish": {"y": {"judgement": "…", "for_each": "n.a.x", "record": {"z": {"fact": "…"}}}},
            }
        },
    }
    result = validate(write(m, material=None), uses={"n": used.method})
    assert result.violations == ()
    y = result.method.stage("a").expectation("y")
    assert (y.for_each.method, y.for_each.stage, y.for_each.expectation) == ("n", "a", "x")


@clause("§2.1")
def test_method_purpose_and_stages_are_required(write):
    doc = example()
    for key in ("method", "purpose", "stages"):
        del doc[key]
    pairs = rp(validate(write(doc)))
    assert {(1, "method"), (1, "purpose"), (1, "stages")} <= pairs


@clause("§2.1")
def test_stages_keep_method_order(write):
    doc = example()
    doc["stages"] = {"b": doc["stages"]["b"], "a": doc["stages"]["a"]}
    result = validate(write(doc))
    assert result.violations == ()
    assert [s.name for s in result.method.stages] == ["b", "a"]


@clause("§2.1")
def test_root_keys_take_their_value_domains(write):
    doc = example()
    doc["roles"] = ["r"]
    doc["uses"] = "n"
    doc["deliver"] = {"summary": ["…"]}
    doc["colour"] = "…"
    pairs = rp(validate(write(doc)))
    assert {(1, "roles"), (1, "uses"), (1, "deliver.summary"), (1, "colour")} <= pairs


@clause("§2.2")
def test_integration_keys_take_their_value_domains(write):
    doc = example()
    doc["integrations"]["s"]["read"] = "find"
    doc["integrations"]["s"]["act"] = ["Change"]
    doc["integrations"]["s"]["colour"] = "…"
    pairs = rp(validate(write(doc)))
    assert {(1, "integrations.s.read"), (1, "integrations.s.act[0]"), (1, "integrations.s.colour")} <= pairs


@clause("§2.2")
def test_approve_appears_only_with_act(write):
    doc = example()
    doc["integrations"]["s"] = {"system": "s", "read": ["find"], "approve": "r"}
    assert (1, "integrations.s.approve") in rp(validate(write(doc)))


@clause("§2.3")
def test_stage_keys_take_their_value_domains(write):
    doc = example()
    del doc["stages"]["a"]["goal"]
    doc["stages"]["b"]["after"] = "a"
    doc["stages"]["b"]["colour"] = "…"
    pairs = rp(validate(write(doc)))
    assert {(1, "stages.a.goal"), (1, "stages.b.after"), (1, "stages.b.colour")} <= pairs


@clause("§2.3")
def test_confirm_defaults_to_user(write):
    result = validate(write(example()))
    assert result.method.stage("a").confirm == "user"
    assert result.method.stage("b").confirm == "r"


@clause("§2.4")
def test_by_defaults_to_user_and_type_to_text(write):
    doc = example()
    doc["stages"]["a"]["establish"]["e"] = {"decision": "…"}
    result = validate(write(doc))
    assert result.violations == ()
    e = result.method.stage("a").expectation("e")
    assert (e.kind, e.by, e.type) == ("decision", "user", "text")
    assert result.method.stage("a").expectation("x").by is None


@clause("§2.4")
def test_exactly_one_kind(write):
    doc = example()
    doc["stages"]["a"]["establish"]["x"] = {"type": "list"}
    doc["stages"]["a"]["establish"]["d"] = {"fact": "…", "decision": "…"}
    pairs = rp(validate(write(doc)))
    assert {(1, "stages.a.establish.x"), (1, "stages.a.establish.d")} <= pairs


@clause("§2.4")
def test_type_is_one_of_the_five(write):
    doc = example()
    doc["stages"]["a"]["establish"]["d"]["type"] = "boolean"
    assert (1, "stages.a.establish.d.type") in rp(validate(write(doc)))


@clause("§2.4")
def test_options_only_on_text_or_list_and_only_strings(write):
    doc = example()
    doc["stages"]["a"]["establish"]["n"] = {"fact": "…", "type": "number", "options": ["1", "2"]}
    doc["stages"]["a"]["establish"]["d"]["options"] = [["p"], "q"]
    pairs = rp(validate(write(doc)))
    assert (1, "stages.a.establish.n.options") in pairs
    assert (1, "stages.a.establish.d.options[0]") in pairs


@clause("§2.4")
def test_scalars_are_kept_as_written(write):
    raw = (
        "method: m\npurpose: …\nstages:\n  a:\n    goal: …\n    establish:\n"
        "      x: {fact: …, type: yes/no}\n      d: {decision: …, options: [yes, no, on, 2026-01-01]}\n"
    )
    result = validate(write(None, raw=raw, material=None))
    assert result.violations == ()
    assert result.method.stage("a").expectation("x").type == "yes/no"
    assert result.method.stage("a").expectation("d").options == ("yes", "no", "on", "2026-01-01")


@clause("§2.4")
def test_item_of_takes_an_integration_name(write):
    doc = example()
    doc["stages"]["a"]["establish"]["x"]["item_of"] = {"of": "a.d"}
    doc["stages"]["b"]["establish"]["y"]["record"]["z"]["item_of"] = "k.items"
    pairs = rp(validate(write(doc)))
    assert {(1, "stages.a.establish.x.item_of"), (1, "stages.b.establish.y.record.z.item_of")} <= pairs
    doc["stages"]["a"]["establish"]["x"]["item_of"] = doc["stages"]["b"]["establish"]["y"]["record"]["z"]["item_of"] = (
        "k"
    )
    assert validate(write(doc, name="m2")).violations == ()


@clause("§2.4")
def test_for_each_appears_only_with_record(write):
    doc = example()
    del doc["stages"]["b"]["establish"]["y"]["record"]
    assert (1, "stages.b.establish.y.for_each") in rp(validate(write(doc)))


@clause("§2.4")
def test_record_maps_names_to_attributes(write):
    doc = example()
    doc["stages"]["b"]["establish"]["y"]["record"]["z"]["colour"] = "…"
    doc["stages"]["b"]["establish"]["y"]["record"]["w"] = "…"
    pairs = rp(validate(write(doc)))
    assert (1, "stages.b.establish.y.record.z.colour") in pairs
    assert (1, "stages.b.establish.y.record.w") in pairs


@clause("§2.4")
def test_a_list_constraint_constrains_each_element(write):
    from helpers import item_of_example

    result = validate(write(item_of_example()))
    x = result.method.stage("a").expectation("x")
    assert x.type == "list" and x.item_of.integration == "k"
