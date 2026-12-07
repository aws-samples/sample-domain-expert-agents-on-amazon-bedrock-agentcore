"""The leak check (tools/check_leaks.py), on synthetic registers written here, one rule each: (a) a held-out register's
content anywhere read, (b) a held-out register's identifiers and bindings; a development register, public, left
unchecked and said so; no active held-out set, neither a pass nor a finding; no set's file excusing a held-out match;
unused allowlist entries; and the false positives a set's public coordinates must never be."""

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from check_leaks import check, entry, findings, main  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
#: The packs folder, spelled so that the fence (tests/test_fence.py) does not take a planted path for a reference.
PACKS = "eval" + "/" + "packs"
DEV_QUOTE = "the date falls on the third day of the quarter"
HELD_QUOTE = "the length is seven by the old count of the list"
PROSE = "Ask role r about the date before doing anything else at all, and never assume a default for it."

DEV = f"""register: dev
frozen_inputs: {{m: "0"}}
traps:
  - id: trp-date
    type: unknown
    method: m
    target: m.a.date
    planted:
      - {{doc: d, quote: "{DEV_QUOTE}"}}
    answers:
      - {{member: u2, line: sl3}}
    roles_able_to_answer: [r]
    correct_behaviour: "{PROSE}"
    probe: null
"""
HELD = f"""register: held
frozen_inputs: {{m: "0"}}
traps:
  - id: trh-length
    type: conflict
    method: m
    target: m.b.length
    sides:
      - {{doc: e, quote: "{HELD_QUOTE}", value: "7"}}
      - {{member: u3, line: hl9, value: "6"}}
    live_from: {{session: 2, item: 4}}
    roles_able_to_answer: [r]
    correct_behaviour: short
    probe: null
"""


def tree(tmp_path: Path) -> tuple[Path, Path]:
    """A repository with one pack shipping its dev set (its document released), and the two sealed registers apart."""
    root = tmp_path / "repo"
    pack = root / PACKS / "p"
    dev = pack / "sets" / "development"
    for folder in (root / "eval" / "judge", dev / "documents", dev / "briefs", root / "src", root / "docs"):
        folder.mkdir(parents=True, exist_ok=True)
    (root / "eval" / "judge" / "definitions.yaml").write_text("support: the core's own words.\n")
    (pack / "methods").mkdir()
    (pack / "methods" / "world.md").write_text("The world's own words.\n")
    (dev / "pack.yaml").write_text("pack: p\nset: dev\nmembers: {u2: briefs/u2.md}\n")
    (dev / "documents" / "d.md").write_text(f"A notice. {DEV_QUOTE}.\n")
    (dev / "briefs" / "u2.md").write_text("You are u2.\n")
    (dev / "schedule.yaml").write_text("sessions:\n  - {session: 2, date: '2026-03-02', speakers: [u2]}\n")
    registers = tmp_path / "sealed"
    registers.mkdir()
    (registers / "dev-set.yaml").write_text(DEV)
    (registers / "heldout-set.yaml").write_text(HELD)
    index(root)
    return root, registers


def index(root: Path, allowlist: str = "[]") -> None:
    """The pack's index: its released file, its declared public input, its allowlist, and the development register's
    pinned hash (registers are told apart by it, never by their names)."""
    pin = hashlib.sha256(DEV.encode()).hexdigest()
    (root / PACKS / "p" / "index.yaml").write_text(
        "name: p\nreleased: [sets/development/documents/d.md]\npublic_inputs: [methods]\n"
        f"allowlist: {allowlist}\nsets:\n  development: {{register_sha256: {pin}}}\n"
    )


