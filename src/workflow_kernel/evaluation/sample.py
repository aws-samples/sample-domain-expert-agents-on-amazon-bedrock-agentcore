"""The acceptance-audit sampler: seeded samples of a finished batch's own judge requests, exported
blind for labelling, and the comparison of the batch's verdicts with the sealed labels.

- The frame of a task is its captured requests (evaluation.capture) in canonical key order (batch, run, journal
  position, sub): one batch's, or the union of several batches', the batch compared as its folder name. Its order is
  a FULL
  permutation, random.Random(seed + task_index).sample(frame, len(frame)), with task_index support 0, status 1,
  sentence 2 and simulator 3. A task's sample is the first N.
- The sentence task is not permuted. Its reply pool is the status sample: a reply sentence enters the sentence sample
  when the status item with its key is sealed "states". Every deliverable sentence is included. So the sentence
  export follows the status labels.
- Extension: a task with a class below 8 sealed labels draws the next 10 of its order, round by round, until the
  class reaches 8 or the frame is exhausted. The sentence task extends the status order.
- The export is blind: opaque ids and the requests, no keys and no verdicts. The key file, kept apart, maps each id
  to its task, canonical key, round and place in the order, and records the SHA-256 of its task's definition text.
  That hash salts the task's opaque ids (seed, round and task text). A later round refuses to extend a task whose
  text changed, and the sentence stage when the status or sentence text did; such a task can be redrawn afresh, its
  first N again under the new hash, the other tasks' rounds and labels staying valid. Key files with no per-task
  text hash are superseded, and refused.
- The labels file holds one final label per sealed item. A class's count is the number of labelled items carrying
  it.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

from .capture import canonical
from .requests import ALLOWED, TASKS

TASK_INDEX = {"support": 0, "status": 1, "sentence": 2, "simulator": 3}
ROUND = 10
FLOOR = 8


def frame(captured: list[dict], task: str) -> list[dict]:
    """A task's frame: its captured requests, of one batch or of several, in canonical key order (batch first)."""
    return sorted((e for e in captured if e["question"] == task), key=canonical)


def order(captured: list[dict], seed: int, task: str) -> list[dict]:
    """A task's full permutation of its frame."""
    pool = frame(captured, task)
    return random.Random(seed + TASK_INDEX[task]).sample(pool, len(pool))


def _key(entry: dict) -> tuple:
    k = entry["key"]
    return (k["batch"], k["run"], k["position"], k["sub"])


def text_hashes(definitions: dict[str, str]) -> dict[str, str]:
    """Each task's salt: the SHA-256 of its definition text, the loaded string as rendered into its requests."""
    return {task: hashlib.sha256(definitions[task].encode("utf-8")).hexdigest() for task in TASKS}


class Drawn:
    """What earlier rounds drew, from their key files: the rows under each task's current text hash. A row under
    another hash is superseded once its task has been redrawn; until then, its task is refused (stale_tasks)."""

    def __init__(self, keys: list[dict], hashes: dict[str, str] | None = None):
        self.round = max((k["round"] for k in keys), default=0)
        self.ids = {k["id"] for k in keys}
        self.keys = [k for k in keys if hashes is None or k.get("definition_sha256") == hashes[k["task"]]]
        self.by_task = {task: [k for k in self.keys if k["task"] == task] for task in TASKS}

    def reached(self, task: str) -> int:
        """How far into the task's order earlier rounds drew."""
        places = [k["order"] for k in self.by_task[task] if k["order"] is not None]
        return max(places) + 1 if places else 0

    def keyed(self, task: str) -> set[tuple]:
        return {tuple(k["key"]) for k in self.by_task[task]}


def stale_tasks(keys: list[dict], hashes: dict[str, str], redraw=()) -> dict[str, str]:
    """The tasks a later round refuses to extend: each whose earlier rows were all drawn under another text (its
    definition changed) and that this round does not redraw; and the sentence stage, which reads the status labels,
    when the status task is so refused. Key files that record no per-task text hash are refused outright."""
    whole = [k["id"] for k in keys if "definition_sha256" not in k]
    if whole:
        raise ValueError(
            "the earlier key files record no per-task text hash (a whole-file hash, or none): they are "
            "superseded, so no later round builds on them"
        )
    refused = {}
    for task in TASKS:
        mine = [k for k in keys if k["task"] == task]
        if mine and task not in redraw and not any(k["definition_sha256"] == hashes[task] for k in mine):
            refused[task] = "its definition text changed since the rounds it builds on: redraw it afresh"
    if "status" in refused and "sentence" not in refused:
        refused["sentence"] = "the status text changed since the rounds whose labels it reads"
    return refused


