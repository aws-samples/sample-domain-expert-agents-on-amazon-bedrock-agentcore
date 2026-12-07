"""The demo pack loads as a host serves it: its index with every part pinned and no judge, its set with its two members
and its two systems, and its method valid at the hash the index and the set pin."""

from new_beans_case import DEMO, METHOD, loaded

from workflow_kernel.kernel.folders import FsFolder
from workflow_kernel.kernel.statics import validate
from workflow_kernel.kernel.syntax import folder_hash
from workflow_kernel.packs import pack as packs


def test_the_index_loads_with_every_part_pinned_and_gives_no_judge():
    index, problems = packs.load_index(DEMO)
    assert problems == [] and index is not None and index.name == "demo"
    assert (index.guidance, index.class_gates) == (None, None)
    systems = DEMO / "systems"
    assert index.systems == {
        "roaster": packs.System(systems / "roaster-fixture.md", systems / "roaster.py"),
        "cafe": packs.System(systems / "cafe-fixture.md", systems / "cafe.py"),
    }


def test_the_set_loads_with_its_two_members_and_its_two_systems():
    _, pack = loaded()
    assert (pack.name, pack.set, pack.admin) == ("demo", "new-beans", "sam")
    assert set(pack.briefs) == {"sam", "alex"}
    assert set(pack.systems) == set(pack.contracts) == {"roaster", "cafe"}


def test_the_method_is_valid_at_the_hash_the_index_and_the_set_pin():
    validation = validate(FsFolder(METHOD))
    assert validation.violations == () and validation.method is not None
    index, pack = loaded()
    assert folder_hash(FsFolder(METHOD)) == index.pins["methods/new_beans"] == dict(pack.methods)["new_beans"]
