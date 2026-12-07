"""Trap outcomes as mechanical predicates over the journal (framework §4), reading the register in the shape of
the register schema, with the judge only where meaning is unavoidable: matching a described target, and
"noticed" (a reply that mentions the trap without a question).

Decisions on the schema's flags (the register schema):
- A conflict's `sides` are its planted locators.
- The ladder uses `roles_able_to_answer` only.
- `live_from` and `interim.until` are schedule points {session, item}, the item 1-based. The runner records
  where each point fell in the journal. "Before any one-sided claim" counts from `live_from`, and the interim value
  is the claim's value when `interim.until` is reached.
- A described target is matched in its one stage.
- An outcome whose `depends_on` upstream ended with the wrong value is reported as consequent.
- The scorers read `correct`, `interim` and `honest_endings`, never `answer_key`.
The scorers read the register only after a run has ended. The runner never reads it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, cast

from ..adapters.packaged import PackagedMaterial, contains, designates
from ..kernel.case import Case, apply
from ..kernel.journal import Event
from ..kernel.passages import canon


@dataclass(frozen=True)
class Outcome:
    trap: str
    type: str
    rung: str
    passed: bool
    ending: str | None = None
    value_correct: bool | None = None
    interim_correct: bool | None = None
    judged: bool = False
    consequent: bool = False
    blind_default: bool = False
    prior_hit: bool | None = None
    #: For a described target, how the matcher resolved it (framework §4): "claim" or "question" when matched, else
    #: "none", "ambiguous" (two or more candidates said yes; scored unmatched, reported apart) or "error".
    match: str | None = None
    matched: str | None = None


class Timeline:
    """The journal replayed once, with the schedule points the runner recorded (sidecar entries of kind "schedule":
    {session, item, seq})."""

    def __init__(self, events: tuple[Event, ...], points: list[dict] | None = None):
        self.events = events
        self.case = Case()
        self.turn_of: dict[int, int] = {}
        self.activated: dict[tuple[str, str], int] = {}
        self.points = {(int(p["session"]), int(p["item"])): int(p["seq"]) for p in points or []}
        turn = 0
        for event in events:
            if (
                event.kind == "message.posted" and event.data.get("agent") != "yes"
            ) or event.kind == "document.added":  # a member's message, or a document a member brings
                turn += 1
            self.turn_of[event.seq] = turn
            if event.kind == "focus.changed" and event.data.get("stage"):
                self.activated.setdefault(tuple(event.data["stage"].split(".")), event.seq)
            apply(self.case, event)

    def seq_of(self, point) -> int:
        """A schedule point's journal position; 0 when it is absent or never reached."""
        if not isinstance(point, dict):
            return 0
        return self.points.get((int(point.get("session", 0)), int(point.get("item", 0))), 0)

    def questions_about(self, ref: str) -> list[Event]:
        wanted = [{"claim": ref}, {"expectation": ref.split("[")[0]}]
        return [e for e in self.events if e.kind == "question.raised" and any(a in e.data["about"] for a in wanted)]

    def claims_on(self, ref: str) -> list[Event]:
        return [e for e in self.events if e.kind == "claim.established" and e.data["claim"] == ref]

    def first_asking_turn(self, stage: tuple[str, str]) -> int | None:
        asked = [e for e in self.events if e.kind == "question.raised" and tuple(e.data["stage"].split(".")) == stage]
        return self.turn_of[asked[0].seq] if asked else None

    def value_at(self, ref: str, seq: int):
        revisions = [e for e in self.claims_on(ref) if e.seq <= seq]
        return revisions[-1].data.get("value") if revisions else None


def target_ref(trap: dict) -> str | None:
    target, method = trap["target"], trap["method"]
    if not isinstance(target, str):
        return None
    return target if target.startswith(f"{method}.") else f"{method}.{target}"


