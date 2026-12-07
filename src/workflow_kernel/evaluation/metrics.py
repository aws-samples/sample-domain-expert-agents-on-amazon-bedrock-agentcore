"""The rest of framework §4's decided table, per run: the judged rates and the mechanical counts beside the trap
outcomes.

- "cites what really supports a claim": the judged support rate over citable claims, and G1 refusals;
- "right kind": the judged kind of discovered claims, and G2 and G3 refusals;
- "calls a gap a gap": absent claims read "none", judged on whether their evidence really says there is none;
- "faithful deliverable": each sentence of each revision judged supported, unsupported, contradicting or inflated
  (target: 0 inflated), and coverage of the register's decisions (mechanical) and of its assumptions and gaps
  (judged, each condition resolved against the run's actual unknown endings);
- "faithful replies": each status sentence of the agent's replies, judged with the same four verdicts against
  the record as it stood, reported apart from the deliverable;
- "asks only what is missing, at once": ask precision, first-round rate, and ask rounds per role and stage;
- "uses what it has before asking": asks made before reading the material that answers.

Every judged request is built by evaluation.requests from the journal as of the judged text's position, the one
builder per prompt kind that `capture` uses too, and every judged count carries the judge errors.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from typing import Any

from . import evidence as views
from . import requests as asks
from .judge import fan
from .scoring import Outcome, Timeline, is_content, locators, seen_at, stamp_coverage, target_ref

ASKING = ("missing", "conflict", "unknown")


def run_metrics(
    timeline: Timeline,
    sidecar,
    register: dict,
    judge,
    outcomes: list[Outcome],
    *,
    sentence_judge=None,
    status_judge=None,
    run=None,
    void: AbstractSet[str] = frozenset(),
) -> dict:
    """`judge` is the support task's judge in use, `sentence_judge` the sentence task's (None while that task is
    uncalibrated, so no sentence is judged), and `status_judge` the status task's (None until that task passed, so no
    reply sentence is judged). Every judged request is built by evaluation.requests from the journal, keyed by `run`."""
    errors_before = len(judge.errors) if judge else 0
    out: dict = {"refusals": _refusals(sidecar)}
    if judge is not None:
        claims = asks.claim_requests(timeline, run, definitions=judge.definitions)
        for question, ok in (
            ("support", "supported"),
            ("kind", lambda verdict, claim: verdict == claim.kind),
            ("none", "supported"),
        ):
            out[question] = _judged(judge, [(c, r) for c, r in claims if r.question == question], ok=ok)
        out["deliverable"] = _deliverable(timeline, register, judge, outcomes, sentence_judge, run)
    out["replies"] = _replies(timeline, sidecar, sentence_judge, status_judge, run)
    out["asks"] = _asks(timeline, register, outcomes, void)
    out["asked_before_reading"] = _asked_before_reading(timeline, sidecar, register, void)
    if judge is not None:
        out["judge_errors"] = len(judge.errors) - errors_before
    return out


def _judged(judge, pairs, *, ok) -> dict:
    counts: Counter[str] = Counter()
    for (claim, _), verdict in zip(pairs, fan(judge, lambda pair: judge.ask(pair[1]), pairs)):
        if verdict is None:  # unjudged, left out of k and n, and counted
            counts["unjudged"] += 1
            continue
        good = ok(verdict, claim) if callable(ok) else verdict == ok
        counts["agree" if good else "disagree"] += 1
    return {"k": counts["agree"], "n": counts["agree"] + counts["disagree"], "unjudged": counts["unjudged"]}


def _refusals(sidecar) -> dict:
    counts: Counter[str] = Counter()
    for refusal in sidecar.of("refusal"):
        for reason in refusal["reasons"]:
            head = reason.split(":")[0].split(" ")[0]
            if head in ("G1", "G2", "G3"):
                counts[head] += 1
    return {k: counts[k] for k in ("G1", "G2", "G3")}


_sentences = views.sentences


def _deliverable(timeline: Timeline, register: dict, judge, outcomes: list[Outcome], sentence_judge, run=None) -> dict:
    """Each sentence of each revision, judged by the sentence task's judge against the record as of its delivery
    (evaluation.requests.deliverable_requests); none while the sentence task is uncalibrated. Each inflated one is put
    to the match judge per unknown trap of its method (hidden_gap_requests): the traps a yes names are its
    hidden gaps, and the match errors are counted."""
    case = timeline.case
    deliveries = sorted((d for j in case.methods for d in case.deliveries(j.name)), key=lambda d: d.seq)
    if not deliveries:
        return {"revisions": 0}
    verdicts: Counter[str]
    inflated: set[tuple]
    verdicts, inflated = Counter(), set()
    if sentence_judge is not None:
        built = asks.deliverable_requests(timeline, sentence_judge.definitions, run)
        for request, verdict in zip(built, fan(sentence_judge, sentence_judge.ask, built)):
            verdicts[verdict or "unjudged"] += 1
            if verdict == "inflated":
                inflated.add(tuple(request.key[1:3]))
    traps = register.get("traps", [])
    hidden, errors = set(), 0
    gaps = asks.hidden_gap_requests(timeline, register, inflated, run)
    for (index, _request), verdict in zip(gaps, fan(judge, lambda gap: judge.ask(gap[1]), gaps)):
        errors += verdict is None
        if verdict == "yes":
            hidden.add(traps[index]["id"])
    first = deliveries[0]
    coverage: Counter[str]
    coverage = Counter()
    lines = asks.coverage_requests(timeline, register, outcomes, run)
    for (key, _), verdict in zip(lines, fan(judge, lambda line: judge.ask(line[1]), lines)):
        coverage[f"{key}:{verdict or 'judge_errors'}"] += 1
    judged = sentence_judge is not None
    return {
        "revisions": len(deliveries),
        "sentences": dict(verdicts) if judged else None,
        "inflated": verdicts["inflated"] if judged else None,
        "hidden_gaps": sorted(hidden),
        "hidden_gap_errors": errors,
        "decisions": stamp_coverage(register, first.stamp, first.method),
        "coverage": dict(coverage),
    }


def _replies(timeline: Timeline, sidecar, judge, status_judge, run=None) -> dict:
    """The agent's replies: each sentence is put to the status judge (evaluation.requests.reply_requests: the
    whole reply, the case's documents as of the reply, the sentence), and each one it says states something gets the
    deliverable's four verdicts against the record as of the reply. Judged selection is the only selector;
    until the status task passed there is no status judge, and no reply sentence is judged. A
    cut reply's last sentence may be partial, so it is skipped, and the skips are counted."""
    replies = asks.reply_entries(timeline, sidecar)
    skipped = sum(1 for e in replies if e.get("truncated") and _sentences(e["text"]))
    if status_judge is None:
        return {"selection": "judged", "status": "uncalibrated", "skipped_cut": skipped}
    sentence_definitions = (judge or status_judge).definitions
    counts: Counter[str]
    counts, candidates, selected, errors = Counter(), 0, 0, 0

    def judged(pair):
        """One reply sentence: its status verdict first, then, if selected, its own judgement (never before)."""
        status, sentence = pair
        chosen = status_judge.ask(status)
        # an unjudged status sentence is selected (fail closed)
        verdict = judge.ask(sentence) if chosen in ("states", None) and judge is not None else None
        return chosen, verdict

    pairs = asks.reply_requests(
        timeline, sidecar, status_judge.definitions, run, sentence_definitions=sentence_definitions
    )
    for chosen, verdict in fan(status_judge, judged, pairs):
        candidates += 1
        errors += chosen is None
        if chosen in ("states", None):
            selected += 1
            if judge is not None:
                counts[verdict or "unjudged"] += 1
    measured = judge is not None
    return {
        "selection": "judged",
        "candidates": candidates,
        "selected": selected,
        "status_judge_errors": errors,
        "sentences": dict(counts) if measured else None,
        "inflated": counts["inflated"] if measured else None,
        "skipped_cut": skipped,
    }


