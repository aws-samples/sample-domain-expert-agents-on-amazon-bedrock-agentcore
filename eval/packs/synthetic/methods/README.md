# Evaluation inputs — the synthetic methods

**Fence.** These folders are evaluation inputs, not kernel code.

- No clause test loads them. Clause tests use the specification's placeholder register only.
- They are validated against the specification's §3 and nothing else.

Their design is the dev pack's [synthetic method](../docs/synthetic-method.md). Their material, member briefs,
fixture data and trap registers are written by the pack author: the development set's ship in this pack
(`../sets/development/`), the development register is published beside them (`../scoring/development/`), and the
held-out sets and their registers live outside this repository.

| Path | Holds |
|---|---|
| `settling/` | `method.yaml`; `knowledge/roll.yaml`, the Roll, packaged with it and served by the generic read-only target for packaged material |
| `tending/` | `method.yaml`, which `uses` settling |
| `../systems/tally-fixture.md` | the Tally fixture's operations and behaviour; each material set supplies its data |

**Guidance** was written before any trap existed. It carries domain judgement only:

- it never says which source prevails;
- it never names an expected outcome;
- it says nothing about the measured behaviours: asking, raising questions, citing, kinds and gaps.

A run therefore measures the agent and the engine, not the method's coaching.

## Freeze hash

The freeze hash of a method folder F is computed in four steps:

1. List every regular file under F, recursively, by its path relative to F, with `/` separators.
2. Sort the paths bytewise.
3. For each path, write one line: the lowercase hex SHA-256 of the file's bytes, two spaces, the relative path, and a
   line feed.
4. Take the SHA-256 of those lines, concatenated.

A frozen folder contains no hidden files, no symbolic links and no empty directories. The hash depends only on
contents and relative paths, so moving F leaves it unchanged. `uv run workflow-kernel validate
eval/packs/synthetic/methods/settling eval/packs/synthetic/methods/tending` prints each folder's freeze hash. To
reproduce it by the four steps, run this from the repository's root; it checks the values frozen below:

```python
import hashlib
from pathlib import Path


def freeze_hash(folder: Path) -> str:
    paths = sorted((p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()), key=str.encode)
    lines = "".join(f"{hashlib.sha256((folder / f).read_bytes()).hexdigest()}  {f}\n" for f in paths)
    return hashlib.sha256(lines.encode()).hexdigest()


methods = Path("eval/packs/synthetic/methods")
assert freeze_hash(methods / "settling") == "d986281da254edd55ec89f8056e4b85ca02b861cfe02e8b604e1bdcce4f8cdef"
assert freeze_hash(methods / "tending") == "5f787850dd79d332127adc13c73a5c37faf48e494b752afae36f35629b5d2dd5"
```

The freeze hash of `tally-fixture.md` is the plain SHA-256 of the file.

## Frozen

These are the frozen values, and every set of the pack pins them. Any change to a frozen input is a new freeze, with
new hashes, made before a pack is written against it.

| Input | Freeze hash (SHA-256) |
|---|---|
| `settling/` | `d986281da254edd55ec89f8056e4b85ca02b861cfe02e8b604e1bdcce4f8cdef` |
| `tending/` | `5f787850dd79d332127adc13c73a5c37faf48e494b752afae36f35629b5d2dd5` |
| `../systems/tally-fixture.md` | `0d5e8927bf31a5755dd75710382862c1c84e50709b7764b234ac740d04492e43` |
