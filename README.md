# FIBO → OKF Converter

[![CI](https://github.com/spomytkin/fibo-okf-converter/actions/workflows/ci.yml/badge.svg)](https://github.com/spomytkin/fibo-okf-converter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](docs/USAGE.md)
[![OKF v0.3](https://img.shields.io/badge/OKF-v0.3-green.svg)](https://github.com/open-knowledge-format/open-knowledge-format)

Convert the Financial Industry Business Ontology (FIBO) into Open Knowledge
Format (OKF) v0.3 bundles that agents can read, so the financial industry's
shared formal model becomes agent-readable knowledge.

**Status: full-FIBO conversion working (2026-12).**
`converter/fibo_to_okf.py` (`fibo-okf-compiler/0.2.0`, stdlib + rdflib)
compiles one FIBO module at a time to an OKF 0.3 bundle with a
machine-readable `provenance.json` manifest; `scripts/build_bundle.py`
runs the compiler and all validations repeatably (`tests/` covers the
0.3 emission, tiered emission, and property concepts — 26 tests).
Published bundles live in the bundle repo
([spomytkin/fibo-okf-bundle](https://github.com/spomytkin/fibo-okf-bundle)):
the FND Organizations bundle (`bundles/fibo-fnd-organizations/`, 4
concepts, FIBO 2026Q3) and the full-FIBO bundles
([`bundles/fibo-all/`](https://github.com/spomytkin/fibo-okf-bundle/tree/main/bundles/fibo-all),
tiered, 3,037 classes; and
[`bundles/fibo-all-complete/`](https://github.com/spomytkin/fibo-okf-bundle/tree/main/bundles/fibo-all-complete),
classes + properties, 4,245 concepts).

New here? Start with the [user guide](docs/USAGE.md) — every option,
worked examples, and how to hand the converter to an agent. Agents
should read [SKILL.md](SKILL.md), the context document for running
conversions.

## Quickstart

Prerequisites: Python 3.10+ (verified with 3.12), `rdflib` for the
compiler (`pip install rdflib`), `PyYAML` for the upstream validator
script (`pip install pyyaml`), and a FIBO checkout at a pinned release
(https://github.com/edmcouncil/fibo).

Build and validate one module:

```bash
python3 scripts/build_bundle.py --fibo-dir <fibo-at-pinned-release> \
  --domain FND --module Organizations --release 2026Q3 \
  --out bundles/fibo-fnd-organizations \
  --runtime <okf-runtime-checkout>   # optional but recommended
```

This compiles the module, validates it with the upstream OKF validator
(and OKF Runtime, when `--runtime` is given), and writes
`provenance.json` + `validation.json` into the bundle. Exit status is 0
only when the build and every enabled check pass; skipped checks are
recorded as skipped, never as passes.

Two opt-in flags widen coverage (both default **off**; flag-off output
is unchanged):

- `--include-ungated` — per-class tiered emission. By default one
  class failing the consistency check (missing label/definition,
  unrenderable restriction, non-absolute subclass IRI) fails the whole
  module. With the flag, passing classes stay machine-confirmed and
  failing classes are emitted **unverified**, with the reasons recorded
  in `x-fibo-gate` frontmatter. `--ungated-mode collateral` emits only
  the well-annotated classes of a failing module and still excludes the
  failing ones.
- `--include-properties` — also emit each object/datatype property
  defined in the module as an `Ontology Property` concept under
  `properties/`, with typed domain/range/subproperty/inverse fields.

Whether `--include-ungated` becomes the default in a future release is
still an open maintainer decision; today you opt in explicitly. See
[docs/USAGE.md](docs/USAGE.md) for all options and the full-FIBO
staged build.

## What this repo is for

FIBO is the source of truth for meaning (OWL 2, published quarterly by
the EDM Council / OMG). OKF is the agent-friendly view compiled from it.
The compiler:

1. Reads a pinned FIBO release (OWL), one module directory per run.
2. Emits one OKF concept file per FIBO class defined in the module,
   with the class definition as body prose and typed relations in
   `x-fibo-*` extension frontmatter keys. Restrictions and anonymous
   subclass expressions render structurally
   (`hasBorrower some (isPlayedBy some LegalEntity)`) — no blank-node
   ids are emitted, so rebuilds are byte-identical.
3. Validates the output with the official OKF validator and with
   [OKF Runtime](https://github.com/spomytkin/OKF-Runtime)
   (`conformance`, `trust`, `lint-links`, `bundle-info`).

See [docs/CONVERSION-DESIGN.md](docs/CONVERSION-DESIGN.md) for the full
design. Note on prior art: an earlier FIBO→OKF converter, `owl2okf`,
exists in the [spomytkin/fibo-okf](https://github.com/spomytkin/fibo-okf)
fork (a packaged CLI that produced a full 2026-07-01 all-FIBO bundle in
OKF 0.2). This repo is the newer implementation that emits OKF 0.3
with provenance, trust tiers, and validation; its provenance recording
(source hashes, git revision, dependency versions) follows the
`owl2okf` pattern.

## Coverage, honestly

The consistency gate is the coverage limit. It checks parse, label,
definition, restriction rendering, and IRI absoluteness — no OWL
reasoner, no SHACL, and no human verification is recorded; passing
classes are machine-confirmed, not steward-reviewed. Full-FIBO numbers
(FIBO master, December 2026; 296 ontologies, 3,038 classes):

| Build | Result |
|---|---|
| Default (gate, flags off) | 256 of 296 ontologies pass whole; 2,098 classes, all machine-confirmed |
| `--include-ungated` | 3,037 classes: 2,711 machine-confirmed, 326 unverified (gate reasons in `x-fibo-gate`), 40 deprecated |
| `+ --include-properties` | 4,245 concepts (adds 1,208 property concepts) |

In an internal agent evaluation (December 2026), the tiered bundle
converted 7 of 7 previously-unanswerable cross-domain boundary
questions to full correct answers, with agents citing the unverified
tier unprompted on 4 of 4 trust probes and zero hallucinations. The
trade-off to know: unverified concepts are present but visibly marked —
consumers must cite the tier, not present them as confirmed.

## Upstream skills (vendored reference)

`skills/okf-generate/` and `skills/okf-consume/` are Google's upstream
OKF skills (v0.1.0, Apache-2.0), copied verbatim from
[open-knowledge-format/open-knowledge-format](https://github.com/open-knowledge-format/open-knowledge-format)
at commit `527e81aff55992be21507e97004286789126f88c` ("Update SPEC.md",
2026-11-18), together with their plugin manifests. They are reference
copies, not this repo's own skill — that is [SKILL.md](SKILL.md) at the
repo root. The load-bearing piece is
`skills/okf-generate/scripts/validate.py`, the independent upstream
validator every build runs; `skills/okf-consume/scripts/scan.py` lists a
bundle's concepts with trust/freshness. Do not edit the copied files in
place — to update, re-copy from a newer upstream commit and re-run the
verification in [VERIFICATION.md](VERIFICATION.md).

```bash
python3 skills/okf-generate/scripts/validate.py <bundle-root> [--strict] [--json]
python3 skills/okf-consume/scripts/scan.py <bundle-root> [--stale] [--unverified]
```

`validate.py` exit status: `0` = no errors (and no warnings with
`--strict`); `1` = errors (or warnings with `--strict`); `2` = usage or
setup problem (e.g. PyYAML missing).

## Converter layout

```
fibo-okf-converter/
├── README.md                    # this file
├── SKILL.md                     # agent context document (this repo's skill)
├── LICENSE                      # MIT License for original work
├── LICENSE-APACHE               # Apache-2.0 text for vendored upstream skills
├── NOTICE                       # attribution for vendored upstream skills
├── VERIFICATION.md              # verification log (commands + output)
├── skills/
│   ├── okf-generate/            # upstream skill, copied verbatim (see above)
│   └── okf-consume/             # upstream skill, copied verbatim (see above)
├── converter/                   # the compiler
│   ├── fibo_to_okf.py           # fibo-okf-compiler/0.2.0 (stdlib + rdflib)
│   └── README.md                # what the converter script does
├── scripts/
│   └── build_bundle.py          # repeatable producer build: compile +
│                                #   validate + provenance + validation.json
├── tests/
│   └── test_fibo_to_okf.py      # 0.3 emission, tiers, properties (unittest)
├── bundles/                     # generated OKF bundles (build staging —
│   └── <bundle>/                #   published output lives in the bundle repo)
└── docs/
    ├── USAGE.md                 # user guide: all options + agent use
    └── CONVERSION-DESIGN.md     # mapping design
```

Rules:

- `converter/` holds the compiler only; generated output goes in
  `bundles/` or the bundle repo, never mixed into the script directory.
- Every generated bundle gets a root `index.md` with `okf_version: "0.3"`,
  a one-sentence `description`, and a `license`, plus a `log.md` entry
  per run — and `provenance.json` (source repo + revision, source file
  hashes, compiler version + script digest, dependency versions) and
  `validation.json` (validator + runtime + okf-schema results), both
  written by `scripts/build_bundle.py`.
- Acceptance checks for converter output: `validate.py` (0 errors) plus
  OKF Runtime `conformance`, `trust`, and `lint-links` on the produced
  bundle.

## Sources

- OKF spec v0.3 and official skills:
  https://github.com/open-knowledge-format/open-knowledge-format
- FIBO repo: https://github.com/edmcouncil/fibo
- OKF Runtime (consumer side): https://github.com/spomytkin/OKF-Runtime
- Published bundles: https://github.com/spomytkin/fibo-okf-bundle
- FIBO→OKF reference architecture (DataOpsLabs, ~15 Nov 2026):
  https://blog.dataopslabs.com/self-evolving-financial-ontologies-how-multi-agent-ai-learns-to-discover-enterprise-schemas-from-financial-documents

## License

The original work in this repository — including the compiler code, build
scripts, tests, and documentation — is licensed under the MIT License; see
[LICENSE](LICENSE).

The vendored upstream skills in `skills/okf-generate/` and
`skills/okf-consume/`, together with the copied plugin manifests in
`skills/.claude-plugin/` and `skills/.codex-plugin/`, are licensed under the
Apache License, Version 2.0. They were copied verbatim and are unmodified;
see [NOTICE](NOTICE) for attribution and provenance and
[LICENSE-APACHE](LICENSE-APACHE) for the full license text.