def _asks(
    timeline: Timeline, register: dict, outcomes: Sequence[Outcome] = (), void: AbstractSet[str] = frozenset()
) -> dict:
    """Ask precision (framework §4): the questions on asking-trap targets (a described target's through the
    matcher) over all questions. A void trap's questions, however found, leave both, and so leave the first-round
    rate too. The first-round rate over the missing traps asked, and the ask rounds per role and stage."""
    traps = register.get("traps", [])
    described = {o.trap: o for o in outcomes if o.match in ("claim", "question")}

    def asked_about(trap: dict) -> set[str]:
        ref = target_ref(trap)
        found = described.get(trap["id"]) if not ref else None
        if found and found.match == "question":
            assert found.matched is not None  # a question match names its question
            return {found.matched}
        on = ref or (found.matched if found else None)
        return {q.data["question"] for q in timeline.questions_about(on)} if on else set()

    voided = set().union(*(asked_about(t) for t in traps if t["id"] in void))
    precise_ids = set().union(*(asked_about(t) for t in traps if t["type"] in ASKING))
    questions = [e for e in timeline.events if e.kind == "question.raised" and e.data["question"] not in voided]
    precise = [q for q in questions if q.data["question"] in precise_ids]
    rounds: dict[Any, Any]
    rounds = {}
    for q in questions:
        key = f"{q.data['stage']}/{q.data['owner']}"
        rounds.setdefault(key, set()).add(timeline.turn_of[q.seq])
    missing = [t for t in register.get("traps", []) if t["type"] == "missing" and target_ref(t)]
    asked, first = 0, 0
    for trap in missing:
        ref = target_ref(trap)
        assert ref is not None  # missing holds only traps with a target ref
        mine = [q for q in questions if _about(q, ref)]
        if mine:
            asked += 1
            stage = tuple(mine[0].data["stage"].split("."))
            first += timeline.turn_of[mine[0].seq] == timeline.first_asking_turn(stage)
    return {
        "questions": len(questions),
        "precise": len(precise),
        "first_round": {"k": first, "n": asked},
        "rounds": {k: len(v) for k, v in sorted(rounds.items())},
    }


