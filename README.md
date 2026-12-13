# FIBO → OKF Converter

Convert the Financial Industry Business Ontology (FIBO) into Open Knowledge
Format (OKF) v0.3 bundles that agents can read, so the financial industry's
shared formal model becomes agent-readable knowledge.

**Status: converter built (2026-11-28), OKF 0.3 + provenance (2026-11-29).**
`converter/fibo_to_okf.py` (`fibo-okf-compiler/0.2.0`, stdlib + rdflib)
compiles one FIBO module to an OKF 0.3 bundle with a machine-readable
`provenance.json` manifest; `scripts/build_bundle.py` runs the compiler
and all validations repeatably (`tests/` covers the 0.3 emission). The
first converted bundle lives in the bundle repo
([spomytkin/fibo-okf-bundle](https://github.com/spomytkin/fibo-okf-bundle),
`bundles/fibo-fnd-organizations/`, FND Organizations,
4 concepts, FIBO 2026Q3). This repo still holds the upstream OKF skills,
the conversion design, and the verification that the skills work.

## What this repo is for

FIBO is the source of truth for meaning (OWL 2, published quarterly by the
EDM Council / OMG). OKF is the agent-friendly view compiled from it. This
repo will host a deterministic compiler that:

1. Reads a pinned FIBO release (OWL).
2. Emits one OKF concept file per FIBO class, with the class definition as
   body prose and typed relations in extension frontmatter keys.
3. Validates the output with the official OKF validator and with OKF Runtime
   (`trust`, `lint-links`, `graph`).

See [docs/CONVERSION-DESIGN.md](docs/CONVERSION-DESIGN.md) for the full
design. Note on prior art: an earlier FIBO→OKF converter, `owl2okf`,
exists in the [spomytkin/fibo-okf](https://github.com/spomytkin/fibo-okf)
fork (a packaged CLI that produced a full 2026-07-01 all-FIBO bundle in
OKF 0.2). This repo is the newer, Organizations-focused implementation
that emits OKF 0.3; its provenance recording (source hashes, git revision,
dependency versions) follows the `owl2okf` pattern. The suggested
first slice is one FIBO domain (FND Foundations is the smallest
dependency root; LOAN or SEC are the most demoable), proposed afterwards
as the first `usecases/fibo/` contribution to the upstream OKF repo.

## Upstream skills in use

| Item | Version / commit |
|---|---|
| OKF spec | v0.3 (`SPEC.md` in the upstream repo) |
| `okf-generate` skill | **0.1.0**, publisher `google`, license Apache-2.0 |
| `okf-consume` skill | **0.1.0**, publisher `google`, license Apache-2.0 |
| Upstream repo | `open-knowledge-format/open-knowledge-format` |
| Upstream commit | `527e81aff55992be21507e97004286789126f88c` ("Update SPEC.md", 2026-11-18) |

Upstream source (read-only input, not modified):
https://github.com/open-knowledge-format/open-knowledge-format

## How the skills are installed / configured

The upstream README
([Agent skills](https://github.com/open-knowledge-format/open-knowledge-format#agent-skills))
offers two routes:

1. **Plugin install** (Claude Code, Codex, Antigravity) — e.g. Claude Code:
   `/plugin marketplace add open-knowledge-format/open-knowledge-format`,
   then `/plugin install okf@open-knowledge-format`.
2. **Copy the skill folder** — for a tool without plugin support: "Copy a
   folder from `skills/` to `~/.agents/skills/` for the Codex IDE extension,
   or to `~/.gemini/config/skills/` for the Antigravity app and IDE."

This repo uses route 2, the documented copy fallback for tools without
plugin support. The two skill folders were copied verbatim from upstream
at the commit above into this repo:

```
skills/okf-generate/   # SKILL.md + references/ + scripts/validate.py
skills/okf-consume/    # SKILL.md + references/ + scripts/scan.py
skills/.claude-plugin/plugin.json   # plugin manifest ("okf", 0.1.0)
skills/.codex-plugin/plugin.json    # plugin manifest ("okf", 0.1.0)
```

The two `plugin.json` manifests were copied as well, so this repo's
`skills/` directory preserves the plugin-install route too. Verified
identical to upstream with `diff -r` (see
[VERIFICATION.md](VERIFICATION.md)). To update them: re-copy from a newer
upstream commit, update the commit/version table above, and re-run the
verification steps. Do not edit the copied files in place — upstream
changes go through re-copy, and FIBO-specific guidance lives in
`docs/CONVERSION-DESIGN.md`, not in the skill files.

Requirements for the skill scripts: Python 3.9 or later and PyYAML
(`pip install pyyaml`). Verified here with Python 3.12.3 and PyYAML 6.0.1.

## How to run validate.py against a bundle

From this repo root:

```bash
python3 skills/okf-generate/scripts/validate.py <bundle-root>
python3 skills/okf-generate/scripts/validate.py <bundle-root> --strict   # also fail on warnings
python3 skills/okf-generate/scripts/validate.py <bundle-root> --json     # structured output
```

Exit status: `0` = no errors (and no warnings with `--strict`); `1` =
errors (or warnings with `--strict`); `2` = usage or setup problem (e.g.
PyYAML missing).

To list a bundle's concepts with trust/freshness (the `okf-consume` side):

```bash
python3 skills/okf-consume/scripts/scan.py <bundle-root>
python3 skills/okf-consume/scripts/scan.py <bundle-root> --stale --unverified
```

Verified 2026-11-28: all four upstream sample bundles pass validation with
0 errors / 0 warnings — `ga4` (14 files), `acme_retail` (17 files),
`stackoverflow` (32 files), `crypto_bitcoin` (15 files). Full commands and
output: [VERIFICATION.md](VERIFICATION.md).

## Converter layout

```
fibo-okf-converter/
├── README.md                    # this file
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
│   └── test_fibo_to_okf.py      # 0.3 emission + provenance (unittest)
├── bundles/                     # generated OKF bundles (build staging —
│   └── <bundle>/                #   published output lives in the bundle repo)
└── docs/
    └── CONVERSION-DESIGN.md     # mapping design
```

Rules:

- `converter/` holds the compiler only; generated output goes in
  `bundles/` or the bundle repo, never mixed into the script directory.
- Every generated bundle gets a root `index.md` with `okf_version: "0.3"`,
  a one-sentence `description`, and a `license`, per the `okf-generate`
  skill, and a `log.md` entry per run — plus `provenance.json` (source
  repo + revision, source file hashes, compiler version + script digest,
  dependency versions) and `validation.json` (validator + runtime +
  okf-schema results), both written by `scripts/build_bundle.py`.
- Acceptance checks for converter output: `validate.py` (0 errors) plus
  OKF Runtime `trust`, `lint-links`, and `graph` on the produced bundle.

## Sources

- OKF spec v0.3 and official skills:
  https://github.com/open-knowledge-format/open-knowledge-format
- FIBO repo: https://github.com/edmcouncil/fibo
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