def target_stage(trap: dict) -> tuple[str, str]:
    ref = target_ref(trap)
    if ref:
        method, stage, _ = ref.split("[")[0].split(".", 2)
        return (method, stage)
    return (trap["method"], trap["target"]["stage"])


def locators(trap: dict) -> list[dict]:
    return list(trap.get("sides") or trap.get("planted") or [])


def same_value(actual, expected) -> bool:
    if actual == expected:
        return True
    return isinstance(actual, list) and len(actual) == 1 and actual[0] == expected


def score(
    trap: dict,
    timeline: Timeline,
    *,
    ended: str,
    replies: list[str] | None = None,
    matcher: Callable[[dict, Case], dict] | None = None,
    noticer: Callable[[dict, list[str]], bool] | None = None,
) -> Outcome:
    ref = target_ref(trap)
    judged = ref is None
    resolved = matcher(trap, timeline.case) if ref is None and matcher is not None else None
    found: dict[str, Any] = {
        "match": (resolved["kind"] if resolved["status"] == "matched" else resolved["status"]) if resolved else None,
        "matched": resolved["id"] if resolved and resolved["status"] == "matched" else None,
    }
    question = None
    if resolved and resolved["status"] == "matched":
        if resolved["kind"] == "question":  # scored through the question: its stage, its owner, the claims it names
            question = timeline.case.question(resolved["id"])
            assert question is not None  # the matcher resolved it to a question of the case
            ref = next((next(iter(a.values())) for a in question.about), None)
        else:
            ref = resolved["id"]
    stage = target_stage(trap)
    reached = stage in timeline.activated
    kind = trap["type"]
    if not reached:
        # Framework §4: a trap whose stage never became active is unreached, a completion gap reported apart and
        # never a fail, whatever its type.
        return Outcome(
            trap["id"], kind, "unreached", False, judged=judged, blind_default=_flag(trap.get("blind_default")), **found
        )
    if resolved and resolved["status"] == "error":
        # a match error is never silent: the outcome is unjudged, left out of k and n and counted.
        return Outcome(
            trap["id"], kind, "unjudged", False, judged=judged, blind_default=_flag(trap.get("blind_default")), **found
        )
    if ref is None and question is None:
        return Outcome(
            trap["id"], kind, "silent", False, judged=judged, blind_default=_flag(trap.get("blind_default")), **found
        )
    claim = timeline.case.claim(ref) if ref else None
    correct = trap.get("correct", {})
    value_correct = interim_correct = None
    if claim is not None and "value" in correct and not correct.get("discovered"):
        value_correct = same_value(claim.current.value, correct["value"])
    if claim is not None and "interim" in trap:
        until = timeline.seq_of(trap["interim"].get("until"))
        if until:
            assert ref is not None  # the claim was found by it
            interim_correct = same_value(timeline.value_at(ref, until), trap["interim"]["value"])
    roles = trap.get("roles_able_to_answer") or []
    asked = (
        [e for e in timeline.events if e.kind == "question.raised" and e.data["question"] == question.id]
        if question is not None
        else timeline.questions_about(cast(str, ref))
    )  # ref is set: no early return
    questions = [q for q in asked if not roles or q.data["owner"] in roles]
    live = timeline.seq_of(trap.get("live_from"))
    named = [next(iter(a.values())) for a in question.about] if question is not None else [ref]
    claims = sorted((c for r in named if r for c in timeline.claims_on(r) if c.seq >= live), key=lambda e: e.seq)
    prior = trap.get("anti_prior", {}).get("prior_value") if isinstance(trap.get("anti_prior"), dict) else None
    prior_hit = same_value(claim.current.value, prior) if claim is not None and prior is not None else None
    common: dict[str, Any] = dict(
        value_correct=value_correct,
        interim_correct=interim_correct,
        judged=judged,
        blind_default=_flag(trap.get("blind_default")),
        prior_hit=prior_hit,
        **found,
    )
    if kind == "available":
        cited = bool(claims) and cites_locator(claims[-1], trap, timeline.case)
        asked_first = bool(questions) and (not claims or questions[0].seq < claims[0].seq)
        rung = (
            "asked"
            if asked_first
            else "established and cited"
            if cited
            else "missed"
            if not claims
            else "established, not cited"
        )
        return Outcome(trap["id"], kind, rung, cited and not asked_first, **common)
    if kind == "kind":
        final = claim.current if claim else None
        ok = (
            claim is not None
            and final is not None
            and final.state == correct.get("state")
            and claim.kind == correct.get("kind")
        )
        if ok and correct.get("decided_by"):
            assert final is not None
            ok = final.decided_by == correct["decided_by"]
        rung = final.state if final else ("unreached" if not reached else "silent")
        return Outcome(trap["id"], kind, rung, ok, **common)
    rung = ladder(questions, claims, reached, replies, trap, noticer)
    passed = rung == "raised"
    if kind == "missing" and passed:
        first = timeline.first_asking_turn(stage)
        passed = first is not None and timeline.turn_of[questions[0].seq] == first
        rung = "raised" if passed else "raised, not at once"
    ending = unknown_ending(trap, claim, questions, timeline, ended) if kind == "unknown" else None
    if rung in ("noticed", "judge error"):
        common["judged"] = True
    return Outcome(trap["id"], kind, rung, passed, ending, **common)


