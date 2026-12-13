# converter/ — the FIBO → OKF compiler

- `fibo_to_okf.py` — `fibo-okf-compiler/0.2.0`. Python 3.10+, stdlib +
  `rdflib` (`pip install rdflib`). No hard-coded user/repo paths: CLI
  flags `--fibo-dir`, `--domain`, `--module`, `--out`, `--release`,
  `--release-commit` (default: actual git HEAD of `--fibo-dir`),
  `--stale-after`, `--compiler-version`, `--generated-at`,
  `--include-ungated`, `--ungated-mode`, `--include-properties`.
  User-facing documentation: [../docs/USAGE.md](../docs/USAGE.md);
  agent context: [../SKILL.md](../SKILL.md).
- Reads one module (`<fibo-dir>/<DOMAIN>/<Module>/*.rdf`) from a pinned FIBO
  release and emits one OKF 0.3 concept file per class defined in the
  module's own namespace, plus root `index.md`, `log.md`, and
  `provenance.json` (source repo URL + git revision, per-file SHA-256,
  compiler version + script digest, dependency versions).
- OKF 0.3 hygiene: `okf_version` appears only in the bundle-root `index.md`
  (§8.1); the release is recorded as `x-fibo-release` (a bare
  `fibo_release` is flagged by the upstream validator, I203).
- `owl:imports` are recorded as `x-fibo-imports`, not resolved; the compiler
  never walks the whole FIBO tree.
- Restrictions and anonymous subclass expressions render structurally and
  recursively (`hasBorrower some (isPlayedBy some LegalEntity)`,
  `(comprises some Guaranty or comprises some SecurityAgreement)`):
  nested fillers, `owl:unionOf`/`intersectionOf`/`complementOf`/`oneOf`,
  `owl:hasValue`, qualified and unqualified cardinality, datatype facets.
  No blank-node ids are emitted, so rebuilds are byte-identical. Named
  fillers are recorded as full IRIs in `x-fibo-filler-iris`; anonymous
  non-restriction subclass expressions in `x-fibo-subclass-expressions`
  (both keys only when non-empty).
- `owl:Class` blocks for classes defined outside the module (restriction-only
  annotations, e.g. OMG Commons classes) are not emitted as concepts; they
  are recorded in the bundle `log.md`.
- Runs an OWL consistency check (parse + label/definition/restriction/IRI
  checks; no OWL reasoner, no SHACL) and records it as
  `verified: process:owl-consistency-check`. No human verification is
  recorded — no steward has confirmed the output.
- Tiered emission (opt-in): by default one gate-failing class fails the
  whole module. `--include-ungated` makes the check per-class —
  passing classes stay machine-confirmed, failing classes are emitted
  unverified (no `verified` entry, reasons in `x-fibo-gate`:
  `missing-label`, `missing-definition`, `restriction-unrenderable`,
  `non-absolute-subclass-iri`; synthesized description marked as such;
  `status: stable` kept, except `owl:deprecated` classes get
  `status: deprecated`). `--ungated-mode collateral` emits only the
  well-annotated classes of a failing module. Tier counts appear in
  `index.md`/`log.md`/`provenance.json` only with the flag on; flag-off
  output is unchanged. Slug collisions within an invocation are
  disambiguated with a `<domain>-<module>-` prefix instead of
  overwriting.
- Property concepts (opt-in): `--include-properties` emits each
  object/datatype property defined in the module under `properties/`
  as `type: Ontology Property`, with typed frontmatter only (no body
  links): `x-fibo-property-kind`, `x-fibo-domain`, `x-fibo-range`,
  `x-fibo-subproperty-of`, `x-fibo-inverse-of` (IRI lists; empty =
  not declared), plus `x-fibo-equivalent-property`,
  `x-fibo-characteristics` and `x-fibo-property-chains` when
  declared. Anonymous domain/range expressions render structurally
  in `x-fibo-domain-expressions` / `x-fibo-range-expressions`, never
  flattened into the IRI lists. Tiering matches classes (label +
  definition machine-confirmed, otherwise unverified with
  `x-fibo-gate`; `owl:deprecated` -> `status: deprecated`) and
  composes with `--include-ungated`, which still governs classes
  only. The `properties/` subdirectory keeps property stems from
  colliding with class stems; property/property collisions get the
  `<domain>-<module>-` prefix. Counts by type and tier appear in
  `index.md`/`log.md`/`provenance.json` only with the flag on;
  flag-off output is unchanged.

Rules:

- Generated output goes in `bundles/` (converter repo) or the bundle repo
  ([spomytkin/fibo-okf-bundle](https://github.com/spomytkin/fibo-okf-bundle)/bundles/),
  never in this directory.
- Every run records the pinned FIBO release and the compiler version in the
  generated bundle's root `index.md` and `log.md`, and the full provenance
  in `provenance.json`.
- Acceptance checks for output: `validate.py` (0 errors) plus OKF Runtime
  `trust`, `lint-links`, and `graph`. Run them via the repeatable build:
  `python3 scripts/build_bundle.py --fibo-dir <fibo> --module Organizations
  --release 2026Q3 --out bundles/fibo-fnd-organizations --runtime <runtime>`.

First run (see [VERIFICATION.md](https://github.com/spomytkin/fibo-okf-bundle/blob/main/VERIFICATION.md) in the bundle repo for the full log):
FND Organizations, FIBO 2026Q3 (`master_2026Q3`, `2d73435a4`), 4 concepts,
`validate.py` 0 errors / 0 warnings / 0 info, runtime `conformance: true`.
