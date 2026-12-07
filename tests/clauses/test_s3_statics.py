"""§3 Static semantics: rules 1–9, every violation at once, each with its path."""

import pytest
from helpers import example, rp, rules

from workflow_kernel.kernel.ports import Target
from workflow_kernel.kernel.statics import Binding, check_bindings, validate

clause = pytest.mark.clause


def used_method_n():
    return {
        "method": "n",
        "purpose": "…",
        "integrations": {"k": {"system": "k", "read": ["get"]}},
        "stages": {"a": {"goal": "…", "establish": {"x": {"fact": "…", "type": "list", "item_of": "k"}}}},
    }


# --------------------------------------------------------------------------- preamble


@clause("§3")
def test_every_violation_is_reported_at_once(write):
    doc = example()
    doc["colour"] = "…"
    doc["stages"]["b"]["confirm"] = "q"
    doc["stages"]["a"]["after"] = ["a"]
    assert rules(validate(write(doc))) >= {1, 2, 3}


@clause("§3")
def test_a_method_that_violates_any_rule_does_not_run(write):
    doc = example()
    doc["stages"]["b"]["confirm"] = "q"
    result = validate(write(doc))
    assert result.method is None and len(result.violations) == 1


@clause("§3")
def test_each_violation_has_its_path(write):
    doc = example()
    doc["stages"]["b"]["establish"]["y"]["record"]["z"]["by"] = "r"
    (v,) = validate(write(doc)).violations
    assert (v.file, v.path, v.rule) == ("method.yaml", "stages.b.establish.y.record.z.by", 4)
    assert v.message


# --------------------------------------------------------------------------- rule 1


@clause("§3 rule 1")
def test_unparseable_yaml_is_an_error(write):
    assert (1, "") in rp(validate(write(None, raw="method: [m\n")))


@clause("§3 rule 1")
def test_a_method_file_is_a_map(write):
    assert (1, "") in rp(validate(write(None, raw="- m\n")))


@clause("§3 rule 1")
def test_a_duplicated_key_is_an_error(write):
    raw = "method: m\npurpose: …\npurpose: …\nstages:\n  a: {goal: …}\n"
    assert (1, "purpose") in rp(validate(write(None, raw=raw, material=None)))


@clause("§3 rule 1")
def test_wrong_cardinality_is_an_error(write):
    doc = example()
    doc["method"] = ["m", "n"]
    assert (1, "method") in rp(validate(write(doc)))


# --------------------------------------------------------------------------- rule 2


@clause("§3 rule 2")
def test_roles_referred_to_exist(write):
    doc = example()
    doc["stages"]["b"]["confirm"] = "q"
    doc["stages"]["a"]["establish"]["d"]["by"] = "q"
    pairs = rp(validate(write(doc)))
    assert {(2, "stages.b.confirm"), (2, "stages.a.establish.d.by")} <= pairs


@clause("§3 rule 2")
def test_user_is_never_declared(write):
    doc = example()
    doc["roles"]["user"] = "…"
    assert (2, "roles.user") in rp(validate(write(doc)))


@clause("§3 rule 2")
def test_stages_referred_to_exist(write):
    doc = example()
    doc["stages"]["b"]["after"] = ["a", "c"]
    assert (2, "stages.b.after[1]") in rp(validate(write(doc)))


@clause("§3 rule 2")
def test_integrations_referred_to_exist(write):
    doc = example()
    doc["stages"]["a"]["integrations"] = ["k", "t"]
    doc["stages"]["a"]["establish"]["x"]["item_of"] = "t"
    pairs = rp(validate(write(doc)))
    assert {(2, "stages.a.integrations[1]"), (2, "stages.a.establish.x.item_of")} <= pairs


@clause("§3 rule 2")
def test_refs_resolve_to_declared_expectations(write):
    doc = example()
    doc["stages"]["b"]["establish"]["y"]["for_each"] = "a.w"
    pairs = rp(validate(write(doc)))
    assert (2, "stages.b.establish.y.for_each") in pairs


@clause("§3 rule 2")
def test_used_methods_exist(write):
    doc = example()
    doc["uses"] = ["n"]
    assert (2, "uses[0]") in rp(validate(write(doc)))


