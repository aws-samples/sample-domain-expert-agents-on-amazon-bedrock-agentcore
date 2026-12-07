"""The folder hash that pins a method folder: SHA-256 over a sorted manifest of file hashes and relative paths."""

import hashlib

from workflow_kernel.kernel.syntax import folder_hash


def test_folder_hash_is_the_sha256_of_the_sorted_manifest(tmp_path):
    (tmp_path / "b").mkdir()
    (tmp_path / "method.yaml").write_text("x\n")
    (tmp_path / "b" / "k.yaml").write_text("y\n")
    lines = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {path}\n"
        for path, data in [("b/k.yaml", b"y\n"), ("method.yaml", b"x\n")]
    )
    assert folder_hash(tmp_path) == hashlib.sha256(lines.encode()).hexdigest()


def test_moving_a_folder_leaves_its_hash_unchanged(tmp_path):
    for name in ("one", "two/deeper"):
        folder = tmp_path / name
        folder.mkdir(parents=True)
        (folder / "method.yaml").write_text("x\n")
    assert folder_hash(tmp_path / "one") == folder_hash(tmp_path / "two" / "deeper")
