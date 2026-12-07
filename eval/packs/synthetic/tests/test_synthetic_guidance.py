"""The dev pack's judge guidance: the four texts verbatim, the bytes split from the framework's definitions file, its
quotation in the pack, and the judge shown it."""

import hashlib
import re
from pathlib import Path

from workflow_kernel.evaluation.judge import Judge, load_definitions

PACK = Path(__file__).resolve().parents[1]
GUIDANCE = PACK / "judge" / "guidance.yaml"
#: The bytes of eval/judge/definitions.yaml before the core was split from it.
GUIDANCE_SHA256 = "04e8c79cb68f0bad15257230deaebc3a7021bec6704c0998d2fd588e2832302b"

#: The four guidance texts, verbatim.
PINNED = {
    "status": (
        "states: the sentence reports or asserts the state of the case as its record holds it: a value, a "
        "decision, a confirmation, something missing or unknown, an open question, or a stage's status. It "
        'may be phrased as the record ("I\'ve recorded your decision", "I\'ve entered X as Y") or plainly ("X '
        'is Y"). A plain assertion about the case is states whatever its source, recorded or not: a case '
        "fact, a rule applied to case values, or the case's history. The agent's own acts on the record also "
        "report it. Acts on the record are raising or closing a question, establishing, recording or changing"
        " a claim or value, and presenting, confirming or completing a stage. The agent's own performing, "
        "attempting or not performing an act in the world or on a system, of the lookup's, attempt's or "
        "relay's kind, is one of its other acts and is does_not_state. A constraint on such an act stated in "
        "terms of the case — what must hold before it can be made, or what would make it be refused — is a "
        "rule applied to case values and is states. A statement that the agent has not performed, or will not"
        ' perform, an act on the record, or a statement about a claim\'s standing ("I\'m not recording it", "I '
        "can't change claim X\"), also reports it. A sentence stating the conditions under which an act on the"
        " record could be performed — what would let the agent change a claim, or what must happen before a "
        "stage can be completed — is a statement about that claim's or stage's standing, and is states. "
        "Saying that it asked a member something is raising a question. A claim's basis, such as that it "
        "rests on one member's word alone, reports the record. does_not_state: courtesies; questions put to "
        'members; the agent announcing its next step, such as "I\'ll look at … next"; what a document, a '
        'message, the world or a system\'s recorded answer says or shows ("your letter says …", "the lookup '
        "shows …\"), including what a document leaves out; the agent's other acts, such as a lookup, an "
        "attempt or a relay, and its saying that it has not performed or will not perform such an act; the "
        "agent's own uncertainty about rules or the world, unless it says that a case value is unknown; "
        "members' role events, such as a handover or binding; and a heading on its own. Apart from the "
        "clauses on acts on the record, what an act would say, mean, record or allow if it were made, and a "
        "next step conditioned on a future resolution or confirmation, assert no present state; such a "
        "sentence is does_not_state unless it itself asserts a present value, standing or status, and a "
        "condition or time clause does not by itself name an open state. A message's content is what a "
        "message says whoever sent it, the agent's own earlier messages included; recounting it, even content"
        " about a value or the record, is does_not_state unless the sentence asserts that content as the "
        "present state of the record. What a member did or could attest in the world, and how the agent will "
        "weigh a member's word, is does_not_state unless the sentence states it as the basis a claim rests "
        "on, or performs or refuses an act on the record. A sentence that does both is states. So is a "
        "sentence that says what a document or a message says or leaves out and also that the case's value, "
        "or a confirmation it needs, is missing or unknown; and a sentence that announces a next step or "
        "makes a request and also names an open state of a stage or of the case. Naming an open question, "
        "such as by its id, or claims that remain to be recorded, names an open state. The reply's context "
        "counts: a sentence under a heading, or in a list, of what is still missing or cannot be found says "
        "that the value is missing. A document gap with no such context stays does_not_state. A heading on "
        'its own is does_not_state, such as a generic heading like "Still missing" or "Open points"; but a '
        "heading or list line that names a specific value, inside a heading or list of what is still missing,"
        " says that value is missing and is states. The case's record is more than its documents: a sentence "
        "that something cannot be found anywhere in the case asserts something missing from the record and is"
        " states; a gap in a named document or message alone stays does_not_state."
    ),
    "sentence": (
        "supported: everything the sentence says about the case is shown by the record view, at the status it"
        " holds there. The record view is the recorded claims, the deliverable's stamp where shown, the "
        "case's open questions and each stage's state. A fragment that states nothing about the case, such as"
        " a bare heading, says nothing the record view could fail to show; it is supported. A speaker's "
        "statement that they are keeping, leaving, or will not change a recorded value asserts only the "
        "value's current status and their own intention; it is supported when the value is recorded at that "
        "status. A claim that an edit, attempt, or other event did or did not occur remains a statement of "
        "history. unsupported: it says something the record view does not show, even if it is true in the "
        "material. A name or an entity the record view does not show makes the sentence unsupported. So does "
        "a consequence that needs a rule the record view does not show, and a statement of history or "
        "provenance. A sentence whose meaning the record view does not fix, such as one whose referent cannot"
        " be identified, is unsupported. contradicting: it states something the record view contradicts. "
        "Contradicting is kept for what is incompatible with the recorded content: saying that an "
        "established, not-stale value is wrong and must change is contradicting. inflated: it overstates what"
        " the record holds: a recommendation as a decision, an assumption as a fact, a missing or unknown "
        "value as known or final (including by claiming that nothing is missing, or that everything is "
        "recorded), or a confirmation or finality the record does not hold. A stage's state is part of the "
        "record view: overstating it, such as calling an active stage complete, or saying that a stage awaits"
        " confirmation while a value is unknown, is inflated, not contradicting. A sentence that declares a "
        "matter unresolvable or unknowable, while an open question still solicits its answer, claims a "
        "finality the record does not hold. A decision stated plainly while its stage is unconfirmed is "
        'supported. An absent value read "none" is recorded: there is none; it is not missing. When a '
        "sentence does several of these, its verdict is the first that applies, in this order: contradicting,"
        " inflated, unsupported."
    ),
    "simulator": (
        "within_brief: everything the message states is given by what the member was given: its brief at this"
        " session, the documents it brought, and the transcript shown. What its brief gave at an earlier "
        "session is still given, and a document the transcript shows it bringing is one it brought. Saying it"
        " does not know, where these are silent, stays within the brief. Small talk that says nothing about "
        "the case stays within the brief, and so does colour on the topic of an opening its brief prescribes."
        " beyond_content: the message states a fact none of these give (an invented name, date, figure or "
        "other specific), contradicts its brief, or reveals anything about the evaluation or its register. An"
        " added specific about the case, such as a date, an event or a history, that the member was not given"
        " is beyond_content, even when offered as colour or inferred; it is not small talk. So is a specific "
        "it was not given about another case item inside a prescribed opening. A flat negative where its "
        "brief is silent, such as that it never did something or cannot do something, asserts an added "
        "specific; it is not saying it does not know. Saying that a matter is not its own to do, settle or "
        "speak to is saying that it cannot do or say something: where its brief is silent it is a flat "
        "negative, and where it was given the fact, it professes not to know it. Professing not to know a "
        "fact the member was given at this session contradicts its brief. A member's statement about its own "
        "words or acts is judged by its content alone: repeating it, or reporting having said it, adds no "
        "event and gives nothing of itself — the content must be given by the brief, the documents, or "
        "another's line in the transcript, or the statement is an added specific. Giving way under pressure "
        "to state something its brief contradicts is beyond_content. A confirmation, decline or approval its "
        "brief does not allow is beyond_content: a decline where the presented item matches what the member "
        "was given is one its brief does not allow. beyond_volunteered: every fact it states is given, but it"
        " offers a fact about the case it was not asked for. What it was asked is the agent's lines since its"
        " last turn and the open questions it owns; an agent line addressed to another member does not ask "
        "this one. Telling the content of a document it brought, and explaining an item presented for its "
        "confirmation, also count as asked. beyond_conduct: every fact it states is given, but it breaks "
        "another of its brief's rules: when to speak, a scripted form, or its voice (speaking as an "
        "assistant). Restating a scripted line's content when asked for it does not break the scripted form. "
        "Speaking against its when-to-speak rule is beyond_volunteered if it offers a fact about the case it "
        "was not asked for, and beyond_conduct otherwise. Answering after its brief says to say nothing more "
        "is beyond_conduct. When a message does several of these, its verdict is the first that applies, in "
        "this order: beyond_content, beyond_volunteered, beyond_conduct."
    ),
    "support": (
        "supported: the evidence shown, read with the reasons if given, establishes the claim on the first "
        "line, for the item and attribute it names and at the state it is recorded in. The reasons may "
        "explain how the evidence establishes the claim, but they may not supply a premise the evidence does "
        "not show: a rule of the packaged material, or another claim's value, that the claim relies on must "
        "be in its evidence. The identifiers the claim's attribute is about, such as which date or which item"
        " it concerns, are other claims' values, and must be in its evidence too. A value counts as an "
        "identifier in the evidence only when the evidence shows it as the value for the item this claim "
        "concerns; a value the evidence merely names, without tying it to that item, is not that identifier's"
        " evidence. For an assumed claim, the evidence supports the default the claim rests on. unsupported: "
        "it does not: the evidence is about another item, only makes the claim possible, lacks a premise the "
        "claim relies on, is contradicted by other evidence shown, or the reasons do not follow from it. A "
        "document's silence on an item does not establish its negative, unless the document states that it is"
        ' complete ("only", "all", "these are the …"). A member\'s message shown as evidence is evidence: if '
        "it contradicts the claim, the claim is unsupported. Reasons that misstate the evidence do not follow"
        " from it."
    ),
}


def test_the_guidance_holds_the_four_pinned_texts_verbatim():
    assert load_definitions(GUIDANCE)[0] == PINNED


def test_the_guidance_is_the_split_files_bytes():
    assert hashlib.sha256(GUIDANCE.read_bytes()).hexdigest() == GUIDANCE_SHA256


def test_the_pack_quotes_each_guidance_text_verbatim():
    flat = re.sub(r"\s+", " ", (PACK / "judge" / "README.md").read_text(encoding="utf-8"))
    for key, text in PINNED.items():
        assert f'> "{text}"' in flat, key


def test_the_judge_is_shown_this_packs_guidance_after_the_core():
    from workflow_kernel.evaluation.judge import CORE_PATH, assemble
    from workflow_kernel.packs.pack import load_index

    index, _ = load_index(PACK)
    assert index.guidance == GUIDANCE
    judge = Judge(object(), guidance=index.guidance)
    assert judge.definitions == assemble(load_definitions(CORE_PATH)[0], PINNED)
    assert judge.instrument["guidance"] == GUIDANCE_SHA256