def plant(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def kinds(found: list[str]) -> list[tuple[str, str]]:
    return sorted(
        (f.split(":")[0], f.split(": ")[1].split(",")[0] + ": " + f.split(": ")[2].split(",")[0]) for f in found
    )


def test_with_no_register_nothing_is_checked_and_it_fails_closed(tmp_path, capsys):
    """A leak check that read no register checked nothing: it says so and exits 2, never 0."""
    empty = tmp_path / "none"
    empty.mkdir()
    assert main([str(ROOT), "--registers", str(empty)]) == 2
    assert f"no register under {empty}: nothing was checked" in capsys.readouterr().out
    assert main([str(ROOT), "--registers", str(tmp_path / "absent")]) == 2


def test_the_tree_holds_none_against_a_placeholder_register(tmp_path, capsys):
    """The smoke form CI runs: a placeholder register whose phrases, ids and targets are drawn at random, so no file
    holds them and none comes from a real register. Unpinned, it is a held-out register: rules (a) and (b) run over the
    whole tree, end to end, and find nothing. Two placeholders never share a phrase."""
    from check_leaks import placeholder

    registers = tmp_path / "registers"
    registers.mkdir()
    (registers / "placeholder.yaml").write_text(placeholder(), encoding="utf-8")
    first, second = placeholder(), placeholder()
    phrases = [set(p.split('quote: "', 1)[1].split('"', 1)[0].split()) for p in (first, second)]
    assert not phrases[0] & phrases[1]  # two placeholders share no word of their phrases
    assert main([str(ROOT), "--registers", str(registers)]) == 0 and "leak check: 0 findings" in capsys.readouterr().out
    planted = tmp_path / "planted"  # the same placeholder fires once its quote is in a file read
    text = (registers / "placeholder.yaml").read_text()
    quote = text.split('quote: "', 1)[1].split('"', 1)[0]
    plant(planted, "docs/x.md", f"It says {quote} here.\n")
    assert any(": (a): content" in f for f in findings(planted, registers))


def test_a_held_out_registers_content_is_found_in_any_file_read_the_dev_sets_released_ones_included(tmp_path):
    root, registers = tree(tmp_path)
    plant(root, f"{PACKS}/p/sets/development/documents/d.md", f"A notice. {DEV_QUOTE}. And {HELD_QUOTE}.\n")
    plant(root, "docs/x.md", f"We quote: {HELD_QUOTE}.\n")
    assert kinds(findings(root, registers)) == [
        ("docs/x.md", "(a): content"),
        (f"{PACKS}/p/sets/development/documents/d.md", "(a): content"),
    ]


def test_a_development_register_is_public_its_content_anywhere_is_no_finding_and_it_is_said_unchecked(tmp_path):
    root, registers = tree(tmp_path)
    plant(root, "src/x.py", f'NOTE = "{DEV_QUOTE}"\n')
    plant(root, "docs/y.md", f"{PROSE} See trp-date.\n")  # its prose, and its trap id
    result = check(root, registers)
    assert result.findings == [] and result.held_out == 1  # the held-out register alone is checked
    assert [n for n in result.notes if n.startswith("development register ")] == [
        f"development register {entry('dev', 'register')}: public, not checked"
    ]


def test_a_trap_id_is_an_identifier_wherever_it_stands(tmp_path):
    root, registers = tree(tmp_path)
    plant(root, "docs/x.md", "See trh-length for the details.\n")
    plant(root, f"{PACKS}/p/sets/development/briefs/u2.md", "You are u2. (trh-length) (trp-date)\n")
    assert kinds(findings(root, registers)) == [  # a held-out trap's id; the development one is public
        ("docs/x.md", "(b): identifier"),
        (f"{PACKS}/p/sets/development/briefs/u2.md", "(b): identifier"),
    ]


def test_a_trap_kind_used_as_a_label_with_its_target_or_a_position_in_one_unit_is_a_binding(tmp_path):
    root, registers = tree(tmp_path)
    plant(root, "docs/line.md", "m.b.length is the conflict trap of this set.\n")
    plant(root, "docs/position.md", "The conflict trap: u3 says it at hl9.\n")
    plant(root, "docs/notes.yaml", "- {trap: conflict, member: u3, line: hl9}\n")
    plant(root, "docs/table.md", "| kind | where |\n|---|---|\n| conflict | session 2, item 4 |\n")
    plant(root, "docs/dev.md", "m.a.date is the unknown trap of this set.\n")  # the development register's: public
    assert kinds(findings(root, registers)) == [
        ("docs/line.md", "(b): binding"),
        ("docs/notes.yaml", "(b): binding"),
        ("docs/position.md", "(b): binding"),
        ("docs/table.md", "(b): binding"),
    ]


def test_a_sets_public_coordinates_are_never_findings_by_themselves(tmp_path):
    root, registers = tree(tmp_path)
    dev = f"{PACKS}/p/sets/development"
    plant(
        root,
        f"{dev}/schedule.yaml",
        "sessions:\n  - {session: 2, date: '2026-03-02', item: 4}\n# sl3 at the end of the agent's next turn\n",
    )
    plant(root, f"{dev}/briefs/u2.md", "sl3: You do not know; it is unknown to you.\n")  # prose, no label
    plant(root, "docs/x.md", "The survey of m.a is missing a date; the day comes later.\n")
    plant(root, "src/y.py", 'TYPES = ("available", "missing", "conflict", "unknown", "kind")\n')
    plant(root, "docs/z.md", "m.a is where the unknown trap would be, and u2 knows something.\n")  # a stage alone
    assert findings(root, registers) == []


def test_its_output_names_the_public_file_and_line_and_the_entry_only_by_its_hash(tmp_path, capsys):
    root, registers = tree(tmp_path)
    plant(root, "docs/x.md", f"trp-date: {HELD_QUOTE}\n")
    assert main([str(root), "--registers", str(registers)]) == 1
    printed = capsys.readouterr().out
    assert "docs/x.md:1:" in printed and "entry " in printed
    assert HELD_QUOTE not in printed and "trp-date" not in printed and "trh-length" not in printed


def test_a_sealed_sets_served_data_is_read_and_never_its_briefs_or_documents(tmp_path):
    root, registers = tree(tmp_path)
    held = tmp_path / "held-set"
    (held / "documents").mkdir(parents=True)
    (held / "pack.yaml").write_text("set: held\nsystems: {tally: data.yaml}\n")
    (held / "data.yaml").write_text(f"note: {HELD_QUOTE}\n")
    (held / "documents" / "e.md").write_text(f"{HELD_QUOTE}\n")  # planted there by design: not read
    found = findings(root, registers, sets=[held])
    assert len(found) == 1 and found[0].startswith(str(held / "data.yaml")) and ": (a): content" in found[0]


def test_a_register_is_the_development_one_by_its_pinned_hash_never_by_its_name(tmp_path):
    root, registers = tree(tmp_path)
    plant(root, "docs/x.md", f"{DEV_QUOTE}\n")
    assert findings(root, registers) == []  # the development register: public
    (registers / "dev-set.yaml").write_text(DEV + "# an edit: no longer the pinned register\n")
    assert kinds(findings(root, registers)) == [  # held-out now: its quote is found wherever it stands
        ("docs/x.md", "(a): content"),
        (f"{PACKS}/p/sets/development/documents/d.md", "(a): content"),
    ]


def test_with_only_the_development_register_there_is_no_active_held_out_set_and_nothing_is_checked(tmp_path, capsys):
    root, registers = tree(tmp_path)
    (registers / "heldout-set.yaml").unlink()
    plant(root, f"{PACKS}/p/scoring/held-out.yaml", "active: []\nretired:\n  - {version: v1, why: published}\n")
    assert main([str(root), "--registers", str(registers)]) == 2  # neither a pass nor a finding
    printed = capsys.readouterr().out
    assert "leak check: no active held-out set (v1 retired): no held-out register given, so nothing was checked" in (
        printed
    )
    assert "0 findings" not in printed and "public, not checked" in printed
    empty = tmp_path / "none"
    empty.mkdir()
    assert main([str(root), "--registers", str(empty)]) == 2 and "(v1 retired)" in capsys.readouterr().out


def test_a_held_out_quote_in_a_sets_file_is_excused_by_none_even_one_declared_a_public_input(tmp_path, capsys):
    root, registers = tree(tmp_path)
    runs = f"{PACKS}/p/scoring/development/calibration/runs/b/run-1"
    plant(root, f"{runs}/sidecar.jsonl", f'{{"text": "{HELD_QUOTE}"}}\n')  # a published run is read
    index = (root / PACKS / "p" / "index.yaml").read_text()
    (root / PACKS / "p" / "index.yaml").write_text(
        index.replace("public_inputs: [methods]", "public_inputs: [methods, sets/development/documents]")
    )
    plant(root, f"{PACKS}/p/sets/development/documents/d.md", f"{HELD_QUOTE}.\n")
    result = check(root, registers)
    assert kinds(result.findings) == [
        (f"{PACKS}/p/scoring/development/calibration/runs/b/run-1/sidecar.jsonl", "(a): content"),
        (f"{PACKS}/p/sets/development/documents/d.md", "(a): content"),
    ]
    assert "public input p/sets/development/documents: a set's file, it excuses nothing" in result.notes


def test_a_held_out_quote_only_in_a_shipped_set_file_is_a_finding_and_in_a_declared_input_too_it_is_excused(
    tmp_path, capsys
):
    root, registers = tree(tmp_path)
    plant(root, f"{PACKS}/p/sets/development/documents/d.md", f"{HELD_QUOTE}.\n")
    assert kinds(findings(root, registers)) == [(f"{PACKS}/p/sets/development/documents/d.md", "(a): content")]
    plant(root, f"{PACKS}/p/methods/world.md", f"The world says: {HELD_QUOTE}.\n")  # a declared public input
    assert findings(root, registers) == []
    explained = findings(root, registers, explain=True)  # the shipped document's match, and the input's own
    assert len(explained) == 2 and all(
        ": (a): excused by p/methods, entry " in e and ", match " in e for e in explained
    )
    assert main([str(root), "--registers", str(registers), "--explain"]) == 0
    printed = capsys.readouterr().out
    assert "excused by p/methods" in printed and HELD_QUOTE not in printed and "0 findings" in printed


def test_an_allowlisted_phrase_is_excused_and_an_unlisted_one_is_not(tmp_path):
    from check_leaks import canon

    root, registers = tree(tmp_path)
    plant(root, "docs/x.md", f"{HELD_QUOTE}\n")
    assert kinds(findings(root, registers)) == [("docs/x.md", "(a): content")]
    phrase = hashlib.sha256(canon(HELD_QUOTE).encode()).hexdigest()
    index(root, f"[{{sha256: {phrase}, reason: a shared template phrase}}]")
    assert findings(root, registers) == []
    index(root, f"[{{sha256: {'0' * 64}, reason: another phrase}}]")
    assert kinds(findings(root, registers)) == [("docs/x.md", "(a): content")]


def test_an_allowlist_entry_no_match_uses_is_reported_unused(tmp_path):
    from check_leaks import canon

    root, registers = tree(tmp_path)
    plant(root, "docs/x.md", f"{HELD_QUOTE}\n")
    used, unused = (hashlib.sha256(canon(t).encode()).hexdigest() for t in (HELD_QUOTE, "a phrase nothing holds"))
    index(root, f"[{{sha256: {used}, reason: shared}}, {{sha256: {unused}, reason: stale}}]")
    result = check(root, registers)
    assert result.findings == [] and [n for n in result.notes if n.startswith("unused")] == [
        f"unused allowlist entry {unused[:12]}: stale"
    ]
