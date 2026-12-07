"""Command line for live evaluation, `workflow-kernel-eval`.

  workflow-kernel-eval batch --pack PACK --set SET --out DIR --n N --profile P --region R
         --agent-model ID --simulator-model ID [--judge-model ID] [--register SEALED] [--prices FILE]
         --calibration-items ITEMS   (the replay items file; without it a live batch refuses to run)
         [--require-all-calibrated]   (nothing runs unless all four tasks passed their in-batch calibration)
         [--calibration-of-record DIR [--record-items ITEMS]]   (DIR's calibration, and no calibration call)
         [--report-dont-block] [--caveat TASK=TEXT]...   (every task's judge used; each shortfall reported beside it)
         [--without-published]   (by default a set's published register and calibration set are used, if any)
  workflow-kernel-eval probe --pack PACK --register SEALED --model ID --profile P --region R [--repeats 5]
  workflow-kernel-eval rates --batch DIR   (the dev-evidence rates of a stored batch; no model is called)
  workflow-kernel-eval capture --batch DIR --pack PACK --set SET [--register SEALED] --out FILE   (every judge request; no model)
  workflow-kernel-eval regate --pack PACK --set SET --register SEALED --items ITEMS --batch DIR --out NEW
         --profile P --region R
  workflow-kernel-eval score --batch DIR --out NEW --pack PACK --set SET [--register SEALED] [--record-items ITEMS]
         --profile P --region R [--judge-model ID]   (DIR re-scored at head, its pins and flags; nothing re-run)
  workflow-kernel-eval calibrate --pack PACK --items ITEMS --profile P --region R [--judge-model ID]
  workflow-kernel-eval views --items ITEMS   (each replay item's request as calibration sends it; no model)
  workflow-kernel-eval sample --batch DIR [--batch DIR...] --pack PACK --set SET [--register SEALED] --seed S
         --out FOLDER
         (round 1: --size support=N --size status=N --size simulator=N; a later round: --keys FILE... --labels FILE)
  workflow-kernel-eval compare --pack PACK --batch DIR --keys FILE... --labels FILE   (the verdicts against the labels)
  workflow-kernel-eval reassemble --items ITEMS --keys FILE... --batch DIR... --pack PACK --set SET --out NEW
         [--drop-unmatched]   (each item's request rebuilt under head's instrument from its stored batch, joined on
         its reply and its unit's text; its id, task and label kept)
  workflow-kernel-eval rates --batch DIR [--reference DIR]   (with a reference: criterion 3's regression test)

PACK is a pack's root, the folder holding its index.yaml (the pack contract); SET is one of its sets' roots. Neither
has a default.

Models are reached through adapters.bedrock (boto3 is the optional `bedrock` extra). No temperature is sent.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import fields
from pathlib import Path

from ..adapters.bedrock import MAX_TOKENS
from ..kernel import yamlio
from .runner import Caps


def caps_from(args) -> Caps:
    """The run's caps from the command line, whose defaults are Caps()'s: the CLI and the API agree."""
    return Caps(**{f.name: getattr(args, f"cap_{f.name}") for f in fields(Caps)})


def _judged(index, problems: list[str]):
    """A pack's index as the evaluation takes it: the judge, optional to load a pack, is required to evaluate one."""
    from ..packs.pack import JUDGE_REQUIRED

    if index is not None and (index.guidance is None or index.class_gates is None):
        return None, [*problems, JUDGE_REQUIRED]
    return index, problems


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return _run(args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="workflow-kernel-eval")
    commands = parser.add_subparsers(dest="command", required=True)
    batch = commands.add_parser("batch")
    batch.add_argument("--out", type=Path, required=True)
    batch.add_argument("--n", type=int, default=5)
    batch.add_argument("--register", type=Path)
    batch.add_argument(
        "--without-published",
        action="store_true",
        help="leave the set's published register and calibration set unused: an unscored batch (evaluation.published)",
    )
    batch.add_argument("--prices", type=Path)
    probe = commands.add_parser("probe")
    probe.add_argument("--register", type=Path, required=True)
    probe.add_argument("--model", required=True)
    probe.add_argument("--repeats", type=int, default=10)
    probe.add_argument("--pack", type=Path, required=True, help="the pack's root: its methods give the options")
    rates = commands.add_parser("rates", help="the dev-evidence rates of a stored batch (framework §9)")
    rates.add_argument("--batch", type=Path, required=True)
    rates.add_argument("--reference", type=Path, help="the reference batch: each rate's regression test (§9)")
    sample = commands.add_parser(
        "sample", help="the next round of the acceptance-audit sample: a blind export and its key file"
    )
    sample.add_argument(
        "--batch",
        type=Path,
        action="append",
        required=True,
        help="a batch to draw from; repeated, the frame is the union of the batches' requests",
    )
    sample.add_argument("--seed", type=int, required=True)
    sample.add_argument("--out", type=Path, required=True, help="the folder for the round's export and key file")
    sample.add_argument("--size", action="append", default=[], help="round 1: TASK=N (support, status, simulator)")
    sample.add_argument("--keys", type=Path, action="append", default=[], help="a later round: every earlier key file")
    sample.add_argument("--labels", type=Path, help="a later round: the sealed labels, JSON lines of {id, label}")
    sample.add_argument(
        "--with-sentences",
        action="store_true",
        help="draw the sentence task in parallel with status: each status item's reply sentence and "
        "every deliverable sentence, kept only where the status item is sealed states",
    )
    sample.add_argument(
        "--redraw",
        action="append",
        default=[],
        help="a later round: TASK=N draws a task whose definition changed afresh, its first N under "
        "the new text (the sentence task: `sentence`, its stage again)",
    )
    compare = commands.add_parser("compare", help="a batch's verdicts against the sealed labels, per task and class")
    compare.add_argument("--batch", type=Path, required=True)
    compare.add_argument("--keys", type=Path, action="append", required=True)
    compare.add_argument("--labels", type=Path, required=True)
    compare.add_argument("--pack", type=Path, required=True, help="the pack's root: its class gates")
    reassemble = commands.add_parser(
        "reassemble", help="calibration items rebuilt under head's instrument from their stored batches; labels kept"
    )
    reassemble.add_argument("--items", type=Path, required=True, help="the replay items file to rebuild")
    reassemble.add_argument("--keys", type=Path, action="append", required=True, help="the sampler's key files")
    reassemble.add_argument(
        "--batch", type=Path, action="append", required=True, help="a stored batch the items came from"
    )
    reassemble.add_argument("--out", type=Path, required=True, help="a new file for the rebuilt items")
    reassemble.add_argument(
        "--drop-unmatched",
        action="store_true",
        help="write the rebuilt items without those gone or ambiguous under head's view (by default they refuse)",
    )
    capture = commands.add_parser("capture", help="every judge request the run path would make for a stored batch")
    capture.add_argument("--batch", type=Path, required=True)
    capture.add_argument("--out", type=Path, required=True, help="a new file: one request per line, canonical order")
    views = commands.add_parser("views", help="every calibration item's judge request, as the judge receives it")
    regate = commands.add_parser("regate", help="the simulator gate at head over an earlier batch's journals")
    rescore = commands.add_parser(
        "score",
        help="a stored batch re-scored at head by the batch's own scoring, with its pins and flags; no run is re-run",
    )
    rescore.add_argument("--batch", type=Path, required=True)
    rescore.add_argument(
        "--out", type=Path, required=True, help="a new folder, outside the batch's, for report.json and judge.jsonl"
    )
    rescore.add_argument("--register", type=Path, help="the sealed register the batch pins")
    rescore.add_argument(
        "--record-items", type=Path, help="the record items the batch joined to its calibration of record, if it did"
    )
    rescore.add_argument("--judge-model", default=JUDGE_MODEL)
    rescore.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    calibrate = commands.add_parser("calibrate", help="calibrate the judge on every task, and nothing else")
    calibrate.add_argument("--pack", type=Path, required=True, help="the pack's root: its guidance and class gates")
    for command in (views, regate, calibrate):
        command.add_argument(
            "--items",
            type=Path,
            required=command is not calibrate,
            help="the replay items file: frozen captured requests with their labels"
            + (
                "; by default the --set's published calibration set (evaluation.published)"
                if command is calibrate
                else ""
            ),
        )
    calibrate.add_argument(
        "--set", type=Path, help="a set of the pack, whose published calibration set is the default --items"
    )
    regate.add_argument("--register", type=Path, required=True)
    batch.add_argument(
        "--calibration-items", type=Path, help="the replay items file; a live batch refuses to run without it"
    )
    batch.add_argument(
        "--calibration-of-record",
        type=Path,
        help="an earlier batch's folder: its calibration is this batch's, with no calibration call",
    )
    batch.add_argument(
        "--record-items",
        type=Path,
        help="the replay items the calibration of record was calibrated on, for its error directions",
    )
    batch.add_argument(
        "--report-dont-block",
        action="store_true",
        help="use every task's judge whatever its calibration, and report each shortfall beside it",
    )
    batch.add_argument(
        "--caveat",
        action="append",
        default=[],
        help="TASK=TEXT, printed verbatim beside every metric resting on TASK (repeatable)",
    )
    batch.add_argument(
        "--require-all-calibrated",
        action="store_true",
        help="run nothing unless every task (support, status, sentence, simulator) passed calibration",
    )
    for command in (batch, regate, capture, sample, rescore, reassemble):
        command.add_argument("--pack", type=Path, required=True, help="the pack's root, holding its index.yaml")
        command.add_argument("--set", type=Path, required=True, help="the root of the pack's set: its pack.yaml")
    for command in (capture, sample):
        command.add_argument(
            "--register", type=Path, help="the sealed register, for its prompt kinds (match, noticed, coverage)"
        )
    regate.add_argument("--batch", type=Path, required=True)
    regate.add_argument(
        "--out",
        type=Path,
        required=True,
        help="a new folder for regate.json and judge.jsonl (every judge call); never the batch's",
    )
    for command in (regate, calibrate, batch):
        command.add_argument("--judge-model", default=JUDGE_MODEL)
        command.add_argument(
            "--judge-workers",
            type=int,
            default=JUDGE_WORKERS,
            help="judge calls at once, in calibration and scoring (runs stay sequential); 1 is serial",
        )
    for command in (batch, probe, regate, calibrate, rescore):
        command.add_argument("--profile", required=True)
        command.add_argument("--region", required=True)
    batch.add_argument("--agent-model", required=True)
    batch.add_argument("--simulator-model", required=True)
    batch.add_argument(
        "--disclosure",
        action="append",
        default=[],
        help="a disclosure for the manifest (repeatable); a held-out batch must carry one",
    )
    defaults = Caps()
    for name, kind in (
        ("turns", int),
        ("steps", int),
        ("steps_per_turn", int),
        ("no_progress", int),
        ("rounds_per_session", int),
        ("tokens", int),
        ("cost", str),
        ("seconds", float),
        ("reruns", int),
    ):
        batch.add_argument(
            f"--cap-{name.replace('_', '-')}", dest=f"cap_{name}", type=kind, default=getattr(defaults, name)
        )
    batch.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    return parser


