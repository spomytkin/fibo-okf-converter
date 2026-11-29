# converter/ — the FIBO → OKF compiler (built in part 3, 2026-11-28)

- `fibo_to_okf.py` — `fibo-okf-compiler/0.1.0`. Python 3, stdlib + `rdflib`
  (`pip install rdflib`). No hard-coded user/repo paths: CLI flags
  `--fibo-dir`, `--module`, `--out`, `--release`, `--release-commit`,
  `--stale-after`, `--compiler-version`, `--generated-at`.
- Reads one FND module (`<fibo-dir>/FND/<Module>/*.rdf`) from a pinned FIBO
  release and emits one OKF concept file per class defined in the module's
  own namespace, plus root `index.md` and `log.md`.
- `owl:imports` are recorded as `x-fibo-imports`, not resolved; the compiler
  never walks the whole FIBO tree.
- `owl:Class` blocks for classes defined outside the module (restriction-only
  annotations, e.g. OMG Commons classes) are not emitted as concepts; they
  are recorded in the bundle `log.md`.
- Runs an OWL consistency check (parse + label/definition/restriction/IRI
  checks; no OWL reasoner, no SHACL) and records it as
  `verified: process:owl-consistency-check`. No human verification is
  recorded — no steward has confirmed the output.

Rules:

- Generated output goes in `bundles/` (converter repo) or the bundle repo
  ([spomytkin/fibo-okf-bundle](https://github.com/spomytkin/fibo-okf-bundle)/bundles/),
  never in this directory.
- Every run records the pinned FIBO release and the compiler version in the
  generated bundle's root `index.md` and `log.md`.
- Acceptance checks for output: `validate.py` (0 errors) plus OKF Runtime
  `trust`, `lint-links`, and `graph`.

First run (see [VERIFICATION.md](https://github.com/spomytkin/fibo-okf-bundle/blob/main/VERIFICATION.md) in the bundle repo for the full log):
FND Organizations, FIBO 2026Q3 (`master_2026Q3`, `2d73435a4`), 4 concepts,
`validate.py` 0 errors / 0 warnings, runtime `conformance: true`.
