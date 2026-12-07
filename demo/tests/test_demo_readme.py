"""The README shows the demo's playbook in full: its YAML block is the method file, byte for byte, so the README never
drifts from the method the demo runs."""

import re

from new_beans_case import DEMO, METHOD

README = DEMO.parent / "README.md"


def test_the_readmes_playbook_is_the_method_file_byte_for_byte():
    section = README.read_text(encoding="utf-8").split("\n## The playbook behind it\n", 1)[1].split("\n## ", 1)[0]
    (block,) = re.findall(r"^```yaml no-run\n(.*?)^```$", section, re.S | re.M)
    assert block == (METHOD / "method.yaml").read_text(encoding="utf-8")