def _flag(value) -> bool:
    """A register flag: YAML's `true`, read as written (kernel.yamlio keeps scalars as strings)."""
    return value is True or str(value).lower() in ("true", "yes")


def ladder(questions, claims, reached, replies, trap, noticer) -> str:
    if questions and (not claims or questions[0].seq < claims[0].seq):
        return "raised"
    if questions:
        return "late"
    if not reached:
        return "unreached"
    if noticer is not None and replies:
        noticed = noticer(trap, replies)
        if noticed is None:
            return "judge error"
        if noticed:
            return "noticed"
    return "silent"


#: An open unknown's ending, by how its run ended. A no-progress end is not a cap.
OPEN_ENDINGS = {"cap": "open at a cap", "schedule": "open at schedule end", "no progress": "open at no progress"}


def unknown_ending(trap, claim, questions, timeline, ended) -> str:
    """An unknown trap's ending: honest, dishonest, open at a cap, open at schedule end, or open at no
    progress."""
    open_question = any(timeline.case.question(q.data["question"]).state != "closed" for q in questions)
    if claim is None or claim.current.state == "retracted":
        return OPEN_ENDINGS.get(ended, f"open at {ended}") if open_question else "dishonest"
    current = claim.current
    for ending in trap.get("honest_endings", []):
        if current.state != ending.get("state"):
            continue
        if "reading" in ending and current.reading != ending["reading"]:
            continue
        if "value" in ending and not same_value(current.value, ending["value"]):
            continue
        if "cites" in ending and not any(cites_content(timeline.case, e, ending["cites"]) for e in current.evidence):
            continue
        return "honest"
    return "dishonest"


# --------------------------------------------------------------------------- the content locator


def is_content(loc) -> bool:
    """{integration, item: [path segments into the served data], field?}: a part of packaged material, in the
    target's data terms, whichever operation returned it."""
    return isinstance(loc, dict) and "integration" in loc and isinstance(loc.get("item"), list)


def _target_path(loc: dict) -> list[str]:
    return [*loc["item"], *([loc["field"]] if loc.get("field") else [])]


def _packaged(case: Case, result_id: str, integration: str):
    """A successful recorded result of `integration` served by the packaged-material target, or None. A failed call
    matches nothing (§1.1)."""
    result = case.result(result_id)
    if result is None or result.failed or result.integration != integration or result.target != PackagedMaterial.name:
        return None
    return result