@clause("§3 rule 2")
def test_a_prefixed_ref_names_a_used_method(write):
    used = validate(write(used_method_n(), name="n")).method
    doc = example()
    doc["stages"]["b"]["establish"]["y"]["for_each"] = "n.a.x"
    result = validate(write(doc), uses={"n": used})
    assert (2, "stages.b.establish.y.for_each") in rp(result)


@clause("§3 rule 2")
def test_files_referred_to_exist(write):
    doc = example()
    doc["purpose"] = {"file": "purpose.md"}
    pairs = rp(validate(write(doc, material=None)))
    assert (2, "purpose.file") in pairs


# --------------------------------------------------------------------------- rule 3


@clause("§3 rule 3")
def test_after_is_acyclic(write):
    doc = example()
    doc["stages"]["c"] = {"goal": "…", "after": ["b"]}
    doc["stages"]["b"]["after"] = ["a", "c"]
    assert 3 in rules(validate(write(doc)))


@clause("§3 rule 3")
def test_a_stage_cannot_come_after_itself(write):
    doc = example()
    doc["stages"]["a"]["after"] = ["a"]
    doc["stages"]["c"] = {"goal": "…"}
    assert (3, "stages.a.after") in rp(validate(write(doc)))


@clause("§3 rule 3")
def test_at_least_one_stage_has_no_after(write):
    doc = example()
    doc["stages"]["a"]["after"] = ["b"]
    pairs = rp(validate(write(doc)))
    assert (3, "stages") in pairs


# --------------------------------------------------------------------------- rule 4


@clause("§3 rule 4")
def test_by_only_on_a_decision(write):
    doc = example()
    doc["stages"]["a"]["establish"]["x"]["by"] = "r"
    doc["stages"]["b"]["establish"]["y"]["record"]["z"]["by"] = "r"
    pairs = rp(validate(write(doc)))
    assert {(4, "stages.a.establish.x.by"), (4, "stages.b.establish.y.record.z.by")} <= pairs


@clause("§3 rule 4")
def test_by_on_a_decision_attribute_is_allowed(write):
    doc = example()
    doc["stages"]["b"]["establish"]["y"]["record"]["w"] = {"decision": "…", "by": "r"}
    result = validate(write(doc))
    assert result.violations == ()
    assert result.method.stage("b").expectation("y").attribute("w").by == "r"


# --------------------------------------------------------------------------- rule 5


@clause("§3 rule 5")
def test_an_integration_names_its_system_and_reads_or_acts(write):
    doc = example()
    doc["integrations"]["t"] = {"read": ["get"]}
    doc["integrations"]["u"] = {"system": "u"}
    pairs = rp(validate(write(doc)))
    assert {(5, "integrations.t"), (5, "integrations.u")} <= pairs


@clause("§3 rule 5")
def test_knowledge_is_no_integration_kind(write):
    doc = example()
    doc["integrations"]["k"] = {"knowledge": "material/k.yaml"}
    pairs = rp(validate(write(doc)))
    assert {(1, "integrations.k.knowledge"), (5, "integrations.k")} <= pairs


@clause("§3 rule 5")
def test_a_system_needs_read_or_act(write):
    doc = example()
    doc["integrations"]["s"] = {"system": "s"}
    assert (5, "integrations.s") in rp(validate(write(doc)))


@clause("§3 rule 5")
def test_approve_is_required_with_act(write):
    doc = example()
    del doc["integrations"]["s"]["approve"]
    assert (5, "integrations.s.approve") in rp(validate(write(doc)))


@clause("§3 rule 5")
def test_approve_is_an_existing_role(write):
    doc = example()
    doc["integrations"]["s"]["approve"] = "q"
    assert (5, "integrations.s.approve") in rp(validate(write(doc)))


@clause("§3 rule 5")
def test_approve_by_user_is_allowed(write):
    doc = example()
    doc["integrations"]["s"]["approve"] = "user"
    assert validate(write(doc)).violations == ()


# --------------------------------------------------------------------------- rule 6


@clause("§3 rule 6")
def test_item_of_names_a_system_integration_of_its_method_with_a_read_operation(write):
    doc = example()
    doc["integrations"]["w"] = {"system": "w", "act": ["change"], "approve": "r"}
    doc["stages"]["a"]["establish"]["x"]["item_of"] = "w"
    doc["stages"]["b"]["establish"]["y"]["record"]["z"]["item_of"] = "k"
    pairs = rp(validate(write(doc)))
    assert (6, "stages.a.establish.x.item_of") in pairs
    assert (6, "stages.b.establish.y.record.z.item_of") not in pairs