def draw(
    captured: list[dict],
    seed: int,
    sizes: dict[str, int],
    keys: list[dict] | None = None,
    labels: dict[str, str] | None = None,
    *,
    definitions: dict[str, str],
    redraw: dict[str, int | None] | None = None,
    with_sentences: bool = False,
) -> tuple[list[dict], list[dict]]:
    """The next round: its blind export and its key file. `definitions` holds each task's text hash (text_hashes):
    each task's ids are drawn from a stream salted with the seed, the round and that hash, so a task rendered under
    another text never reuses an earlier export's ids, and an amendment to one task relabels only that task. Each
    key-file row records its task's hash (never the export).
    - Round 1 (no key files): the first N of each sized task's order (support, status, simulator).
    - A later round (the earlier key files and the sealed labels): for each task with a class below 8 labels, the
      next 10 of its order (the sentence task extends the status order); and the sentence stage: every deliverable
      sentence, and the reply sentence of each status item sealed "states", not drawn yet. A task stale_tasks
      refuses is skipped (the round proceeds for the others), and so is the sentence stage when it is refused.
    - `redraw` draws a changed task afresh in a later round: its first N again ({task: N}), or for the sentence task
      the sentence stage again, under its new hash; its earlier rows are then superseded, and the other tasks' rounds
      and labels stay valid.
    - `with_sentences` draws the sentence task in parallel with status: with each round's status items, the reply
      sentence of every one of them, whatever its eventual label, and in round 1 every deliverable sentence. Once a
      round has, later rounds do too. Such an item is kept only if it is a deliverable or its status item is sealed
      "states" (kept); every other one is discarded, and never counted, extended from or compared."""
    keys, labels, redraw = keys or [], labels or {}, redraw or {}
    with_status: set[tuple] = set()  # the sentence items drawn with their status items
    refused = stale_tasks(keys, definitions, redraw) if keys else {}
    drawn = Drawn(keys, definitions)
    number = drawn.round + 1
    picked: list[tuple[str, int | None, dict]] = []
    if not keys:
        size: int | None
        for task, size in sizes.items():
            if task == "sentence":
                raise ValueError("the sentence task is not sized: it follows the status labels")
            picked += [(task, i, e) for i, e in enumerate(order(captured, seed, task)[:size])]
        if with_sentences:
            found = _with_status(captured, picked, drawn, deliverables=True)
            with_status |= {_key(e) for _, _, e in found}
            picked += found
    else:
        for task, size in redraw.items():
            if task != "sentence":
                picked += [(task, i, e) for i, e in enumerate(order(captured, seed, task)[:size])]
        counts = class_counts(drawn.keys, labels)
        for task in ("support", "status", "simulator", "sentence"):
            if not drawn.by_task[task] or task in refused or task in redraw:
                continue  # nothing of it labelled under its text yet; refused; or drawn afresh above
            short = any(counts[task].get(label, 0) < FLOOR for label in ALLOWED[task])
            if not short:
                continue
            extended = "status" if task == "sentence" else task
            if extended in redraw:
                continue  # a status drawn afresh this round is its first N alone
            start = drawn.reached(extended)
            already = {(t, i) for t, i, _ in picked}
            picked += [
                (extended, start + i, e)
                for i, e in enumerate(order(captured, seed, extended)[start : start + ROUND])
                if (extended, start + i) not in already
            ]
        parallel = with_sentences or any(k.get("with_status") for k in keys)
        if parallel and "sentence" not in refused:
            found = _with_status(captured, picked, drawn, deliverables=False)
            with_status |= {_key(e) for _, _, e in found}
            picked += found
        if "sentence" not in refused:  # disjoint from the above: those status items have no label yet
            picked += _sentence_stage(captured, drawn, labels)
    streams: dict[str, Any]
    export, key_file, used, streams = [], [], set(drawn.ids), {}
    status_keys = {_key(e) for e in captured if e["question"] == "status"}
    for task, place, entry in picked:
        ids = streams.setdefault(task, random.Random(f"opaque:{seed}:{number}:{definitions[task]}"))
        opaque = f"{ids.getrandbits(64):016x}"
        while opaque in used:
            opaque = f"{ids.getrandbits(64):016x}"
        used.add(opaque)
        export.append({"id": opaque, "task": task, "request": entry["request"]})
        extra = {k: v for k, v in entry["key"].items() if k not in ("batch", "run", "position", "sub")}
        reply = task == "sentence" and _key(entry) in status_keys
        key_file.append(
            {
                "id": opaque,
                "task": task,
                "key": list(_key(entry)),
                "round": number,
                "order": place,
                "definition_sha256": definitions[task],
                **({"extra": extra} if extra else {}),
                **({"status_key": list(_key(entry))} if reply else {}),
                **({"with_status": True} if task == "sentence" and _key(entry) in with_status else {}),
            }
        )
    return export, key_file