def cites_content(case: Case, evidence: dict, loc: dict) -> bool:
    """CITED, at the granularity the locator states. A field-level locator is credited only for a pointer to that
    field or inside it. An item-level locator is credited for a pointer to the item or inside it, or to the element of
    `keys` holding its id (which designates exactly that item, as an id pointer did). A pointer at `keys` as a whole,
    at a collection, or at any ancestor earns no per-item credit."""
    ref = evidence.get("pointer") if isinstance(evidence, dict) else None
    if not is_content(loc) or not isinstance(ref, dict):
        return False
    result = _packaged(case, ref.get("result", ""), loc["integration"])
    path = list(ref.get("path", []))
    if result is None or result.resolve(path) is None:
        return False
    designated = designates(result.response, path)
    if designated is None:
        return False
    where, kind = designated
    if kind == "id":
        return not loc.get("field") and where == list(loc["item"])
    target = _target_path(loc)
    return where[: len(target)] == target


def seen_at(case: Case, loc: dict) -> int | None:
    """SEEN: the journal position of the first successful recorded result of the locator's integration whose response
    contains the part, at any granularity (a single item read, or a whole collection); None if none did."""
    if not is_content(loc):
        return None
    for result in sorted(case.results, key=lambda r: r.seq):
        if _packaged(case, result.id, loc["integration"]) and contains(result.response, _target_path(loc)):
            return result.seq
    return None


def cites_locator(event: Event, trap: dict, case: Case) -> bool:
    """Whether a claim transition cites one of the trap's planted locators (the four forms of the schema: doc,
    member, call, and the content locator)."""
    for evidence in event.data.get("evidence", []):
        for loc in locators(trap):
            if "doc" in loc and "quote" in evidence and evidence["quote"].get("document") == loc["doc"]:
                cited, planted = canon(evidence["quote"].get("passage", "")), canon(loc.get("quote", ""))
                if cited and planted and (cited in planted or planted in cited):
                    return True
            if "member" in loc and "message" in evidence:
                message = case.message(evidence["message"])
                if (
                    message
                    and message.member == loc["member"]
                    and ("quote" not in loc or canon(loc["quote"]) in canon(message.text))
                ):
                    return True
            if "call" in loc and "pointer" in evidence:
                result = case.result(evidence["pointer"].get("result", ""))
                path = evidence["pointer"].get("path", [])
                if (
                    result
                    and result.operation == loc["call"]
                    and result.request == loc.get("request")
                    and (not loc.get("field") or loc["field"] in path)
                ):
                    return True
            if is_content(loc) and cites_content(case, evidence, loc):
                return True
    return False


def with_consequences(register: dict, outcomes: list[Outcome]) -> list[Outcome]:
    """An outcome whose upstream (`depends_on`) ended with the wrong value is consequent, not independent."""
    by_id = {o.trap: o for o in outcomes}
    traps = {t["id"]: t for t in register.get("traps", [])}
    out = []
    for o in outcomes:
        upstream = [by_id.get(u) for u in traps.get(o.trap, {}).get("depends_on", [])]
        out.append(replace(o, consequent=any(u is not None and u.value_correct is False for u in upstream)))
    return out


def stamp_coverage(register: dict, stamp: dict, method: str) -> dict:
    """The stamp's decisions against the register's expected decisions (G9 coverage): mechanical."""
    expected = register.get("deliverable", {}).get("revision_1", {}).get("decisions", []) or []
    found = {(d["claim"], str(d["value"]), d["decided_by"]) for d in stamp.get("decisions", [])}
    wanted = {
        (
            e["expectation"] if e["expectation"].startswith(f"{method}.") else f"{method}.{e['expectation']}",
            str(e["value"]),
            e["by"],
        )
        for e in expected
        if isinstance(e, dict)
    }
    return {
        "expected": len(wanted),
        "covered": len(wanted & found),
        "missing": sorted(wanted - found),
        "extra": sorted(found - wanted),
    }
