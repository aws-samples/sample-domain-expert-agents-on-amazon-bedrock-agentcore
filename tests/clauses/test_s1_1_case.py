"""§1.1 Entities: case, member, document, integration result, and the methods a case runs."""

import hashlib

import pytest
from helpers import example, method_files, opened_case

from workflow_kernel.kernel.case import FoldError
from workflow_kernel.kernel.syntax import MemoryFolder, folder_hash

clause = pytest.mark.clause


@clause("§1.1 case")
def test_a_case_holds_the_methods_it_runs_read_from_the_journal_alone():
    case = opened_case().case()
    joined = case.method("m")
    assert joined.method.stage("b").expectation("y").for_each.expectation == "x"
    assert joined.hash == folder_hash(MemoryFolder(method_files()))
    assert joined.method.integration("k").system == "k"  # packaged material is served by a read-only system
    assert "material/k.yaml" in joined.method.folder.files()  # and pinned with the method's files (G8)


@clause("§1.1 case")
def test_a_joined_method_must_be_valid():
    r = opened_case()
    doc = example()
    doc["method"] = "n"
    doc["stages"]["b"]["confirm"] = "q"
    files = method_files(doc)
    r.add("method.joined", method="n", hash=folder_hash(MemoryFolder(files)), files=files, by="u1")
    with pytest.raises(FoldError):
        r.case()


@clause("§1.1 member")
def test_the_case_admin_is_whoever_opened_the_case_until_they_hand_it_over():
    r = opened_case()
    before = r.add("message.posted", message="q1", member="u1", text="…").seq
    r.add("case.handed_over", to="u3", by="u1")
    case = r.case()
    assert case.admin() == "u3"
    assert case.admin(at=before) == "u1"


@clause("§1.1 member")
def test_a_member_is_bound_to_roles_and_a_role_may_have_several_members():
    r = opened_case()
    r.add("member.bound", member="u3", role="r", by="u1")
    r.add("member.bound", member="u2", role="user", by="u1")
    case = r.case()
    assert case.members_of("r") == ("u2", "u3")
    assert case.roles_of("u2") == ("r", "user")


@clause("§1.1 member")
def test_bindings_are_kept_over_time():
    r = opened_case()
    bound = r.add("member.bound", member="u3", role="r", by="u1").seq
    r.add("member.unbound", member="u2", role="r", by="u1")
    case = r.case()
    assert case.members_of("r") == ("u3",)
    assert case.members_of("r", at=bound) == ("u2", "u3")
    assert case.is_bound("u2", "r", at=bound) and not case.is_bound("u2", "r")


@clause("§1.1 case")
def test_messages_are_recorded_with_their_speaker():
    r = opened_case()
    r.add("message.posted", message="q1", member="u2", text="…")
    r.add("message.posted", message="q2", member="u9", text="…", authenticated="no")
    case = r.case()
    assert (case.message("q1").member, case.message("q1").authenticated) == ("u2", True)
    assert case.message("q2").authenticated is False


@clause("§1.1 document")
def test_a_document_is_stored_versioned_and_quotable():
    r = opened_case()
    r.add("document.added", document="o", text="The first line.\nThe second line.\n", by="u2")
    r.add("document.added", document="o", text="The first line.\nA new second line.\n", by="u2")
    case = r.case()
    first, second = case.document("o").versions
    assert (first.version, second.version) == (1, 2)
    assert first.sha256 == hashlib.sha256(b"The first line.\nThe second line.\n").hexdigest()
    assert case.document("o").occurs("The second line.", version=1)
    assert not case.document("o").occurs("The second line.", version=2)
    assert case.document("o").latest.version == 2


@clause("§1.1 integration result")
def test_an_integration_result_records_the_call_with_its_resolved_target_and_version():
    r = opened_case()
    r.add(
        "call.recorded",
        result="c1",
        stage="m.b",
        integration="s",
        operation="find",
        request={"q": "…"},
        response={"found": ["i"]},
        target="t",
        target_version="1",
    )
    result = r.case().result("c1")
    assert (result.integration, result.operation, result.target, result.target_version) == ("s", "find", "t", "1")
    assert result.resolve(["found", "[0]"]) == "i"
    assert result.resolve(["missing"]) is None