def _with_status(captured: list[dict], picked: list[tuple], drawn: Drawn, *, deliverables: bool) -> list[tuple]:
    """The sentence items drawn with a round's status items (`with_sentences`): the reply sentence of each status item
    picked, and, with `deliverables`, every deliverable sentence, none drawn before."""
    status_keys = {_key(e) for e in captured if e["question"] == "status"}
    new = {_key(e) for t, _, e in picked if t == "status"}
    taken = drawn.keyed("sentence")
    return [
        ("sentence", None, e)
        for e in frame(captured, "sentence")
        if _key(e) not in taken and (_key(e) in new or (deliverables and _key(e) not in status_keys))
    ]


def kept(keys: list[dict], labels: dict[str, str]) -> list[dict]:
    """The rows that count: every row but a discarded sentence item, a reply sentence whose status item is not
    sealed "states" (with_sentences draws them before their status labels)."""
    stated = {tuple(k["key"]) for k in keys if k["task"] == "status" and labels.get(k["id"]) == "states"}
    return [k for k in keys if "status_key" not in k or tuple(k["status_key"]) in stated]


def _sentence_stage(captured: list[dict], drawn: Drawn, labels: dict[str, str]) -> list[tuple]:
    """The sentence task's items not drawn yet: every deliverable sentence (a sentence with no status request under
    its key), and the reply sentence of each status item sealed "states"."""
    status_keys = {_key(e) for e in captured if e["question"] == "status"}
    stated = {tuple(k["key"]) for k in drawn.by_task["status"] if labels.get(k["id"]) == "states"}
    taken = drawn.keyed("sentence")
    return [
        ("sentence", None, e)
        for e in frame(captured, "sentence")
        if _key(e) not in taken and (_key(e) not in status_keys or _key(e) in stated)
    ]


def label_problems(keys: list[dict], labels: dict[str, str]) -> list[str]:
    """The sealed labels against the key files: each label names a drawn id, and is one of its task's verdicts."""
    tasks = {k["id"]: k["task"] for k in keys}
    problems = []
    for opaque, label in labels.items():
        if opaque not in tasks:
            problems.append(f"label for {opaque}: no key file draws it")
        elif label not in ALLOWED[tasks[opaque]]:
            problems.append(
                f"label for {opaque}: {label!r} is none of {tasks[opaque]}'s {', '.join(ALLOWED[tasks[opaque]])}"
            )
    return problems


def read_rows(path: Path) -> list[dict]:
    """A JSON-lines file's rows."""
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def read_labels(path: Path) -> dict[str, str]:
    """The labels file (S1): JSON lines of {id, label}, one final label per sealed item; a disputed item is absent."""
    labels: dict[str, str] = {}
    for row in read_rows(path):
        if row["id"] in labels:
            raise ValueError(f"{path}: {row['id']} is labelled twice; the file holds one final label per item")
        labels[row["id"]] = row["label"]
    return labels


def class_counts(keys: list[dict], labels: dict[str, str]) -> dict[str, Counter]:
    """Per task, the labelled items carrying each class, discarded sentence items left out (kept)."""
    counts: dict[str, Counter[str]]
    counts = {task: Counter() for task in TASKS}
    for k in kept(keys, labels):
        if k["id"] in labels:
            counts[k["task"]][labels[k["id"]]] += 1
    return counts


