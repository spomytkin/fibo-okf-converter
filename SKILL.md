---
name: fibo-okf-converter
description: "Compile FIBO (Financial Industry Business Ontology, OWL 2) modules into Open Knowledge Format (OKF) v0.3 bundles that agents can read, with provenance, trust tiers, and validation for every run. Use when: converting a FIBO module or all of FIBO to agent-readable knowledge, building a provenance-tracked OKF bundle from a formal ontology, widening bundle coverage with tiered emission or property concepts, or validating a converted bundle before use."
version: 0.2.0
authors:
  - spomytkin, fibo-okf-converter contributors
tags:
  - fibo
  - okf
  - ontology
  - knowledge-graph
  - finance
  - rdf
  - owl
  - provenance
license: MIT
compatibility: Requires Python 3.10+ and rdflib for the compiler; PyYAML for the upstream validator script
---

# FIBO to OKF Converter

Convert the Financial Industry Business Ontology (FIBO) — the financial
industry's shared formal model, published quarterly as OWL 2 by the EDM
Council / OMG — into Open Knowledge Format (OKF) v0.3 bundles that AI
agents can read, query, and trust. This directory is the converter
repo: the compiler is `converter/fibo_to_okf.py`
(`fibo-okf-compiler/0.2.0`, Python stdlib + rdflib), the repeatable
producer build is `scripts/build_bundle.py`, and the human user guide
is `docs/USAGE.md`.

## What it does

- Compiles **one FIBO module directory per invocation**
  (`<fibo-dir>/<DOMAIN>/<Module>/*.rdf`) into an OKF 0.3 bundle: one
  Markdown concept file per class defined in the module's own
  namespace, the class definition as body prose, typed relations in
  `x-fibo-*` extension frontmatter (`x-fibo-subclass-of`,
  `x-fibo-restrictions`, `x-fibo-imports`, …).
- Renders restrictions and anonymous subclass expressions
  **structurally** (`hasBorrower some (isPlayedBy some LegalEntity)`,
  unions/intersections/complements, `owl:hasValue`, cardinality,
  datatype facets). No blank-node ids are emitted, so rebuilds of the
  same FIBO revision with the same flags are byte-identical.
- Records provenance for every run in `provenance.json`: source repo
  URL and git revision, per-file SHA-256 hashes, compiler version and
  script digest, dependency versions.
- Validates with the independent upstream OKF validator
  (`skills/okf-generate/scripts/validate.py`, vendored verbatim) and,
  when a runtime checkout is given, OKF Runtime checks (`conformance`,
  `trust`, `lint-links`, `bundle-info`). `scripts/build_bundle.py`
  does compile + validate + `provenance.json` + `validation.json` in
  one run and exits non-zero if any enabled check fails. Skipped
  checks are recorded as skipped, never as passes.

## When to use it

- Turn a FIBO module — or all of FIBO, staged module by module — into
  agent-readable knowledge for a finance or compliance agent.
- Give an agent a provenance-tracked, validated bundle instead of raw
  OWL.
- Widen an existing bundle's coverage (tiered emission, property
  concepts) or diagnose why a module fails the consistency gate.

## How to run it

Prerequisites: Python 3.10+, `pip install rdflib pyyaml`, and a FIBO
checkout at a pinned release. From the repo root:

```bash
# One module, validated (the normal path)
python3 scripts/build_bundle.py --fibo-dir <fibo-at-pinned-release> \
  --domain FND --module Organizations --release 2026Q3 \
  --out bundles/fibo-fnd-organizations \
  --runtime <okf-runtime-checkout>

# Tiered emission + property concepts (wider coverage, see below)
python3 scripts/build_bundle.py --fibo-dir <fibo> --domain LOAN \
  --module LoansGeneral --release 2026Q3 \
  --out bundles/fibo-loan-loansgeneral \
  --include-ungated --include-properties

# Compiler only, no validation harness
python3 converter/fibo_to_okf.py --fibo-dir <fibo> --domain FND \
  --module Organizations --release 2026Q3 \
  --out bundles/fibo-fnd-organizations
```

