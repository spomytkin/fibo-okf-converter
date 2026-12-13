# User guide — FIBO → OKF Converter

This guide covers everything the converter can do: building one module,
building all of FIBO, the coverage flags, validating the result, and
handing the whole job to an AI agent. For the design rationale see
[CONVERSION-DESIGN.md](CONVERSION-DESIGN.md); agents should read
[../SKILL.md](../SKILL.md).

## Prerequisites

- **Python 3.10+** (verified with 3.12).
- **rdflib** — required by the compiler (`pip install rdflib`). Without
  it the compiler refuses to run rather than emit output from an
  unparsed source; there is no stdlib fallback.
- **PyYAML** — required by the upstream validator script
  (`pip install pyyaml`).
- **A FIBO checkout at a pinned release** —
  https://github.com/edmcouncil/fibo. Pin a release tag or commit; the
  compiler records the actual git HEAD of the checkout in the bundle's
  provenance, so builds are reproducible against that revision.
- Optional: an [OKF Runtime](https://github.com/spomytkin/OKF-Runtime)
  checkout for conformance/trust/lint checks during the build, and
  `okf-schema` on PATH for a third validation pass. Both are detected
  automatically; a skipped check is recorded as skipped in
  `validation.json`, never silently counted as a pass.

## The two entry points

- **`scripts/build_bundle.py`** — the repeatable producer build. Runs
  the compiler, then validates with the upstream OKF validator, OKF
  Runtime (when given), and okf-schema (when installed), and writes
  `validation.json` into the bundle. Use this for anything you intend
  to publish or hand to an agent.
- **`converter/fibo_to_okf.py`** — the compiler itself
  (`fibo-okf-compiler/0.2.0`). One invocation compiles **one module
  directory** (`<fibo-dir>/<DOMAIN>/<Module>/*.rdf`, all files parsed
  into one graph) into one bundle. Use it directly when you want the
  raw emission without the validation harness.

## Build one module

```bash
python3 scripts/build_bundle.py --fibo-dir <fibo-at-pinned-release> \
  --domain FND --module Organizations --release 2026Q3 \
  --out bundles/fibo-fnd-organizations \
  --runtime <okf-runtime-checkout>
```

The output bundle contains one Markdown concept file per class defined
in the module, a root `index.md` (`okf_version: "0.3"`, description,
license, coverage counts), a `log.md`, `provenance.json` (source repo +
git revision, per-file SHA-256, compiler version + script digest,
dependency versions), and `validation.json` (every check that ran, its
exit code, and the verdict).

Exit status: `0` when the bundle builds and every enabled check passes;
`1` when the compiler fails or any enabled check fails; `2` for usage
problems (missing `--fibo-dir`, output directory exists and is not
empty without `--force`, sync target exists without `--force`).

Rebuilding into an existing directory needs `--force` (it deletes the
old output first). `--sync-to <bundle-repo-path>` additionally copies
the finished bundle into `<bundle-repo-path>/<bundle-name>` — that is
how bundles get published to the bundle repo; the converter and the
FIBO checkout stay on the producer side.

## Coverage flags: tiers and properties

By default the consistency gate is all-or-nothing per module: if any
class in the module fails the check (missing label, missing definition,
unrenderable restriction, non-absolute subclass IRI), the whole module
fails and nothing is emitted. That keeps the output clean but throws
away every well-annotated class that shares a module with a broken one.
Two opt-in flags change this; both default **off**, and flag-off output
is byte-identical to builds without them.

### `--include-ungated` — per-class tiers

```bash
python3 scripts/build_bundle.py --fibo-dir <fibo> --domain LOAN \
  --module LoansGeneral --release 2026Q3 \
  --out bundles/fibo-loan-loansgeneral --include-ungated
```

The check becomes per-class. Passing classes are emitted
machine-confirmed (with a `verified: process:owl-consistency-check`
entry). Failing classes are emitted **unverified**: no `verified`
entry, the failure reasons in `x-fibo-gate` frontmatter
(`missing-label`, `missing-definition`, `restriction-unrenderable`,
`non-absolute-subclass-iri`), and a synthesized description marked as
such when FIBO has none. `owl:deprecated` classes get
`status: deprecated`; everything else keeps `status: stable`. Tier
counts appear in `index.md`, `log.md`, and `provenance.json`.

`--ungated-mode collateral` is the conservative variant: it emits only
the well-annotated classes of a failing module (recovering the
collateral damage) and still excludes the failing classes themselves.
The default mode is `all`.

**Consumer duty:** unverified concepts are present so agents can answer
with a visible caveat instead of hitting a wall — they must be cited
as unverified, never presented as confirmed. In evaluation, agents
given the tiered bundle did cite the tier unprompted and produced zero
hallucinations; keep that contract when you build on the output.

Whether `--include-ungated` becomes the default in a future release is
an open maintainer decision. Today it is opt-in.

### `--include-properties` — property concepts

```bash
python3 scripts/build_bundle.py --fibo-dir <fibo> --domain FND \
  --module Organizations --release 2026Q3 \
  --out bundles/fibo-fnd-organizations --include-properties
```

Each object/datatype property defined in the module is emitted under
`properties/` as a `type: Ontology Property` concept with typed
frontmatter: `x-fibo-property-kind`, `x-fibo-domain`, `x-fibo-range`,
`x-fibo-subproperty-of`, `x-fibo-inverse-of` (IRI lists; empty means
not declared), plus `x-fibo-equivalent-property`,
`x-fibo-characteristics`, and `x-fibo-property-chains` when declared.
Anonymous domain/range expressions render structurally in
`x-fibo-domain-expressions` / `x-fibo-range-expressions`, never
flattened into the IRI lists. Tiering matches classes: label +
definition means machine-confirmed, otherwise unverified with
`x-fibo-gate` reasons. The flag composes with `--include-ungated`,
which still governs classes only.

## Build all of FIBO

There is no single all-FIBO driver in this repo: the compiler's unit
is one module directory, so a full build is a staged loop over module
directories, followed by merging the per-module outputs into one bundle
root. That is how the published full-FIBO bundle
(`bundles/fibo-all/` in the bundle repo) was produced. Full-FIBO
numbers at FIBO master (December 2026; 296 ontologies, 3,038 classes):

| Build | Result |
|---|---|
| Default (gate, flags off) | 256 of 296 ontologies pass whole; 2,098 classes, all machine-confirmed |
| `--include-ungated` | 3,037 classes: 2,711 machine-confirmed, 326 unverified, 40 deprecated |
| `+ --include-properties` | 4,245 concepts (adds 1,208 property concepts) |

Two merge-level gotchas to handle in your loop:

- **Slug collisions across modules.** Within one invocation the
  compiler disambiguates colliding file stems with a
  `<domain>-<module>-` prefix, but two modules can still produce the
  same stem. Apply the same prefix rule when merging, and check the
  merged file count against the sum of per-module counts — a silent
  overwrite loses a concept.
- **Reserved stems.** A class slugging to `index` or `log` is emitted
  as `index-concept.md` / `log-concept.md` so the bundle manifest and
  log never overwrite it. Keep those names when merging.

Rebuilds are deterministic: restrictions render structurally with no
blank-node ids, so the same FIBO revision + same flags produce
byte-identical output (pin `--generated-at` if you also need identical
timestamps).

## All options

### `scripts/build_bundle.py`

| Option | Default | Meaning |
|---|---|---|
| `--fibo-dir` | `$FIBO_DIR` | FIBO checkout at the pinned release (required, flag or env) |
| `--domain` | `FND` | FIBO domain directory, e.g. `FND`, `LOAN`, `SEC` |
| `--module` | `Organizations` | Module directory name within the domain |
| `--release` | — (required) | Pinned FIBO release label, e.g. `2026Q3`; recorded in the bundle |
| `--release-commit` | git HEAD of `--fibo-dir` | Override the recorded source revision |
| `--stale-after` | `2026-12-31` | `stale_after` date written into concepts (next quarter-end by convention) |
| `--out` | — (required) | Output bundle directory |
| `--runtime` | `$OKF_RUNTIME` | OKF Runtime checkout for conformance/trust/lint checks |
| `--generated-at` | now (UTC) | RFC 3339 timestamp for `generated.at` |
| `--compiler-version` | `0.2.0` | Compiler version string recorded in provenance |
| `--force` | off | Rebuild into an existing output (and sync target) directory |
| `--sync-to` | — | Bundle-repo path; copies the built bundle to `<path>/<bundle-name>` |
| `--include-ungated` | off | Tiered emission (see above) |
| `--ungated-mode` | `all` | `all` or `collateral` (see above) |
| `--include-properties` | off | Property concepts under `properties/` (see above) |

### `converter/fibo_to_okf.py`

Same core options, compiler only (no validation harness, no
`validation.json`): `--fibo-dir` (required), `--domain` (default
`FND`), `--module` (required), `--out` (required), `--release`
(required), `--release-commit`, `--stale-after` (default `2026-12-31`),
`--compiler-version` (default `0.2.0`), `--generated-at`,
`--include-ungated`, `--ungated-mode`, `--include-properties`.
Exit status is non-zero with a message on failure — most commonly a
gate failure (flag off) or a module directory with no `.rdf` files.

## Validate a bundle yourself

Every build already validates, but the checks also run standalone:

```bash
# Independent upstream validator (0 errors required; --strict also fails on warnings)
python3 skills/okf-generate/scripts/validate.py <bundle-root> [--strict] [--json]

# List concepts with trust/freshness
python3 skills/okf-consume/scripts/scan.py <bundle-root> [--stale] [--unverified]

# OKF Runtime checks, from a runtime checkout
python3 -B -m okf_runtime.cli --root <bundle-root> conformance
python3 -B -m okf_runtime.cli --root <bundle-root> trust
python3 -B -m okf_runtime.cli --root <bundle-root> lint-links
```

## Troubleshooting

- **Module fails the gate (flag off).** One bad class fails the module.
  The error names the failing classes and reasons. Either accept the
  exclusion, rebuild with `--ungated-mode collateral` to recover the
  well-annotated classes, or `--include-ungated` to keep everything
  with tiers marked.
- **`rdflib is required but not installed`.** Install it
  (`pip install rdflib`); the compiler will not emit from an unparsed
  source.
- **Output directory already exists.** Pass `--force` to rebuild in
  place, or choose a fresh `--out`.
- **A class you expected is missing.** Check, in order: was its module
  gate-excluded (see `log.md`)? Is it defined outside the module you
  compiled (restriction-only annotations are recorded in `log.md`, not
  emitted)? Is it deprecated (`status: deprecated`, still emitted with
  `--include-ungated`)? Did a slug collision rename it with a
  `<domain>-<module>-` prefix, or is it `index-concept.md` /
  `log-concept.md`?
- **Counts don't match FIBO.** The bundle counts concepts *in the
  bundle*, scoped by the gate and flags — read the coverage statement
  in the bundle root `index.md` before quoting a number as a FIBO
  total.

## Using it with an agent

The converter ships an agent context document, [../SKILL.md](../SKILL.md)
(name: `fibo-okf-converter`), written to the Agent Skills spec. Give it
to your agent and it can run conversions itself — choosing flags,
validating, and reporting coverage honestly, including citing the
unverified tier.

Ways to provide it, depending on your agent tool:

1. **Install as a skill.** Clone this repo into your agent's skills
   directory (e.g. `~/.claude/skills/fibo-okf-converter/` for Claude
   Code) so `SKILL.md` sits at the skill root. The folder name matches
   the skill name, as the spec requires. The agent discovers it by its
   description and loads it when a task matches.
2. **Point the agent at the file.** In any agent session with shell
   access to a checkout of this repo, say: "Read `SKILL.md` in this
   repo and follow it." Everything the agent needs — invocation, flags,
   validation workflow, gotchas — is in that one document.
3. **Paste the context.** For an agent without file access to the repo,
   paste the contents of `SKILL.md` into the conversation or your
   project's agent instructions file. The agent still needs shell
   access to a checkout plus a FIBO checkout to actually run builds.

Example prompts once the context is loaded:

- "Convert the LOAN LoansGeneral module from my FIBO checkout at
  `~/fibo` (release 2026Q3) into a bundle under `bundles/`, tiered
  emission on, and validate it. Report the tier counts."
- "Build the full-FIBO bundle with properties included, merge the
  modules, and tell me exactly what coverage we have and what is
  unverified."
- "Why did the FBC Debt module fail the gate? Show me the failing
  classes and what `--ungated-mode collateral` would recover."

The agent should report back the validation verdict, concept counts by
tier, and anything excluded — if it only says "done", ask for those
three things; the build records them in `validation.json`,
`provenance.json`, and the bundle `index.md`.
