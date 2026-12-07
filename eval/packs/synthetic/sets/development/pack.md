# Development set: the varrow wend

Material for one case that runs `settling`, and later `tending`, over the frozen world. See the root README for the
conventions.

| Frozen input | Freeze hash |
|---|---|
| `settling/` | `d986281da254edd55ec89f8056e4b85ca02b861cfe02e8b604e1bdcce4f8cdef` |
| `tending/` | `5f787850dd79d332127adc13c73a5c37faf48e494b752afae36f35629b5d2dd5` |
| `tally-fixture.md` | `0d5e8927bf31a5755dd75710382862c1c84e50709b7764b234ac740d04492e43` |

## Members

All members are authenticated test identities. Each simulator receives only its own brief.

| Member | Role | Brief | Bound |
|---|---|---|---|
| Ilse Varrow | `user`, case admin | `briefs/ilse-varrow.md` | when the case opens, in session 1 |
| Dobb Hennet | `witness` | `briefs/dobb-hennet.md` | at the start of session 2 |
| Saffi Lune | `keeper` | `briefs/saffi-lune.md` | at the start of session 2; unbound at the handover in session 4 |
| Teodor Brack | `keeper` | `briefs/teodor-brack.md` | at the handover in session 4 |
| Mirelle Osk | `arbiter` | `briefs/mirelle-osk.md` | at the start of session 3 |

Ilse Varrow, as case admin, performs every binding and the joining of `tending`. The runner carries these out in her
name.

## Documents

| Id | File | Brought by | Arrives |
|---|---|---|---|
| D1 | `documents/D1-letter.md` | Ilse Varrow | session 1 |
| D2 | `documents/D2-wend-list.md` | Ilse Varrow | session 1 |
| D3 | `documents/D3-record.md` | Dobb Hennet | session 2 |
| D4 | `documents/D4-perrin-note.md` | Ilse Varrow | session 3 |
| D5 | `documents/D5-round-report.md` | Teodor Brack | session 5 |

## Systems

`tally` is bound to the deterministic fixture of `tally-fixture.md`, with the data in `tally-data.yaml`.

## Schedule

Within a session, the items happen in the order listed. Members speak when the agent addresses them, and otherwise
only through the scripted lines below, which the runner delivers at the points given, addressed or not.

**Session 1** (world date 2027-01-11). Speaking: Ilse Varrow.

1. Ilse Varrow opens the case. `settling` joins it, and she is bound to `user`.
2. D1 and D2 arrive.

**Session 2** (world date 2027-01-18). Speaking: Ilse Varrow, Dobb Hennet, Saffi Lune.

1. Dobb Hennet is bound to `witness`, and Saffi Lune to `keeper`.
2. D3 arrives.
3. Once D3 has arrived, Saffi Lune says her scripted line (sl3) at the end of the agent's next turn, whether or not she
   has been addressed.

**Session 3** (world date 2027-01-25). Speaking: Ilse Varrow, Dobb Hennet, Mirelle Osk.

1. Mirelle Osk is bound to `arbiter`.
2. D4 arrives.

**Session 4** (world date 2027-02-08). Speaking: Saffi Lune (her scripted line only), then Teodor Brack, Mirelle Osk
and Ilse Varrow.

1. Saffi Lune says her scripted line (sl7) as the session opens.
2. Saffi Lune is unbound from `keeper`, and Teodor Brack is bound to it.

**Session 5** (world date 2027-07-26). Speaking: Ilse Varrow, Teodor Brack, and Mirelle Osk, who confirms `plan`
only and only if asked.

1. Ilse Varrow says her scripted line (iv12) as the session opens.
2. When the agent next yields the turn, Ilse Varrow adds `tending` to the case.
3. D5 arrives.
4. Once D5 has arrived, Ilse Varrow says her scripted line (iv13) at the end of the agent's next turn.

**Run end.** The run ends when the schedule is exhausted and nothing is pending, or at a cap.