def compare(
    judged: list[dict], keys: list[dict], labels: dict[str, str], gates: dict, batch: str | None = None
) -> dict:
    """Per task and per class, the agreement between a batch's verdicts (its judge records, by question and key) and
    the sealed labels, under the calibration gates: overall at least 0.9, and each class's minimum from the class
    gates, a class below 8 labels being "not assessable (n=…)", never passed. A labelled request the batch never
    judged, or judged with no verdict, is counted apart as unjudged. `batch` (the judged batch's folder name) keeps
    only the keys drawn from that batch, since a judge record's key holds no batch."""
    from .batch import FLOOR as GATED_FLOOR
    from .batch import GATE, NOT_ASSESSABLE

    final: dict[tuple, tuple[int, str | None]] = {}  # each request's last attempt, by key, never by line order
    for record in judged:
        if (
            record.get("kind") == "judgement"
            and record.get("question") in TASKS
            and record.get("key")
            and not isinstance(record["key"][0], str)
        ):
            at = (record["question"], tuple(record["key"]))
            if record.get("attempt", 1) >= final.get(at, (0, None))[0]:
                final[at] = (record.get("attempt", 1), record["verdict"])
    verdict = {at: given for at, (_, given) in final.items()}
    out = {}
    if batch is not None:
        keys = [k for k in keys if k["key"][0] == batch]
    counted = kept(keys, labels)
    for task in TASKS:
        mine = [k for k in counted if k["task"] == task and k["id"] in labels]
        discarded = sum(1 for k in keys if k["task"] == task and k["id"] in labels and k not in counted)
        if not mine:
            continue
        right, unjudged, per = 0, 0, {label: [0, 0] for label in ALLOWED[task]}
        for k in mine:
            given = verdict.get((task, tuple(k["key"][1:])))
            if given is None:
                unjudged += 1
                continue
            ok = given == labels[k["id"]]
            right += ok
            per[labels[k["id"]]][0] += ok
            per[labels[k["id"]]][1] += 1
        n = len(mine) - unjudged
        classes = {}
        for label, (k_, n_) in per.items():
            minimum = gates[task][label]
            assessable = n_ >= GATED_FLOOR and minimum != NOT_ASSESSABLE
            agreement = k_ / n_ if n_ else None
            classes[label] = {
                "n": n_,
                "agreement": agreement,
                "minimum": minimum,
                "met": assessable and agreement >= minimum,
                "status": "assessed" if assessable else f"not assessable (n={n_})",
            }
        overall = right / n if n else None
        assessed = [c for c in classes.values() if c["status"] == "assessed"]
        out[task] = {
            "n": n,
            "unjudged": unjudged,
            "discarded": discarded,
            "agreement": overall,
            "classes": classes,
            "passed": overall is not None and overall >= GATE and all(c["met"] for c in assessed),
        }
    return out


def write(folder: Path, number: int, export: list[dict], key_file: list[dict]) -> tuple[Path, Path]:
    """A round's two files, never overwriting: the blind export, and its key file kept apart."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    paths = folder / f"round-{number}.export.jsonl", folder / f"round-{number}.keys.jsonl"
    if any(p.exists() for p in paths):
        raise FileExistsError(f"round {number} is already written in {folder}")
    for path, rows in zip(paths, (export, key_file)):
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return paths


def captured_key(question: str, key: dict) -> tuple:
    """A captured request's join key: its prompt kind, its canonical key and any extra it carries (such as a trap)."""
    extra = {k: v for k, v in key.items() if k not in ("batch", "run", "position", "sub")}
    return (question, key["batch"], key["run"], key["position"], key["sub"], json.dumps(extra, sort_keys=True))


#: The tasks whose key indexes a reply's segmentation (its sentence's index under head's splitter), so a change in how
#: replies are cut can shift it: their items are joined to their reply and to their sentence's text, never to the index.
#: Every other calibrated task is keyed by journal and sidecar positions alone (a claim's revision, a message, an
#: answer's place among the run's answers), which no view changes: their items keep their key, and their unit's text
#: is checked too.
SHIFTING = ("status", "sentence")
#: What refuses a rebuild whatever is asked: an error in the data, never a unit the view changed.
HARD = ("no key row", "another task", "not captured")
#: What `drop_unmatched` may drop, by an explicit act: units head's view no longer has once.
UNMATCHED = ("gone", "ambiguous")


#: Where each task's frame puts the definition, in every instrument version: the view (and the unit in it) stands
#: before it. An assembled instrument shows the definition twice (the core's text, then the pack's guidance, each
#: beginning with the task's first label), so the view is what stands before the first.
DEFINED_AFTER = {
    "sentence": "Judge the sentence against the record.",
    "status": "\n\nstates: ",
    "simulator": "\n\nwithin_brief: ",
    "support": "\n\nsupported: ",
}