Key options (full table in `docs/USAGE.md`): `--fibo-dir` (or
`$FIBO_DIR`), `--domain` (default `FND`), `--module`, `--release`
(required; the pinned release label recorded in the bundle),
`--release-commit` (default: actual git HEAD of the FIBO checkout),
`--stale-after`, `--out` (required), `--runtime` (or `$OKF_RUNTIME`),
`--generated-at` (pin it for byte-identical rebuilds), `--force`
(rebuild into an existing directory), `--sync-to` (copy the finished
bundle into a bundle-repo path), `--include-ungated`,
`--ungated-mode {all,collateral}`, `--include-properties`.

Validate a bundle standalone at any time:

```bash
python3 skills/okf-generate/scripts/validate.py <bundle-root> [--strict] [--json]
```

## Coverage flags and trust tiers — read this before choosing

The consistency gate checks parse, label, definition, restriction
rendering, and IRI absoluteness. No OWL reasoner, no SHACL, no human
verification: passing means **machine-confirmed**, not
steward-reviewed.

- **Default (flags off):** one gate-failing class fails the whole
  module; nothing is emitted. Clean output, large collateral loss —
  full FIBO yields 2,098 classes from 256 of 296 ontologies.
- **`--include-ungated`:** per-class tiers. Passing classes stay
  machine-confirmed (`verified: process:owl-consistency-check`);
  failing classes are emitted **unverified** — no `verified` entry,
  reasons in `x-fibo-gate` (`missing-label`, `missing-definition`,
  `restriction-unrenderable`, `non-absolute-subclass-iri`),
  synthesized descriptions marked as such, `owl:deprecated` classes
  at `status: deprecated`. Full FIBO: 3,037 classes (2,711
  machine-confirmed / 326 unverified / 40 deprecated).
  `--ungated-mode collateral` emits only the well-annotated classes of
  a failing module and still excludes the failing ones.
- **`--include-properties`:** object/datatype properties become
  `Ontology Property` concepts under `properties/` with typed
  `x-fibo-domain` / `x-fibo-range` / `x-fibo-subproperty-of` /
  `x-fibo-inverse-of` fields, tiered like classes. Full FIBO with
  both flags: 4,245 concepts.

Both flags default off and flag-off output is unchanged. Whether
`--include-ungated` becomes the default is an open maintainer
decision — do not assume it; ask or state which mode you used.

**Citation duty:** when you answer from a tiered bundle, cite the tier.
Unverified concepts exist so you can answer with a visible caveat
instead of hitting a wall — never present an unverified concept's
content as confirmed, and when a count or chain depends on unverified
or excluded material, say so. Report every count with its scope
(bundle, gate mode, flags), never as a FIBO total.

## Full-FIBO builds

There is no all-FIBO driver in this repo. Stage it: run the compiler
(or build script) once per module directory, then merge the outputs
into one bundle root. Watch two merge-level traps:

- **Slug collisions across modules.** Within one invocation colliding
  stems get a `<domain>-<module>-` prefix; apply the same rule when
  merging and check the merged file count against the per-module sum —
  a silent overwrite loses a concept.
- **Reserved stems.** Classes slugging to `index`/`log` are emitted as
  `index-concept.md` / `log-concept.md`; keep those names in the merge
  so the manifest and log don't overwrite them.

## Reporting back

After any build, report: the validation verdict (from
`validation.json`), concept counts by tier, what was excluded and why
(gate failures are named in the output and `log.md`), and the exact
flags and FIBO revision used. "Done" without those four things is not
a finished conversion.

## Where it stops (limitations)

- One module per invocation; `owl:imports` are recorded as
  `x-fibo-imports`, **not resolved** — the compiler never walks the
  whole FIBO tree, and cross-module chains exist only after you merge
  module bundles.
- Classes defined outside the compiled module (restriction-only
  annotations, e.g. OMG Commons classes) are not emitted as concepts;
  they are recorded in the bundle `log.md`.
- The gate is annotation/structure checks only — no reasoner, no
  SHACL, no human verification recorded.
- Reference-data individuals (currency codes and the like) are not
  emitted; the bundle is classes (and optionally properties), not
  instance data.

## Credits

Built on the Open Knowledge Format specification
(https://github.com/open-knowledge-format/open-knowledge-format,
launched by Google Cloud Platform). The `okf-generate` and
`okf-consume` skills under `skills/` are Google's upstream skills
(v0.1.0, Apache-2.0), copied verbatim — reference copies, not part of
this skill's authorship; see `NOTICE`. Published bundles live in
https://github.com/spomytkin/fibo-okf-bundle; the consumer runtime is
https://github.com/spomytkin/OKF-Runtime.