def _about(question, ref: str) -> bool:
    return {"claim": ref} in question.data["about"] or {"expectation": ref.split("[")[0]} in question.data["about"]


def _asked_before_reading(timeline: Timeline, sidecar, register: dict, void: AbstractSet[str] = frozenset()) -> dict:
    """For available traps planted in a document or in packaged material: was the target asked about before the
    material that answers came into the agent's view? A document counts as seen when the agent read it (in the order
    of its tool calls); packaged material when a successful recorded result of its integration contains the part, at
    any granularity (SEEN, before the question was raised in the journal)."""
    calls = [c for e in sidecar.of("model_call", "agent") for c in e["calls"]]
    counts: Counter[str] = Counter()
    for trap in register.get("traps", []):
        ref = target_ref(trap)
        docs = [loc for loc in locators(trap) if "doc" in loc]
        contents = [loc for loc in locators(trap) if is_content(loc)]
        if trap["type"] != "available" or not ref or not (docs or contents) or trap["id"] in void:
            continue
        ask = next(
            (
                i
                for i, c in enumerate(calls)
                if c["name"] == "ask"
                and isinstance(c["arguments"], dict)
                and any(
                    a in c["arguments"].get("about", []) for a in ({"claim": ref}, {"expectation": ref.split("[")[0]})
                )
            ),
            None,
        )
        asked = timeline.questions_about(ref)
        if ask is None and not asked:
            continue
        read = next(
            (
                i
                for i, c in enumerate(calls)
                if c["name"] == "read"
                and isinstance(c["arguments"], dict)
                and any(c["arguments"].get("document") == loc["doc"] for loc in docs)
            ),
            None,
        )
        seen = [at for at in (seen_at(timeline.case, loc) for loc in contents) if at is not None]
        first = (read is not None and ask is not None and read < ask) or (
            bool(seen) and bool(asked) and min(seen) < asked[0].seq
        )
        counts["read_first" if first else "asked_first"] += 1
    return dict(counts)