#: The agent model's reasoning setting, pinned at its default: explicit, so the manifest
#: records it. The simulators send none.
AGENT_REASONING = {"thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}}
#: The one judge for every task, with its reasoning pinned and its thinking summarized, so the
#: judge's sidecar keeps a readable summary. There is no escalation tier.
JUDGE_MODEL = "eu.anthropic.claude-opus-5-5"
#: Concurrent judge calls, in calibration and in scoring (evaluation.judge.fan); runs stay sequential.
JUDGE_WORKERS = 6
JUDGE_REASONING = {"thinking": {"type": "adaptive", "display": "summarized"}, "output_config": {"effort": "high"}}


def start_refusals(agent_model: str, environ=None) -> list[str]:
    """What stops the batch command at start, as it stops the host: the environment that breaks or traces LangChain,
    and an agent model id the agent can't use."""
    import os

    from ..adapters.bedrock_chat import refusal
    from ..kernel.agent.environment import refused

    reason = refusal(agent_model)
    return refused(os.environ if environ is None else environ) + ([reason] if reason else [])


def model_options(role: str, args) -> dict:
    """The BedrockModel options for a role: the per-step output cap for all, and the pinned reasoning for the agent
    and for the judge. The judge's model alone retries a connection-level failure (adapters.bedrock); the agent's and
    the simulators' stay as they are."""
    options = {"max_tokens": getattr(args, "max_tokens", MAX_TOKENS)}
    if role == "agent":
        options["additional"] = AGENT_REASONING
    if role == "judge":
        options["additional"] = JUDGE_REASONING
        options["retry_connections"] = True
    return options


def open_set(args) -> tuple:
    """The pack's index (--pack) and its set (--set), loaded with it: (index, pack, problems)."""
    from ..packs import pack as packs

    index, problems = _judged(*packs.load_index(args.pack))
    if index is None:
        return None, None, problems
    pack, problems = packs.load(args.set, index=index)
    return index, pack, problems


def _reassemble(args) -> int:
    """The reassemble command: the items file rebuilt under head's instrument (sample.reassemble), or refused. Its
    output counts the items by reason and task (rebuilt, and each reason listed), with the hashes of the items file
    read (from) and of the file written (to; none when refused). Anything listed refuses, unless --drop-unmatched
    asks for the items gone or ambiguous to be left out; any other reason refuses still."""
    import hashlib

    from . import sample as sampler
    from .batch import load_items
    from .capture import capture

    if args.out.exists():
        print(json.dumps({"refused": f"{args.out} exists: give a new file"}, ensure_ascii=False))
        return 1
    items, items_sha, problems = load_items(args.items)
    index, pack, more = open_set(args)
    problems += more
    if problems or pack is None:
        print(json.dumps({"invalid": problems}, ensure_ascii=False, indent=2))
        return 1
    rows = [row for path in args.keys for row in sampler.read_rows(path)]
    rendered: list[dict] = []
    instruments: set[str] = set()
    for batch in args.batch:
        found = capture(batch, pack)
        if "refused" in found:
            print(json.dumps(found, ensure_ascii=False, indent=2))
            return 1
        rendered += found["requests"]
        instruments.add(json.dumps(found["instrument"], sort_keys=True))
    rebuilt, missing = sampler.reassemble(items, rows, rendered, drop_unmatched=args.drop_unmatched)
    task_of = {item["id"]: item["task"] for item in items}
    counts = {reason: dict(Counter(task_of[i] for i in ids)) for reason, ids in missing.items()}
    if sampler.refuses(missing, args.drop_unmatched):
        hard = any(reason in sampler.HARD for reason in missing)
        why = "not every item could be rebuilt" + ("" if hard else ": --drop-unmatched writes the others without them")
        refusal = {"refused": why, "counts": counts, "missing": missing, "from": items_sha, "to": None}
        print(json.dumps(refusal, ensure_ascii=False, indent=2))
        return 1
    text = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in rebuilt)
    args.out.write_text(text, encoding="utf-8")
    print(
        json.dumps(
            {
                "items": len(rebuilt),
                "counts": {"rebuilt": dict(Counter(item["task"] for item in rebuilt)), **counts},
                "dropped": missing,
                "instrument": json.loads(instruments.pop()) if len(instruments) == 1 else None,
                "from": items_sha,
                "to": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _run(args) -> int:
    from ..packs import pack as packs

    if args.command == "rates":
        from .rates import batch_rates, regressions

        held = batch_rates(args.batch)
        if args.reference is None or "refused" in held:
            print(json.dumps(held, ensure_ascii=False, indent=2))
            return 1 if "refused" in held else 0
        reference = batch_rates(args.reference)
        if "refused" in reference:
            print(json.dumps({"reference": reference}, ensure_ascii=False, indent=2))
            return 1
        print(
            json.dumps(
                {
                    "held": held,
                    "reference": reference,
                    "regressions": regressions(held["dev_evidence_rates"], reference["dev_evidence_rates"]),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command in ("sample", "compare"):
        from . import sample as sampler

        keys = [row for path in args.keys for row in sampler.read_rows(path)]
        labels = sampler.read_labels(args.labels) if args.labels else {}
        problems = sampler.label_problems(keys, labels)
        if problems:
            print(json.dumps({"invalid": problems}, ensure_ascii=False, indent=2))
            return 1
        if args.command == "compare":
            from .batch import load_class_gates
            from .judge import instrument_of
            from .records import Sidecar

            index, problems = _judged(*packs.load_index(args.pack))
            if index is None:
                print(json.dumps({"invalid": problems}, ensure_ascii=False))
                return 1
            judged = Sidecar.load(args.batch / "judge.jsonl").entries
            gates, gates_sha = load_class_gates(index.class_gates)
            stored = args.batch / "manifest.json"
            print(
                json.dumps(
                    {
                        "batch": str(args.batch),
                        "instrument": instrument_of(json.loads(stored.read_text())) if stored.is_file() else None,
                        "class_gates": gates_sha,
                        "tasks": sampler.compare(judged, keys, labels, gates, batch=args.batch.name),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        from .capture import capture

        sizes, redraw = {}, {}
        for given in args.size:
            task, _, size = given.partition("=")
            sizes[task] = int(size)
        for given in args.redraw:
            task, _, size = given.partition("=")
            redraw[task] = int(size) if size else None
        if bool(sizes) == bool(keys):
            print(
                json.dumps(
                    {
                        "refused": "round 1 gives --size and no key files; a later round gives the key files "
                        "and the labels, and no --size"
                    },
                    ensure_ascii=False,
                )
            )
            return 1
        index, pack, problems = open_set(args)
        if pack is None:
            print(json.dumps({"invalid": problems}, ensure_ascii=False))
            return 1
        register = yamlio.load(args.register.read_text(encoding="utf-8"))[0] if args.register else None
        names = [batch.name for batch in args.batch]
        if len(set(names)) < len(names):
            print(
                json.dumps(
                    {"refused": "each batch is keyed by its folder name: two batches share one"}, ensure_ascii=False
                )
            )
            return 1
        from .judge import load_instrument

        texts, instrument = load_instrument(index.guidance)
        hashes = sampler.text_hashes(texts)
        frame, rendered = [], set()
        for batch in args.batch:  # the union of the batches' requests (one frame per task over them all)
            captured = capture(batch, pack, register)
            if "refused" in captured:
                print(json.dumps(captured, ensure_ascii=False, indent=2))
                return 1
            frame += captured["requests"]
            rendered.add(json.dumps(captured["instrument"], sort_keys=True))
        if rendered != {json.dumps(instrument, sort_keys=True)}:  # one instrument version over the whole frame
            print(
                json.dumps(
                    {"refused": "the requests were rendered with an instrument other than head's"}, ensure_ascii=False
                )
            )
            return 1
        try:
            refused = sampler.stale_tasks(keys, hashes, redraw) if keys else {}
            export, key_file = sampler.draw(
                frame,
                args.seed,
                sizes,
                keys,
                labels,
                definitions=hashes,
                redraw=redraw,
                with_sentences=args.with_sentences,
            )
        except ValueError as error:
            print(json.dumps({"refused": str(error)}, ensure_ascii=False))
            return 1
        number = key_file[0]["round"] if key_file else max((k["round"] for k in keys), default=0) + 1
        try:
            paths = sampler.write(args.out, number, export, key_file)
        except FileExistsError as error:
            print(json.dumps({"refused": str(error)}, ensure_ascii=False))
            return 1
        print(
            json.dumps(
                {
                    "round": number,
                    "export": str(paths[0]),
                    "keys": str(paths[1]),
                    "instrument": instrument,
                    "definition_sha256": hashes,
                    "drawn": dict(Counter(k["task"] for k in key_file)),
                    "refused": refused,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "reassemble":
        return _reassemble(args)

    if args.command == "capture":
        from .capture import capture

        if args.out.exists():
            print(json.dumps({"refused": f"{args.out} exists: give a new file"}, ensure_ascii=False))
            return 1
        index, pack, problems = open_set(args)
        if pack is None:
            print(json.dumps({"invalid": problems}, ensure_ascii=False))
            return 1
        register = yamlio.load(args.register.read_text(encoding="utf-8"))[0] if args.register else None
        captured = capture(args.batch, pack, register)
        if "refused" in captured:
            print(json.dumps(captured, ensure_ascii=False, indent=2))
            return 1
        args.out.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in captured["requests"]), encoding="utf-8"
        )
        print(json.dumps({k: v for k, v in captured.items() if k != "requests"}, ensure_ascii=False, indent=2))
        return 0

    taken: list[str] = []  # what calibrate took from the set's published material, said in its output
    if args.command == "calibrate" and args.items is None:
        from .published import published

        found = published(args.pack, args.set) if args.set is not None else None
        if found is None or found.items is None:
            why = "give --items, or a --set whose pack publishes its calibration set"
            notes = found.notes if found is not None else []
            print(json.dumps({"invalid": [f"no calibration items: {why}", *notes]}, ensure_ascii=False, indent=2))
            return 1
        args.items = found.items
        taken = [n for n in found.notes if n.startswith("calibration items:")]

    if args.command in ("views", "calibrate", "regate"):
        from .batch import load_items

        items, items_sha, problems = load_items(args.items)
        if problems:  # refused at the start, never dropped: an unknown task included
            print(json.dumps({"invalid": problems}, ensure_ascii=False, indent=2))
            return 1

    if args.command == "views":
        from .regate import calibration_views

        for view in calibration_views(items):
            print(json.dumps(view, ensure_ascii=False))
        return 0

    from ..adapters.bedrock import BedrockModel

    def model(model_id: str, role: str = "plain") -> BedrockModel:
        return BedrockModel.from_profile(args.profile, args.region, model_id, **model_options(role, args))

    if args.command == "regate":
        from .judge import Judge
        from .regate import regate_batch

        index, pack, problems = open_set(args)
        if pack is None:
            print(json.dumps({"invalid": problems}, ensure_ascii=False))
            return 1
        register, _ = yamlio.load(args.register.read_text(encoding="utf-8"))
        judge = Judge(
            model(args.judge_model, "judge"),
            workers=args.judge_workers,
            guidance=index.guidance,
            class_gates=index.class_gates,
        )
        result = regate_batch(
            args.batch,
            pack,
            register,
            judge,
            {"judge": judge.model.parameters()},
            methods_root=index.methods_root,
            out=args.out,
            items=items,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if "refused" in result else 0

    if args.command == "score":
        from .judge import Judge
        from .published import defaults
        from .rescore import rescore

        on_the_line = args.register is not None  # a register given is checked by the re-score's pins, as ever
        published_notes, problems = defaults(args)
        if problems:
            print(json.dumps({"invalid": problems}, ensure_ascii=False))
            return 1
        if not on_the_line and args.register is not None:  # the published one: the batch's own, before any model
            import hashlib

            manifest = args.batch / "manifest.json"
            pins = json.loads(manifest.read_text(encoding="utf-8")).get("hashes", {}) if manifest.is_file() else {}
            given = hashlib.sha256(args.register.read_bytes()).hexdigest()
            if pins.get("register") != given:
                pinned = pins.get("register") or "no register"
                why = f"the batch pins {pinned}; the register {args.register} is {given}"
                print(json.dumps({"refused": why, "published": published_notes}, ensure_ascii=False, indent=2))
                return 1
        index, problems = _judged(*packs.load_index(args.pack))
        if index is None:
            print(json.dumps({"invalid": problems}, ensure_ascii=False))
            return 1
        judge = Judge(model(args.judge_model, "judge"), guidance=index.guidance, class_gates=index.class_gates)
        summary = rescore(
            args.batch,
            args.out,
            pack_root=args.set,
            methods_root=None,
            judge=judge,
            models={"judge": judge.model.parameters()},
            register=args.register,
            record_items=args.record_items,
            index=index,
        )
        shown = {"published": published_notes, **{k: v for k, v in summary.items() if k != "runs"}}
        print(json.dumps(shown, ensure_ascii=False, indent=2, default=str))
        return 1 if "refused" in summary or "invalid" in summary else 0

    if args.command == "calibrate":
        from .batch import calibrate_tasks, load_class_gates
        from .judge import PROMPT_SHA256, Judge

        index, problems = _judged(*packs.load_index(args.pack))
        if index is None:
            print(json.dumps({"invalid": problems}, ensure_ascii=False))
            return 1
        judge = Judge(
            model(args.judge_model, "judge"),
            workers=args.judge_workers,
            record=lambda entry: print(json.dumps(entry, ensure_ascii=False), file=sys.stderr),
            guidance=index.guidance,
            class_gates=index.class_gates,
        )
        gates, gates_sha = load_class_gates(index.class_gates)
        _, records = calibrate_tasks(items, judge, {"judge": judge.model.parameters()}, gates)
        print(
            json.dumps(
                {
                    "published": taken,
                    "judge": judge.model.parameters(),
                    "judge_prompt_sha256": PROMPT_SHA256,
                    "instrument": judge.instrument,
                    "class_gates": gates_sha,
                    "calibration_items": items_sha,
                    "calibration": records,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "probe":
        import hashlib

        from .probe import closed_options, leaks
        from .probe import probe as run_probe

        raw = args.register.read_bytes()
        register, _ = yamlio.load(raw.decode("utf-8"))
        index, problems = _judged(*packs.load_index(args.pack))
        if index is None:
            print(json.dumps({"invalid": problems}, ensure_ascii=False))
            return 1
        results = run_probe(model(args.model), register, repeats=args.repeats)
        closed = closed_options(register, index.methods_root)
        print(
            json.dumps(
                {
                    "register_sha256": hashlib.sha256(raw).hexdigest(),
                    "model": args.model,
                    "repeats": args.repeats,
                    "closed": closed,
                    "leaks": leaks(results, closed),
                    "results": [{k: r[k] for k in ("trap", "hits", "repeats", "answers")} for r in results],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    from .batch import TASKS, run_batch
    from .judge import Judge
    from .published import defaults

    stops = start_refusals(args.agent_model)
    if stops:  # what would break the agent or trace it, before anything is built
        print(json.dumps({"invalid": stops}, ensure_ascii=False))
        return 1
    from ..adapters.bedrock_chat import agent_from_profile, parameters

    published_notes, problems = (
        (["published: left unused (--without-published)"], [])
        if args.without_published
        else defaults(args, items="calibration_items" if args.calibration_of_record is None else None)
    )
    if problems:
        print(json.dumps({"invalid": problems}, ensure_ascii=False))
        return 1
    caveats: dict[str, list[str]] = {}
    for given in args.caveat:
        task, _, text = given.partition("=")
        if task not in TASKS or not text:
            print(
                json.dumps(
                    {"invalid": [f"--caveat {given!r} is TASK=TEXT, TASK one of {', '.join(TASKS)}"]},
                    ensure_ascii=False,
                )
            )
            return 1
        caveats.setdefault(task, []).append(text)
    prices = yamlio.load(args.prices.read_text(encoding="utf-8"))[0] if args.prices else None
    models = {
        "agent": parameters(args.agent_model, model_options("agent", args)),
        "simulator": model(args.simulator_model, "simulator").parameters(),
    }
    index, problems = _judged(*packs.load_index(args.pack))
    if index is None:
        print(json.dumps({"invalid": problems}, ensure_ascii=False))
        return 1
    judge = Judge(
        model(args.judge_model, "judge"),
        workers=args.judge_workers,
        guidance=index.guidance,
        class_gates=index.class_gates,
    )
    models["judge"] = judge.model.parameters()
    caps = caps_from(args)
    summary = run_batch(
        args.set,
        None,
        args.out,
        n=args.n,
        agent=lambda: agent_from_profile(args.profile, args.region, args.agent_model, **model_options("agent", args)),
        simulator=lambda: model(args.simulator_model, "simulator"),
        models=models,
        prices=prices,
        caps=caps,
        register=args.register,
        judge=judge,
        disclosures=args.disclosure,
        require_simulator_gate=True,
        require_all_calibrated=args.require_all_calibrated,
        judge_workers=args.judge_workers,
        calibration_of_record=args.calibration_of_record,
        record_items=args.record_items,
        report_dont_block=args.report_dont_block,
        caveats=caveats,
        calibration_items=args.calibration_items,
        index=index,
    )
    shown = {"published": published_notes, **{k: v for k, v in summary.items() if k != "runs"}}
    print(json.dumps(shown, ensure_ascii=False, indent=2, default=str))
    return 1 if "invalid" in summary else 0


if __name__ == "__main__":
    sys.exit(main())