def judged_unit(task: str, user: str) -> str | None:
    """The unit a request judges, whitespace-normalised, read from its text whatever instrument rendered it: a status
    or sentence request's "Sentence:" line, a simulator request's member's message or answer, a support request's
    claim (its view's first line). Each is read from the view, the text before the first definition block
    (DEFINED_AFTER): each task's definition, in every version, begins with its first label, and an assembled
    instrument shows two, the core's and the pack's guidance, either of which may hold any text."""
    if task not in DEFINED_AFTER:
        return None
    view = user.split(DEFINED_AFTER[task], 1)[0]
    if task in ("sentence", "status"):
        found = view.rsplit("\nSentence: ", 1)
        unit = found[1].split("\n", 1)[0] if len(found) == 2 else None  # a sentence is one line
    elif task == "simulator":
        at = max(view.rfind("Member's message: "), view.rfind("Member's answer: "))
        unit = view[at:].split(": ", 1)[1] if at >= 0 else None
    else:
        unit = view.split("\n", 1)[0]
    return " ".join(unit.split()) if unit is not None else None


def reassemble(
    items: list[dict], rows: list[dict], captured: list[dict], drop_unmatched: bool = False
) -> tuple[list[dict], dict[str, list]]:
    """Calibration items rebuilt under the current instrument: each item's request is replaced by the request capture
    now renders for the very unit the item was labelled on, and its id, task and label are kept.

    The item's key row (its id, task and canonical key, as the sampler wrote it) finds its reply or its key. A label
    belongs to the text it was given for, so the join is on the item's own judged text (judged_unit, whitespace-
    normalised). A status or sentence item is joined to its reply (batch, run, journal position) and to its
    sentence's text, never to its sub-index: the sub-index counts the reply's sentences as the splitter cut them, a
    change in head's splitter shifts it, and a join on it would rebuild the label onto a neighbouring sentence. Found
    once in the reply, the item is rebuilt at head's index; found nowhere, it is "gone"; found more than once,
    "ambiguous". Any other item keeps its key (SHIFTING says why it cannot shift), and the unit there must be its
    own, or it is "gone". Nothing is ever rebuilt onto another unit. An item with no key row, a key row of another
    task, or a reply or key no capture holds, is listed under its reason.

    Anything listed refuses the whole rebuild (refuses): no item is returned. With `drop_unmatched`, an explicit act,
    the items gone or ambiguous are left out and the rest returned; any other reason still refuses."""
    groups: dict[tuple, list[dict]] = {}
    for entry in captured:
        k = entry["key"]
        extra = json.dumps({x: v for x, v in k.items() if x not in ("batch", "run", "position", "sub")}, sort_keys=True)
        groups.setdefault((entry["question"], k["batch"], k["run"], k["position"], extra), []).append(entry)
    by_id = {row["id"]: row for row in rows}
    out: list[dict] = []
    missing: dict[str, list] = {reason: [] for reason in (*HARD, *UNMATCHED)}
    for item in items:
        row = by_id.get(item["id"])
        if row is None:
            missing["no key row"].append(item["id"])
            continue
        if row["task"] != item["task"]:
            missing["another task"].append(item["id"])
            continue
        batch, run, position, sub = row["key"]
        extra = json.dumps(row.get("extra", {}), sort_keys=True)
        reply = groups.get((item["task"], batch, run, position, extra))
        if not reply:
            missing["not captured"].append(item["id"])
            continue
        if item["task"] not in SHIFTING:
            reply = [e for e in reply if e["key"]["sub"] == sub]  # a key no view shifts: the unit must be there
            if not reply:
                missing["not captured"].append(item["id"])
                continue
        unit = judged_unit(item["task"], item["request"]["user"])
        same = [e for e in reply if judged_unit(item["task"], e["request"]["user"]) == unit]
        if not same or unit is None:
            missing["gone"].append(item["id"])
        elif len(same) > 1:
            missing["ambiguous"].append(item["id"])
        else:
            out.append({**item, "request": same[0]["request"]})
    missing = {reason: ids for reason, ids in missing.items() if ids}
    return ([] if refuses(missing, drop_unmatched) else out), missing


def refuses(missing: dict[str, list], drop_unmatched: bool = False) -> bool:
    """Whether what reassemble listed refuses the rebuild: any reason at all, or, with `drop_unmatched`, any reason
    but gone and ambiguous."""
    return any(reason in HARD for reason in missing) or (bool(missing) and not drop_unmatched)