@clause("§3 rule 1")
def test_item_of_takes_an_integration_name_and_of_is_no_key(write):
    doc = example()
    doc["stages"]["a"]["establish"]["x"]["item_of"] = {"in": "k.items"}
    doc["stages"]["b"]["establish"]["y"]["record"]["z"]["item_of"] = {"in": "k.items.children", "of": "a.x"}
    pairs = rp(validate(write(doc)))
    assert {(1, "stages.a.establish.x.item_of"), (1, "stages.b.establish.y.record.z.item_of")} <= pairs


@clause("§3 rule 6")
def test_material_packaged_with_a_method_is_not_the_languages_to_shape(write):
    for n, material in enumerate(("- i\n", {"items": {"i": "…"}, "other": ["…"]})):
        assert validate(write(example(), name=f"m{n}", material=material)).violations == ()


@clause("§3 rule 7")
def test_a_for_each_target_is_a_list(write):
    doc = example()
    doc["stages"]["a"]["establish"]["x"]["type"] = "text"
    assert (7, "stages.b.establish.y.for_each") in rp(validate(write(doc)))


@clause("§3 rule 7")
def test_a_for_each_target_comes_from_a_stage_in_the_transitive_after(write):
    doc = example()
    doc["stages"]["c"] = {"goal": "…"}
    doc["stages"]["b"]["after"] = ["c"]
    assert (7, "stages.b.establish.y.for_each") in rp(validate(write(doc)))


@clause("§3 rule 7")
def test_the_after_may_be_transitive(write):
    doc = example()
    doc["stages"]["c"] = doc["stages"].pop("b")
    doc["stages"]["b"] = {"goal": "…", "after": ["a"]}
    doc["stages"]["c"]["after"] = ["b"]
    assert validate(write(doc)).violations == ()


@clause("§3 rule 7")
def test_a_for_each_target_may_belong_to_a_used_method(write):
    used = validate(write(used_method_n(), name="n")).method
    doc = example()
    doc["uses"] = ["n"]
    doc["stages"]["b"]["after"] = []
    doc["stages"]["b"]["establish"]["y"]["for_each"] = "n.a.x"
    assert validate(write(doc), uses={"n": used}).violations == ()


# --------------------------------------------------------------------------- rule 8


@clause("§3 rule 8")
def test_an_attribute_has_no_record_or_for_each(write):
    doc = example()
    z = doc["stages"]["b"]["establish"]["y"]["record"]["z"]
    z["record"] = {"w": {"fact": "…"}}
    z["for_each"] = "a.x"
    pairs = rp(validate(write(doc)))
    assert {(8, "stages.b.establish.y.record.z.record"), (8, "stages.b.establish.y.record.z.for_each")} <= pairs


# --------------------------------------------------------------------------- rule 9


class _Target(Target):
    def __init__(self, *operations):
        self._operations = frozenset(operations)

    def operations(self):
        return self._operations


@clause("§3 rule 9")
def test_each_system_is_bound_to_a_target_with_every_named_operation(write):
    method = validate(write(example())).method
    assert (
        check_bindings([method], [Binding("s", _Target("find", "change")), Binding("k", _Target("get", "outline"))])
        == ()
    )


@clause("§3 rule 9")
def test_an_unbound_system_is_an_error(write):
    method = validate(write(example())).method
    assert (9, "integrations.s.system") in rp_of(check_bindings([method], []))


@clause("§3 rule 9")
def test_a_system_is_bound_to_exactly_one_target(write):
    method = validate(write(example())).method
    bindings = [Binding("s", _Target("find", "change")), Binding("s", _Target("find", "change"))]
    assert (9, "integrations.s.system") in rp_of(check_bindings([method], bindings))


@clause("§3 rule 9")
def test_every_named_operation_exists_at_the_target(write):
    method = validate(write(example())).method
    pairs = rp_of(check_bindings([method], [Binding("s", _Target("find"))]))
    assert (9, "integrations.s.act[0]") in pairs


def rp_of(violations):
    return {(v.rule, v.path) for v in violations}
